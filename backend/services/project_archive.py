"""The project file an ARCHIVE writes before it removes a project (slice16_spec §15a (2), §19 U3, §20 AR-7; criteria
21, 22, 25, 29; schema §12.5).

`<instance>/<project_id>/project-<project_purge_id>.json.enc` (`vb-project-archive/1`), sealed under the project key
like the per-baseline files, holds:
- every frozen baseline of the project, taken from its **current verified stored file** (AR-2: assembled from files
  already checked, not re-read from a database about to be purged) — SCOPE and, where signed, SIGNOFF;
- the purge record so far (ids, kind, reason, who asked and approved, when);
- a section marked "not a baseline — unsigned": every live row of the project, per table, as PostgreSQL text, and the
  project's audit_event rows (AR-7), with a digest over the whole section.

Before anything is written (U3, criterion 25) the run stops if any part of any baseline has its current file owed or
check-failed, naming them. The exact bytes are verified (decrypt; every baseline's row hashes and digest; the unsigned
digest) before they are stored and again after (criterion 22); only then is the file recorded on the request, which is
what lets fn_purge_allows lend the delete (U7). Owner-side only."""
import base64
import hashlib
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
from sqlalchemy.engine import Connection

from models.baseline import SHADOWED
from services import archive
from services.archive_store import ArchiveStore, ObjectExists, ProjectKeys

FORMAT = "vb-project-archive/1"
UNSIGNED = "not a baseline — unsigned"
FROZEN = frozenset({"baseline", "baseline_archive"})       # in the file through the baseline files, not as live rows
SHADOWS = frozenset(f"baseline_{t}" for t in SHADOWED)


class ArchiveRefused(RuntimeError):
    """Nothing was written or deleted; the message names why (ids and table names only)."""


def object_name(instance_id: str, project_id: int, project_purge_id: int) -> str:
    return f"{instance_id}/{int(project_id)}/project-{int(project_purge_id)}.json.enc"


def _current_files(c: Connection, project_id: int) -> list[dict]:
    """The highest file_seq of every (baseline, part); refused while any is unwritten or check-failed (U3)."""
    rows = c.execute(text(
        "SELECT DISTINCT ON (baseline_id, archive_part) baseline_id, archive_part, file_seq, object_name, "
        "written_at, check_failed_at FROM public.baseline_archive WHERE project_id = :p "
        "ORDER BY baseline_id, archive_part, file_seq DESC"), {"p": project_id}).mappings().all()
    bad = [f"baseline {r['baseline_id']} {r['archive_part']}" for r in rows
           if r["written_at"] is None or r["check_failed_at"] is not None]
    if bad:
        raise ArchiveRefused("no current verified file for: " + ", ".join(bad))
    headers = c.execute(text("SELECT baseline_id, client_approver_name IS NOT NULL FROM public.baseline "
                             "WHERE project_id = :p"), {"p": project_id}).all()
    have = {(r["baseline_id"], r["archive_part"]) for r in rows}
    missing = [f"baseline {b} {part}" for b, signed in headers for part in (("SCOPE", "SIGNOFF") if signed
                                                                            else ("SCOPE",)) if (b, part) not in have]
    if missing:
        raise ArchiveRefused("no archive record for: " + ", ".join(missing))
    return [dict(r) for r in rows]


def _baseline_files(c, store: ArchiveStore, keys: ProjectKeys, project_id: int) -> list[dict]:
    out = []
    for r in _current_files(c, project_id):
        blob = store.get(r["object_name"])
        if not archive.verify_file(blob, keys, r["object_name"])["ok"]:
            raise ArchiveRefused(f"the stored file of baseline {r['baseline_id']} {r['archive_part']} does not verify")
        out.append({"object_name": r["object_name"], "file_sha256": hashlib.sha256(blob).hexdigest(),
                    "plain": archive.open_file(blob, keys)[1]})
    return out


def _section_digest(tables: list[dict]) -> str:
    lines = [f"{t['table']}={hashlib.sha256(chr(30).join(t['rows']).encode()).hexdigest()}" for t in tables]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def unsigned_section(c: Connection, delete_tables: dict[str, str], project_id: int) -> dict:
    """Every live row of the project as text, per table in name order, rows sorted; audit_event included (AR-7)."""
    tables = []
    for t in sorted(set(delete_tables) - FROZEN - SHADOWS):      # sara L5: the shadows by name, not prefix
        rows = c.execute(text(f"SELECT x::text FROM public.{t} x WHERE {delete_tables[t]} ORDER BY 1"),
                         {"p": project_id}).scalars().all()
        tables.append({"table": t, "rows": rows})
    return {"label": UNSIGNED, "tables": tables, "digest": _section_digest(tables)}


def check(plain: dict) -> str | None:
    """None when every baseline file inside and the unsigned section recompute; else the first mismatch."""
    for f in plain["baselines"]:
        if f["plain"]["part"] == "SCOPE":
            miss = archive.check_scope(f["plain"])
            if miss:
                return f"baseline {f['plain']['baseline_id']}: {miss}"
    u = plain["unsigned"]
    if u["label"] != UNSIGNED or _section_digest(u["tables"]) != u["digest"]:
        return "unsigned section digest"
    return None


def _aad(env: dict) -> bytes:
    ids = {k: env[k] for k in ("format", "instance_id", "project_id", "project_purge_id", "key_ref")}
    return json.dumps(ids, sort_keys=True, separators=(",", ":")).encode()


def seal(plain: dict, instance_id: str, keys: ProjectKeys) -> bytes:
    data_key = AESGCM.generate_key(bit_length=256)
    key_ref, wrapped = keys.wrap(plain["project_id"], data_key)
    nonce = os.urandom(12)
    env = {"format": FORMAT, "instance_id": instance_id, "project_id": plain["project_id"],
           "project_purge_id": plain["project_purge_id"], "key_ref": key_ref, "wrapped_data_key": wrapped,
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
    try:
        env, plain = open_file(blob, keys)
    except Exception:                                       # a missing key, tampered bytes, bad JSON
        return {"ok": False, "first_mismatch": "cannot decrypt"}
    for k in ("project_id", "project_purge_id"):
        if env[k] != plain[k]:
            return {"ok": False, "first_mismatch": f"envelope {k}"}
    if name is not None and name != object_name(env["instance_id"], env["project_id"], env["project_purge_id"]):
        return {"ok": False, "first_mismatch": "name"}
    miss = check(plain)
    return {"ok": miss is None, "first_mismatch": miss}


def write(c: Connection, req, delete_tables: dict[str, str], store: ArchiveStore, keys: ProjectKeys,
          instance_id: str) -> dict:
    """Build, verify, store and verify again. Returns the file's record; records nothing in the database."""
    pid, ppid = req["project_id"], req["project_purge_id"]
    plain = {"format": FORMAT, "project_id": pid, "project_purge_id": ppid,
             "request": {"client_code": req["live_client_code"],
                         **{k: req[k] for k in ("purge_kind", "project_code", "reason", "requested_at",
                                                "requested_by_user_id", "approved_at", "approved_by_user_id")}},
             "baselines": _baseline_files(c, store, keys, pid),
             "unsigned": unsigned_section(c, delete_tables, pid)}
    name = object_name(instance_id, pid, ppid)
    blob = seal(plain, instance_id, keys)
    if not verify_file(blob, keys, name)["ok"]:
        raise ArchiveRefused("the project file built for storage did not verify")
    try:
        store.put_once(name, blob)
    except ObjectExists:                                    # an earlier run stored it and stopped: adopt if sound
        blob = store.get(name)
        got = verify_file(blob, keys, name)
        if not got["ok"]:
            raise ArchiveRefused(f"a project file already holds this name and does not verify ({got['first_mismatch']})")
        stored = open_file(blob, keys)[1]
        if stored["unsigned"]["digest"] != plain["unsigned"]["digest"]:
            raise ArchiveRefused("a project file already holds this name with different live rows")
    stored_blob = store.get(name)
    got = verify_file(stored_blob, keys, name)              # criterion 22: the bytes as stored
    if not got["ok"]:
        raise ArchiveRefused(f"the stored project file does not verify ({got['first_mismatch']})")
    return {"object_name": name, "sha256": hashlib.sha256(stored_blob).hexdigest(), "byte_size": len(stored_blob),
            "key_ref": json.loads(stored_blob)["key_ref"]}
