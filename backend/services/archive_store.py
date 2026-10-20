"""Where archive files and project keys live (slice16_spec §7; schema §6; §17 R4, R8, R16, R14).

Two small interfaces, so the same writer runs on a local folder now and on Blob Storage + Key Vault with the Azure
work (D-35): `ArchiveStore.put_once / get / exists / names / delete` and `ProjectKeys.wrap / unwrap / destroy`.

Local store: files under VB_ARCHIVE_DIR, created with O_CREAT | O_EXCL (write-once), made read-only, fsynced with
their folder before the writer records them (R14). Local keys: one key per project per instance, named
`vb-<instance>-proj-<project_id>`, one file per version under VB_ARCHIVE_KEY_DIR; created if absent and never
replaced (R16), so two writers racing on a first freeze end up with the same versioned ref. Key material never enters
the database or a log; a ref (`<key name>@<version>`) is all that is recorded. Both folders sit outside the repo."""
import base64
import os
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import get_settings


class ArchiveConfigError(RuntimeError):
    """The archive folders are not configured."""


class ObjectExists(RuntimeError):
    """put_once found the name taken: the store is write-once."""


class KeyMissing(RuntimeError):
    """The key a file names is gone (destroyed, or never existed here)."""


class Tombstoned(RuntimeError):
    """The project was removed from VB: no key is created and no file written for it again (R4)."""


def _write_new(final: Path, data: bytes) -> None:
    """sara M1: the final name only ever holds complete bytes. Write a temporary file in the same folder (every byte,
    fsynced, read-only), then link it to the final name — link fails if the name exists, which is the write-once
    test — and remove the temporary one. Raises FileExistsError when the name is taken."""
    final.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = final.with_name(f".{final.name}.tmp-{uuid.uuid4().hex}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, 0o400)
    try:
        os.link(tmp, final)
    finally:
        os.chmod(tmp, 0o600)
        tmp.unlink()
    _fsync_dir(final.parent)


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class ArchiveStore:
    """Write-once objects under one root folder. Names are '/'-separated and made of ids only."""

    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    def _path(self, name: str) -> Path:
        parts = name.split("/")
        if not name or any(p in ("", ".", "..") for p in parts):
            raise ValueError("bad object name")
        return self.root.joinpath(*parts)

    def put_once(self, name: str, data: bytes) -> None:
        try:
            _write_new(self._path(name), data)
        except FileExistsError:
            raise ObjectExists(name) from None

    def get(self, name: str) -> bytes:
        return self._path(name).read_bytes()

    def exists(self, name: str) -> bool:
        return self._path(name).exists()

    def names(self, prefix: str) -> list[str]:
        base = self._path(prefix.rstrip("/"))
        if not base.exists():
            return []
        return sorted(str(p.relative_to(self.root)).replace(os.sep, "/") for p in base.rglob("*")
                      if p.is_file() and not p.name.startswith("."))

    def delete(self, name: str) -> None:
        """Only the DELETE_ARCHIVE run deletes (AR-9); the writer and the check never do."""
        p = self._path(name)
        os.chmod(p, 0o600)
        p.unlink()


class ProjectKeys:
    """One AES-256 key per project per instance; each file gets its own data key, wrapped by the project key."""

    def __init__(self, root: str | os.PathLike, instance_id: str):
        self.root = Path(root)
        self.instance_id = instance_id

    def key_name(self, project_id: int) -> str:
        return f"vb-{self.instance_id}-proj-{int(project_id)}"

    def _version_path(self, name: str, version: int) -> Path:
        return self.root / f"{name}@{version}"

    def _current(self, name: str) -> tuple[int, bytes] | None:
        versions = sorted(int(p.name.rsplit("@", 1)[1]) for p in self.root.glob(f"{name}@*")
                          if not p.name.startswith(".")) if self.root.exists() else []
        if not versions:
            return None
        v = versions[-1]
        return v, self._version_path(name, v).read_bytes()

    def _ensure(self, project_id: int) -> tuple[str, bytes]:
        """Create-if-absent, never replace (R16): on a race the loser reads the winner's key."""
        name = self.key_name(project_id)
        cur = self._current(name)
        if cur is None:
            try:
                _write_new(self._version_path(name, 1), AESGCM.generate_key(bit_length=256))
            except FileExistsError:
                pass                                                    # a racing writer won: read its key
            cur = self._current(name)
        version, key = cur
        return f"{name}@{version}", key

    def wrap(self, project_id: int, data_key: bytes) -> tuple[str, str]:
        """(key_ref, wrapped data key as base64). The project key never leaves this object."""
        key_ref, key = self._ensure(project_id)
        nonce = os.urandom(12)
        wrapped = nonce + AESGCM(key).encrypt(nonce, data_key, key_ref.encode())
        return key_ref, base64.b64encode(wrapped).decode()

    def unwrap(self, key_ref: str, wrapped_b64: str) -> bytes:
        name, _, version = key_ref.rpartition("@")
        p = self._version_path(name, int(version))
        if not p.exists():
            raise KeyMissing(key_ref)
        raw = base64.b64decode(wrapped_b64)
        return AESGCM(p.read_bytes()).decrypt(raw[:12], raw[12:], key_ref.encode())

    def exists(self, project_id: int) -> bool:
        return self._current(self.key_name(project_id)) is not None

    def destroy(self, key_name: str) -> int:
        """Remove every version of one key (Azure: delete, then purge — Q-71). Returns how many were removed."""
        n = 0
        for p in self.root.glob(f"{key_name}@*"):
            os.chmod(p, 0o600)
            p.unlink()
            n += 1
        if n:
            _fsync_dir(self.root)
        return n


def tombstone_name(instance_id: str, project_id: int) -> str:
    return f"{instance_id}/purged/{int(project_id)}"


def open_local(instance_id: str) -> tuple[ArchiveStore, ProjectKeys]:
    s = get_settings()
    if not s.vb_archive_dir or not s.vb_archive_key_dir:
        raise ArchiveConfigError("VB_ARCHIVE_DIR and VB_ARCHIVE_KEY_DIR must both be set")
    files, keys = Path(s.vb_archive_dir).resolve(), Path(s.vb_archive_key_dir).resolve()
    repo = Path(__file__).resolve().parents[2]
    for a, b in ((files, keys), (keys, files)):                         # sara L2: apart, and neither in the repo
        if a == b or b in a.parents:
            raise ArchiveConfigError("the archive folder and the key folder must be separate, neither inside the other")
    if repo in files.parents or repo in keys.parents or files == repo or keys == repo:
        raise ArchiveConfigError("the archive folders must be outside the repository")
    return ArchiveStore(s.vb_archive_dir), ProjectKeys(s.vb_archive_key_dir, instance_id)
