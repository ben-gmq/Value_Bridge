import os
import re
import stat
from pathlib import Path

from cryptography.hazmat.primitives.keywrap import aes_key_unwrap, aes_key_wrap

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}/(purged|[0-9]+)/[0-9a-z][0-9a-z.\-]*$")
REF = re.compile(r"^(vb-[a-z0-9][a-z0-9-]{2,39}-proj-[0-9]+)@([0-9]+)$")


class AlreadyExists(Exception):
    pass


class KeyMissing(Exception):
    pass


class Misplaced(RuntimeError):
    pass


def key_name(instance_id: str, project_id: int) -> str:
    return f"vb-{instance_id}-proj-{project_id}"


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _shared(root: Path) -> bool:
    both = stat.S_ISGID | stat.S_IWGRP
    return root.stat().st_mode & both == both


def _make_folders(root: Path, folder: Path) -> None:
    """`folder` and its parents below `root`, each with its mode set outright: mkdir's own mode is cut by the umask and
    never reaches the parents, so one account would lock the other out."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    mode = 0o2770 if _shared(root) else 0o700
    for p in reversed([folder, *folder.parents]):
        if root not in p.parents:
            continue
        try:
            p.mkdir()
        except FileExistsError:
            st = p.stat()
            if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) == mode:
                continue                                           # else: ours, from a run stopped before its chmod
        os.chmod(p, mode)


def _listing(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except (FileNotFoundError, NotADirectoryError):
        return []


def _create_once(root: Path, path: Path, data: bytes, private: int) -> None:
    """Write a private temporary file in full, fsync it, set the final mode, then hard-link it to the final name —
    atomic, and refused if the name exists (FileExistsError) — so a crash or a short write never leaves a partial
    file under the final name (sara M1). Then fsync the folder. `private` is the mode in an unshared folder."""
    _make_folders(root, path.parent)
    mode = 0o440 if _shared(root) else private
    tmp = path.parent / f".tmp-{os.getpid()}-{os.urandom(6).hex()}"
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data)                                          # buffered: a short write raises
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    _fsync_dir(path.parent)


class LocalStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, name: str) -> Path:
        if not NAME.match(name) or ".." in name:
            raise ValueError("not an archive object name")
        return self.root / name

    def put_once(self, name: str, data: bytes) -> None:
        try:
            _create_once(self.root, self._path(name), data, 0o444)
        except FileExistsError as exc:
            raise AlreadyExists(name) from exc

    def get(self, name: str) -> bytes:
        return self._path(name).read_bytes()

    def exists(self, name: str) -> bool:
        try:
            self._path(name).stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        return True

    def project_ids(self, instance_id: str) -> list[int]:
        return sorted(int(n) for n in _listing(self.root / instance_id) if n.isascii() and n.isdigit())

    def names(self, prefix: str) -> list[str]:
        folder = self.root / prefix.rstrip("/")
        return sorted(f"{prefix.rstrip('/')}/{n}" for n in _listing(folder)
                      if not n.startswith(".tmp-") and stat.S_ISREG((folder / n).stat().st_mode))


class LocalKeys:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _versions(self, name: str) -> list[int]:
        found = (REF.match(n) for n in _listing(self.root))
        return sorted(int(m[2]) for m in found if m and m[1] == name)

    def project_ids(self, instance_id: str) -> list[int]:
        found = (REF.match(n) for n in _listing(self.root))
        ids = {int(m[1].rsplit("-", 1)[1]): m[1] for m in found if m and m[1].startswith(f"vb-{instance_id}-proj-")}
        return sorted(p for p, name in ids.items() if name == key_name(instance_id, p))

    def current_ref(self, instance_id: str, project_id: int, create: bool) -> str | None:
        """The newest version's ref; with `create`, version 1 is made if the project has none (O_EXCL, so a racing
        writer's key wins and is read back — never replaced)."""
        name = key_name(instance_id, project_id)
        found = self._versions(name)
        if found:
            return f"{name}@{found[-1]}"
        if not create:
            return None
        try:
            _create_once(self.root, self.root / f"{name}@1", os.urandom(32), 0o400)
        except FileExistsError:
            pass
        return f"{name}@1"

    def _key(self, ref: str) -> bytes:
        if not REF.match(ref):
            raise KeyMissing("not a key ref")
        try:
            return (self.root / ref).read_bytes()
        except FileNotFoundError as exc:
            raise KeyMissing(ref) from exc

    def wrap(self, ref: str, data_key: bytes) -> bytes:
        return aes_key_wrap(self._key(ref), data_key)

    def unwrap(self, ref: str, wrapped: bytes) -> bytes:
        return aes_key_unwrap(self._key(ref), wrapped)

    def destroy(self, name: str) -> bool:
        if not REF.match(f"{name}@1"):
            raise ValueError("not a key name")
        found = self._versions(name)
        for v in found:
            (self.root / f"{name}@{v}").unlink()
        if found:
            _fsync_dir(self.root)
        return bool(found)


def _in_code(path: Path) -> bool:
    """Inside this code folder, or inside any git checkout: client archives must never reach a repository.
    os.path.exists, not Path.exists: on Python 3.11 the latter raises on a folder this account may not read, before
    the restore guard can name it."""
    code = Path(__file__).resolve().parents[2]
    return any(p == code or os.path.exists(p / ".git") for p in (path, *path.parents))


def _placed(files: str, keys: str) -> tuple[Path, Path]:
    f, k = Path(files).resolve(), Path(keys).resolve()
    for name, p in (("VB_ARCHIVE_DIR", f), ("VB_ARCHIVE_KEY_DIR", k)):
        if _in_code(p):
            raise Misplaced(f"{name} is inside a code folder ({p}): set it outside the repository")
    if f == k or f in k.parents or k in f.parents:
        raise Misplaced("VB_ARCHIVE_DIR and VB_ARCHIVE_KEY_DIR must be two separate folders, neither inside the "
                        "other: the files are backed up, the keys never")
    return f, k


def from_settings(settings) -> tuple[LocalStore, LocalKeys] | None:
    if not settings.vb_archive_dir or not settings.vb_archive_key_dir:
        return None
    files, keys = _placed(settings.vb_archive_dir, settings.vb_archive_key_dir)
    return LocalStore(files), LocalKeys(keys)
