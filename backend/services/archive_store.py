"""Where archive files and project keys live (slice16 spec §7, schema §6; §15a storage consequence; §17 R14, R16).

Two small interfaces, so the writer runs unchanged on a local folder now and on Blob Storage + Key Vault with D-35:
- ArchiveStore.put_once / get / exists / names — write-once by rights: create and read, never overwrite. Only the
  DELETE_ARCHIVE job deletes, and it is not here.
- ProjectKeys.wrap / unwrap / destroy — one key per project per instance, named `vb-<instance>-proj-<project_id>` (ids only),
  created if absent and never replaced; every ref is versioned (`<name>@<version>`), so two writers racing on a
  first freeze end up under the same recorded version (criterion 18). Key material never enters the database.

Local: files under VB_ARCHIVE_DIR created O_EXCL, fsynced with their folder, then made read-only; keys as one
file per version under VB_ARCHIVE_KEY_DIR. Both folders sit outside the repo, and neither inside the other (B9):
`from_settings` refuses anything else.

Who may read them follows the folder IS made. A folder with the set-group-id bit and group write (mode 2770) is shared:
the web server's account and the operator's, two accounts in one group, both work in it (docs/DEPLOY.md §2; sara H1).
Any other folder stays private to the account that writes it. A folder that may not be read is an error, never "empty":
an empty answer would mean "no key" and "nothing was removed"."""
import os
import re
import stat
from pathlib import Path

from cryptography.hazmat.primitives.keywrap import aes_key_unwrap, aes_key_wrap

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}/(purged|[0-9]+)/[0-9a-z][0-9a-z.\-]*$")     # ids only (R8)
REF = re.compile(r"^(vb-[a-z0-9][a-z0-9-]{2,39}-proj-[0-9]+)@([0-9]+)$")


class AlreadyExists(Exception):
    """put_once on a name that is already stored: the store never overwrites."""


class KeyMissing(Exception):
    """unwrap with a key ref whose key is gone (destroyed, or another instance's)."""


class Misplaced(RuntimeError):
    """B9: an archive folder set inside the code, or one inside the other."""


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
            st = p.stat()                                          # made earlier, or by the other account just now
            if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) == mode:
                continue                                           # else: ours, from a run stopped before its chmod
        os.chmod(p, mode)


def _listing(folder: Path) -> list[str]:
    """The names in a folder; none if it does not exist. A folder this account may not read raises."""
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
        """Every stored name under `<instance>/<project_id>/` (the purge's proof that a destroyed key reads nothing)."""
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
        """Remove every version of one project key (Key Vault: delete, then purge — Q-71). Only the owner-run purge
        calls this, after its commit. Returns whether any version was there."""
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
    """The configured store and keys, or None where archiving is not set up (a dev machine): the rows stay owed,
    visibly, until a configured run writes them."""
    if not settings.vb_archive_dir or not settings.vb_archive_key_dir:
        return None
    files, keys = _placed(settings.vb_archive_dir, settings.vb_archive_key_dir)
    return LocalStore(files), LocalKeys(keys)
