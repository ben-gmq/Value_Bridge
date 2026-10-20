"""The baseline archive files (slice16_spec §7; schema §3.1, §6, §12.3; §17 R6, R9, R10, R13, R18, R19; AR-2, Q-79).

The one writer of `baseline_archive`'s file columns. For each owed row it reads the frozen header and every shadow row
of the baseline as PostgreSQL text — the same text `freeze_set.hash_sql` hashes — recomputes every row hash and the
digest in Python, encrypts the result under a fresh data key wrapped by the project key, verifies the exact bytes it
is about to store (R6), stores them write-once and records name, sha256, size, key ref and time together.

File (`vb-baseline-archive/1`): an envelope whose ids (format, instance, project, baseline, part, key ref) are the
AES-GCM associated data (R18), around a plaintext that carries everything needed to check it years later without
this code (R13): the hash spec, the algorithm in one line, the header as text, and every table of the spec in freeze
order — empty ones included — with its hashed columns and its rows (source id, stored hash, every column as text).
The SIGNOFF part holds the client approval as recorded on the header (Q-79).

Errors are stored as their class and a fixed message, never an exception's text (R19); a row tried in the last
6 hours waits, and the queue takes never-tried rows first (R10); `ARCHIVE_FAILED` is audited only when the error
changes. Nothing here runs unless the database's instance stamp matches the setting (A-16-7)."""
import base64
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.orm import Session

from database import SessionLocal
from models import Baseline, BaselineArchive
from services import audit, freeze_set, instance
from services.archive_store import (ArchiveConfigError, ArchiveStore, KeyMissing, ObjectExists, ProjectKeys,
                                    Tombstoned, open_local, tombstone_name)

log = logging.getLogger(__name__)
FORMAT = "vb-baseline-archive/1"
ALGORITHM = ("content_hash = sha256 hex of the UTF-8 join with U+001F of, per hashed column in order, "
             "<char_length>:<text> or U+001E for NULL; digest = sha256 hex of the lines <table>=<id:hash,...> "
             "(ids ascending, empty when none) joined with \\n, over the tables of the spec in order")
RETRY_AFTER = timedelta(hours=6)
SEP, NULL = freeze_set.SEP, freeze_set.NULL_SENTINEL
SIGNOFF_COLUMNS = ("client_approver_name", "client_approved_on", "approval_note", "approval_reference",
                   "approved_at", "approved_by_user_id")
# R19: the only texts last_error may hold.
ERRORS = {
    "DigestMismatch": "the frozen rows no longer match the baseline's digest",
    "VerifyFailed": "the file built for storage did not verify",
    "NameTaken": "a different file already holds this name",
    "Tombstoned": "the project was removed from VB; no file is written for it",
    "KeyMissing": "the project key is missing",
    "NotApproved": "the sign-off is not recorded",
}


class ArchiveError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def error_text(exc: Exception) -> str:
    if isinstance(exc, ArchiveError):
        return f"{exc.kind}: {ERRORS[exc.kind]}"
    return f"{type(exc).__name__}: unexpected"


# ---- the hash, in Python (mirrors freeze_set.hash_sql and freeze_set.digest) -----------------------------------------
def row_hash(values: list[str | None]) -> str:
    parts = [NULL if v is None else f"{len(v)}:{v}" for v in values]
    return hashlib.sha256(SEP.join(parts).encode("utf-8")).hexdigest()


def digest_of(tables: list[dict]) -> str:
    lines = []
    for t in tables:
        agg = ",".join(f"{r['source_id']}:{r['content_hash']}" for r in sorted(t["rows"], key=lambda r: r["source_id"]))
        lines.append(f"{t['table']}={agg}")
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


# ---- reading a baseline as text --------------------------------------------------------------------------------------
def _header_text(db: Session, baseline_id: int) -> dict:
    cols = [c for c in Baseline.__table__.columns]
    row = db.execute(select(*[cast(c, Text).label(c.name) for c in cols])
                     .where(Baseline.__table__.c.baseline_id == baseline_id)).mappings().one()
    return dict(row)


def scope_plaintext(db: Session, baseline_id: int) -> dict:
    header = _header_text(db, baseline_id)
    version = int(header["hash_spec_version"])
    tables = []
    for e in freeze_set.at_spec(version):
        t = freeze_set.shadow(e.table)
        names = freeze_set.shadow_columns(e.table)
        q = (select(t.c.source_id, t.c.content_hash, *[cast(t.c[n], Text).label(n) for n in names])
             .where(t.c.baseline_id == baseline_id).order_by(t.c.source_id))
        rows = [{"source_id": r["source_id"], "content_hash": r["content_hash"].strip(),
                 "columns": {n: r[n] for n in names}} for r in db.execute(q).mappings()]
        tables.append({"table": e.table, "hashed_columns": list(freeze_set.columns_for(e, version)), "rows": rows})
    return {"format": FORMAT, "part": "SCOPE", "algorithm": ALGORITHM, "hash_spec_version": version,
            "baseline_id": int(header["baseline_id"]), "project_id": int(header["project_id"]),
            "content_digest": header["content_digest"].strip(), "header": header, "tables": tables}


def signoff_plaintext(db: Session, baseline_id: int) -> dict:
    header = _header_text(db, baseline_id)
    if header["client_approver_name"] is None:
        raise ArchiveError("NotApproved")
    return {"format": FORMAT, "part": "SIGNOFF", "baseline_id": int(header["baseline_id"]),
            "project_id": int(header["project_id"]), "version_label": header["version_label"],
            "content_digest": header["content_digest"].strip(), "signoff": {c: header[c] for c in SIGNOFF_COLUMNS}}


def check_scope(plain: dict) -> str | None:
    """Recompute every row hash and the digest from the stored text. None when it all matches, else the first
    mismatch named by table and source id (criterion 3)."""
    for t in plain["tables"]:
        for r in t["rows"]:
            if row_hash([r["columns"][c] for c in t["hashed_columns"]]) != r["content_hash"]:
                return f"{t['table']} source_id {r['source_id']}"
    if digest_of(plain["tables"]) != plain["content_digest"]:
        return "digest"
    if plain["header"]["content_digest"].strip() != plain["content_digest"]:
        return "header digest"
    return None


# ---- the file --------------------------------------------------------------------------------------------------------
def _aad(env: dict) -> bytes:
    ids = {k: env[k] for k in ("format", "instance_id", "project_id", "baseline_id", "part", "key_ref")}
    return json.dumps(ids, sort_keys=True, separators=(",", ":")).encode()


def seal(plain: dict, instance_id: str, keys: ProjectKeys) -> bytes:
    data_key = AESGCM.generate_key(bit_length=256)
    key_ref, wrapped = keys.wrap(plain["project_id"], data_key)
    nonce = os.urandom(12)
    env = {"format": FORMAT, "instance_id": instance_id, "project_id": plain["project_id"],
           "baseline_id": plain["baseline_id"], "part": plain["part"], "key_ref": key_ref, "wrapped_data_key": wrapped,
           "nonce": base64.b64encode(nonce).decode()}
    body = json.dumps(plain, sort_keys=True, separators=(",", ":"), default=str).encode()
    env["ciphertext"] = base64.b64encode(AESGCM(data_key).encrypt(nonce, body, _aad(env))).decode()
    return json.dumps(env, sort_keys=True, separators=(",", ":")).encode()


def open_file(blob: bytes, keys: ProjectKeys) -> tuple[dict, dict]:
    env = json.loads(blob)
    data_key = keys.unwrap(env["key_ref"], env["wrapped_data_key"])
    body = AESGCM(data_key).decrypt(base64.b64decode(env["nonce"]), base64.b64decode(env["ciphertext"]), _aad(env))
    return env, json.loads(body)


def verify_file(blob: bytes, keys: ProjectKeys, name: str | None = None) -> dict:
    """Decrypt and check a stored file on its own (criterion 155): the ids inside equal the envelope's (and the
    name's, R18), and for SCOPE every row hash and the digest recompute. {ok, first_mismatch}."""
    try:
        env, plain = open_file(blob, keys)
    except KeyMissing:
        return {"ok": False, "first_mismatch": "key missing"}
    except Exception:                                                   # tampered bytes, wrong key, bad JSON
        return {"ok": False, "first_mismatch": "cannot decrypt"}
    for k in ("project_id", "baseline_id", "part"):
        if env[k] != plain[k]:
            return {"ok": False, "first_mismatch": f"envelope {k}"}
    if name is not None and name != object_name(env["instance_id"], env["project_id"], env["baseline_id"],
                                                 env["part"], _seq_of(name)):
        return {"ok": False, "first_mismatch": "name"}
    if plain["part"] == "SCOPE":
        miss = check_scope(plain)
        if miss:
            return {"ok": False, "first_mismatch": miss}
    return {"ok": True, "first_mismatch": None}


def _seq_of(name: str) -> int:
    stem = name.rsplit("/", 1)[-1]
    return int(stem.split(".r", 1)[1].split(".", 1)[0]) if ".r" in stem else 1


def object_name(instance_id: str, project_id: int, baseline_id: int, part: str, file_seq: int) -> str:
    """Ids only (schema §12.3): `<instance>/<project>/<baseline>[.signoff][.r<seq>].json.enc`."""
    stem = f"{int(baseline_id)}" + (".signoff" if part == "SIGNOFF" else "") + (f".r{file_seq}" if file_seq > 1 else "")
    return f"{instance_id}/{int(project_id)}/{stem}.json.enc"


# ---- the writer ------------------------------------------------------------------------------------------------------
def _tombstoned(store: ArchiveStore, ids: list[str], project_id: int) -> bool:
    return any(store.exists(tombstone_name(i, project_id)) for i in ids)


def _same_content(stored: dict, fresh: dict) -> bool:
    if stored["part"] == "SCOPE":
        return stored["content_digest"] == fresh["content_digest"] and check_scope(stored) is None
    return stored.get("signoff") == json.loads(json.dumps(fresh["signoff"], default=str))


def _write_one(db: Session, row: BaselineArchive, inst, store: ArchiveStore, keys: ProjectKeys) -> None:
    if _tombstoned(store, instance.all_ids(inst), row.project_id):
        raise ArchiveError("Tombstoned")
    plain = scope_plaintext(db, row.baseline_id) if row.archive_part == "SCOPE" else signoff_plaintext(db, row.baseline_id)
    if plain["part"] == "SCOPE" and check_scope(plain) is not None:
        raise ArchiveError("DigestMismatch")
    name = object_name(inst.instance_id, row.project_id, row.baseline_id, row.archive_part, row.file_seq)
    try:
        blob = seal(plain, inst.instance_id, keys)
        if not verify_file(blob, keys, name)["ok"]:                     # R6: the exact bytes about to be stored
            raise ArchiveError("VerifyFailed")
        store.put_once(name, blob)
    except ObjectExists:                                                # R9: stored but never recorded — adopt it
        blob = store.get(name)
        if not verify_file(blob, keys, name)["ok"] or not _same_content(open_file(blob, keys)[1], plain):
            raise ArchiveError("NameTaken") from None
    env = json.loads(blob)
    row.object_name, row.key_ref = name, env["key_ref"]
    row.file_sha256, row.byte_size = hashlib.sha256(blob).hexdigest(), len(blob)
    row.written_at = datetime.now(timezone.utc)
    audit.record(db, "ARCHIVE_WRITTEN", actor_id=None, project_id=row.project_id, target_table="baseline",
                 target_id=row.baseline_id, detail={"part": row.archive_part, "file_seq": row.file_seq,
                                                    "object_name": name, "byte_size": row.byte_size})


def write_pending(db: Session, store: ArchiveStore, keys: ProjectKeys, inst, limit: int = 50,
                  baseline_id: int | None = None) -> dict:
    """Write up to `limit` owed files, one commit per row. A failure counts the attempt and keeps the error; it never
    touches the baseline. Returns {"written": n, "failed": n}."""
    out = {"written": 0, "failed": 0}
    for _ in range(limit):
        # One row per transaction, locked until its file is recorded: a second writer skips it (SKIP LOCKED), and a
        # row that just failed waits RETRY_AFTER, so one run never takes the same row twice.
        now = datetime.now(timezone.utc)
        q = (select(BaselineArchive).where(BaselineArchive.written_at.is_(None),
                                           or_(BaselineArchive.last_attempt_at.is_(None),
                                               BaselineArchive.last_attempt_at < now - RETRY_AFTER))
             .order_by(BaselineArchive.last_attempt_at.asc().nulls_first(), BaselineArchive.created_at)
             .limit(1).with_for_update(skip_locked=True))
        if baseline_id is not None:
            q = q.where(BaselineArchive.baseline_id == baseline_id)
        row = db.scalars(q).one_or_none()
        if row is None:
            break
        try:
            _write_one(db, row, inst, store, keys)
            db.commit()
            out["written"] += 1
        except Exception as exc:                                        # noqa: BLE001 — every failure is recorded
            db.rollback()
            text_ = error_text(exc)
            if not isinstance(exc, ArchiveError):                       # sara L1: diagnosable, never into the row
                log.warning("archive write failed unexpectedly", exc_info=True)
            key = (row.baseline_id, row.archive_part, row.file_seq)
            row = db.scalars(select(BaselineArchive).where(       # sara M2: only while still owed
                BaselineArchive.baseline_id == key[0], BaselineArchive.archive_part == key[1],
                BaselineArchive.file_seq == key[2], BaselineArchive.written_at.is_(None))
                .with_for_update(skip_locked=True)).one_or_none()
            if row is None:                                             # another writer took or wrote it meanwhile
                db.rollback()
                continue
            changed = row.last_error != text_
            row.attempt_count += 1
            row.last_attempt_at = datetime.now(timezone.utc)
            row.last_error = text_
            if changed:
                audit.record(db, "ARCHIVE_FAILED", actor_id=None, project_id=row.project_id, target_table="baseline",
                             target_id=row.baseline_id, detail={"part": row.archive_part, "error": text_})
            db.commit()
            out["failed"] += 1
    return out


def write_soon(baseline_id: int) -> None:
    """Right after a freeze or an approval commits (spec §7): best effort, in its own session. Not configured, or any
    failure, leaves the row owed for the backlog command and is logged — never raised into the request."""
    try:
        with SessionLocal() as db:
            inst = instance.require(db)
            store, keys = open_local(inst.instance_id)
            write_pending(db, store, keys, inst, limit=5, baseline_id=baseline_id)
    except (instance.InstanceMismatch, ArchiveConfigError) as exc:      # sara M3: a missed setup is visible
        log.warning("archive not written (%s: %s); the row stays owed for scripts.write_archives",
                    type(exc).__name__, exc)
    except Exception:                                                   # noqa: BLE001
        log.exception("archive writer failed after commit; the row stays owed")


def backlog(db: Session) -> dict:
    """Owed rows across projects, for /admin (spec §9): count, oldest, and those failing."""
    owed = BaselineArchive.written_at.is_(None)
    return {"owed": db.scalar(select(func.count()).select_from(BaselineArchive).where(owed)),
            "failing": db.scalar(select(func.count()).select_from(BaselineArchive)
                                 .where(owed, BaselineArchive.last_error.is_not(None))),
            "oldest": db.scalar(select(func.min(BaselineArchive.created_at)).where(owed))}
