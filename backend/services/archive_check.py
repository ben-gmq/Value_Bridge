"""The weekly archive check (slice16_spec §1a maintenance loop; §17 R11, R14; §18 S5; §19 U1, U2, U5; criteria 20, 26).

One run, as the app role, reports — and records as one ARCHIVE_WEEKLY_CHECK audit line, even when all is well (U5):
- projects due for archiving (closed two years ago, AR-1) and projects reopened since the last run (U2);
- owed or failing baseline files (the writer's backlog);
- every written current baseline file: present, same size and sha256 (R14, no decryption). A mismatch records
  check_failed_at / last_check_error on that row and owes a replacement file (file_seq + 1) in the same transaction (S5);
- every held project file (an executed ARCHIVE with no executed DELETE_ARCHIVE): present, same size and sha256, and
  its key still unwraps the envelope (U1). A failure is audited ARCHIVE_CHECK_FAILED against the request;
- unfinished purges: an executed DELETE whose keys are not all destroyed, and approved requests not yet run.
Texts are ids, names and fixed messages only. Who reads it: every platform admin, on /admin and in the printed report
(A-16-12). Exit status is non-zero when anything needs a person."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from models import AuditEvent, BaselineArchive, ProjectPurge
from services import archive, audit, purge
from services.archive_store import ArchiveStore, ProjectKeys

STALE_AFTER = timedelta(days=8)
CHECK_ERRORS = {"missing": "MissingFile: the stored file is gone", "size": "SizeMismatch: the stored size differs",
                "sha256": "HashMismatch: the stored bytes changed", "key": "KeyMissing: the key no longer unwraps"}


def _last_run(db: Session):
    return db.scalar(select(func.max(AuditEvent.occurred_at)).where(AuditEvent.event_type == "ARCHIVE_WEEKLY_CHECK"))


def _file_problem(store: ArchiveStore, name: str, size: int, sha: str) -> str | None:
    if not store.exists(name):
        return "missing"
    blob = store.get(name)
    if len(blob) != size:
        return "size"
    if hashlib.sha256(blob).hexdigest() != sha.strip():
        return "sha256"
    return None


def _baseline_files(db: Session, store: ArchiveStore) -> list[dict]:
    """Current written rows only (the highest file_seq, not already check-failed)."""
    failed = []
    rows = db.scalars(select(BaselineArchive).where(BaselineArchive.written_at.is_not(None),
                                                    BaselineArchive.check_failed_at.is_(None))
                      .order_by(BaselineArchive.baseline_id, BaselineArchive.archive_part,
                                BaselineArchive.file_seq)).all()
    for r in rows:
        problem = _file_problem(store, r.object_name, r.byte_size, r.file_sha256)
        if problem is None:
            continue
        r.check_failed_at = datetime.now(timezone.utc)
        r.last_check_error = CHECK_ERRORS[problem]
        db.flush()                                          # the guard owes seq n + 1 only once n is marked failed
        db.add(BaselineArchive(baseline_id=r.baseline_id, archive_part=r.archive_part, file_seq=r.file_seq + 1,
                               project_id=r.project_id, format_version=r.format_version,
                               created_by=r.created_by))      # the check has no user: the row it replaces
        audit.record(db, "ARCHIVE_CHECK_FAILED", project_id=r.project_id, target_table="baseline",
                     target_id=r.baseline_id, detail={"part": r.archive_part, "file_seq": r.file_seq,
                                                      "object_name": r.object_name, "error": CHECK_ERRORS[problem]})
        failed.append({"baseline_id": r.baseline_id, "part": r.archive_part, "file_seq": r.file_seq,
                       "error": problem})
    return failed


def _held_project_files(db: Session, store: ArchiveStore, keys: ProjectKeys) -> tuple[int, list[dict]]:
    deleted = select(ProjectPurge.archive_purge_id).where(ProjectPurge.purge_kind == "DELETE_ARCHIVE",
                                                          ProjectPurge.executed_at.is_not(None))
    held = db.scalars(select(ProjectPurge).where(ProjectPurge.purge_kind == "ARCHIVE",
                                                 ProjectPurge.executed_at.is_not(None),
                                                 ProjectPurge.project_purge_id.not_in(deleted))
                      .order_by(ProjectPurge.project_purge_id)).all()
    failed = []
    for pp in held:
        problem = _file_problem(store, pp.archive_object_name, pp.archive_byte_size, pp.archive_sha256)
        if problem is None:
            try:
                env = json.loads(store.get(pp.archive_object_name))
                keys.unwrap(env["key_ref"], env["wrapped_data_key"])
            except Exception:                               # noqa: BLE001 — a missing key or a bad envelope alike
                problem = "key"
        if problem:
            audit.record(db, "ARCHIVE_CHECK_FAILED", target_table="project_purge", target_id=pp.project_purge_id,
                         detail={"purged_project_id": pp.project_id, "object_name": pp.archive_object_name,
                                 "error": CHECK_ERRORS[problem]})
            failed.append({"project_purge_id": pp.project_purge_id, "project_id": pp.project_id, "error": problem})
    return len(held), failed


def _reopened_since(db: Session, since) -> list[int]:
    q = select(AuditEvent.project_id).where(AuditEvent.event_type == "PROJECT_STATUS_CHANGED",
                                            AuditEvent.detail["from_behaviour"].astext == "CLOSED",
                                            AuditEvent.detail["behaviour"].astext == "OPEN")
    if since is not None:
        q = q.where(AuditEvent.occurred_at > since)
    return sorted(set(db.scalars(q)))


def _unfinished(db: Session) -> dict:
    keys_left = db.execute(text(
        "SELECT DISTINCT k.project_purge_id FROM project_purge_key k JOIN project_purge p USING (project_purge_id) "
        "WHERE p.purge_kind = 'DELETE' AND p.executed_at IS NOT NULL AND k.destroyed_at IS NULL")).scalars().all()
    waiting = db.scalars(select(ProjectPurge.project_purge_id).where(
        ProjectPurge.approved_at.is_not(None), ProjectPurge.executed_at.is_(None), ProjectPurge.cancelled_at.is_(None))
        .order_by(ProjectPurge.project_purge_id)).all()
    return {"delete_keys_outstanding": sorted(keys_left), "approved_not_run": list(waiting)}


def run(db: Session, store: ArchiveStore, keys: ProjectKeys) -> dict:
    since = _last_run(db)
    report = {"ran_at": datetime.now(timezone.utc).isoformat(), "since": since.isoformat() if since else None,
              "due": [{"project_id": d["project_id"], "client_code": d["client_code"], "project_code": d["project_code"],
                       "due_on": d["due_on"].isoformat(), "request_open": d["request_open"]}
                      for d in purge.due_projects(db)],
              "reopened": _reopened_since(db, since), **{f"backlog_{k}": v for k, v in archive.backlog(db).items()
                                                         if k != "oldest"},
              "baseline_files_failed": _baseline_files(db, store)}
    report["held_project_files"], report["project_files_failed"] = _held_project_files(db, store, keys)
    report["unfinished"] = _unfinished(db)
    report["needs_attention"] = bool(report["due"] or report["reopened"] or report["backlog_failing"]
                                     or report["baseline_files_failed"] or report["project_files_failed"]
                                     or report["unfinished"]["delete_keys_outstanding"])
    audit.record(db, "ARCHIVE_WEEKLY_CHECK", detail=report)
    db.commit()
    return report


def status(db: Session) -> dict:
    """For /admin (U5): the last run, and a warning when it is over 8 days old or never ran."""
    last = _last_run(db)
    ev = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "ARCHIVE_WEEKLY_CHECK")
                   .order_by(AuditEvent.occurred_at.desc()).limit(1))
    stale = last is None or datetime.now(timezone.utc) - last > STALE_AFTER
    return {"weekly_check_last_run": last, "weekly_check_stale": stale,
            "weekly_check_needs_attention": bool(ev and ev.detail.get("needs_attention"))}
