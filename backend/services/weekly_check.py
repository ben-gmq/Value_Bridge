import base64
import hashlib
import json
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import AuditEvent, BaselineArchive, CodeMaster, ImportBatch, Project, ProjectPurge, ProjectPurgeKey
from services import admin_grant, audit, instance, purge

EVENT = "WEEKLY_CHECK_RAN"
STALE_AFTER = timedelta(days=8)
MISSING = "the stored file is missing"
DIFFERS = "the stored file's size or sha256 differs from the record"
KEY_GONE = "the project key no longer unwraps the file"
UNREADABLE = "the stored file is not a readable archive envelope"


class Unreachable(RuntimeError):
    """The archive or key folder is not where the records say (wrong host, typo, share not mounted): nothing is
    checked, so a mis-set folder never marks a file failed for good (sara M1)."""


def check_reachable(db: Session, store, keys, instance_id: str) -> None:
    for root in (store.root, keys.root):
        if not root.is_dir():
            raise Unreachable(f"{root} is not a folder on this host")
    if (_current_written(db) or _held(db)) and not any(
            (store.root / i).is_dir() for i in (instance_id, *instance.ids(db))):
        raise Unreachable(f"{store.root} holds no folder for instance {instance_id}: the wrong archive folder?")


def _stored(store, name: str, size: int, sha: str) -> tuple[bytes | None, str | None]:
    try:
        blob = store.get(name)
    except (FileNotFoundError, ValueError):                                    # any other OSError stops the run
        return None, MISSING
    if len(blob) != size or hashlib.sha256(blob).hexdigest() != sha:
        return blob, DIFFERS
    return blob, None


def _current_written(db: Session) -> list[BaselineArchive]:
    newest = (select(BaselineArchive.baseline_id, BaselineArchive.archive_part,
                     func.max(BaselineArchive.file_seq).label("seq"))
              .group_by(BaselineArchive.baseline_id, BaselineArchive.archive_part).subquery())
    return list(db.scalars(select(BaselineArchive).join(newest, (newest.c.baseline_id == BaselineArchive.baseline_id)
                                                        & (newest.c.archive_part == BaselineArchive.archive_part)
                                                        & (newest.c.seq == BaselineArchive.file_seq))
                           .where(BaselineArchive.written_at.is_not(None), BaselineArchive.check_failed_at.is_(None))
                           .order_by(BaselineArchive.baseline_id, BaselineArchive.archive_part)))


def check_files(db: Session, store, actor_id: int) -> list[dict]:
    failed = []
    for row in _current_written(db):
        _, why = _stored(store, row.object_name, row.byte_size, row.file_sha256)
        if why is None:
            continue
        row.check_failed_at, row.last_check_error = func.now(), why
        row.updated_by, row.row_version = actor_id, row.row_version + 1
        db.flush()
        db.add(BaselineArchive(baseline_id=row.baseline_id, archive_part=row.archive_part, file_seq=row.file_seq + 1,
                               project_id=row.project_id, format_version=row.format_version, created_by=actor_id))
        audit.record(db, "ARCHIVE_CHECK_FAILED", actor_id=actor_id, project_id=row.project_id,
                     target_table="baseline_archive", target_id=row.baseline_id,
                     detail={"archive_part": row.archive_part, "file_seq": row.file_seq, "error": why})
        db.commit()
        failed.append({"project_id": row.project_id, "baseline_id": row.baseline_id, "archive_part": row.archive_part,
                       "file_seq": row.file_seq, "error": why, "replacement_file_seq": row.file_seq + 1})
    return failed


def _held(db: Session) -> list[ProjectPurge]:
    deleted = select(ProjectPurge.archive_purge_id).where(
        ProjectPurge.purge_kind == "DELETE_ARCHIVE", ProjectPurge.cancelled_at.is_(None),
        ProjectPurge.executed_at.is_not(None) | ProjectPurge.destroy_started_at.is_not(None))
    return list(db.scalars(select(ProjectPurge).where(
        ProjectPurge.purge_kind == "ARCHIVE", ProjectPurge.executed_at.is_not(None),
        ProjectPurge.project_purge_id.not_in(deleted)).order_by(ProjectPurge.project_purge_id)))


def _unwrap_error(blob: bytes, keys) -> str | None:
    try:
        env = json.loads(blob)
        ref, wrapped = env["key_ref"], base64.b64decode(env["wrapped_data_key"])
    except Exception:                                                          # noqa: BLE001 — any failure: not an envelope
        return UNREADABLE
    try:
        keys.unwrap(ref, wrapped)
        return None
    except Exception:                                                          # noqa: BLE001 — KeyMissing or a failed unwrap
        return KEY_GONE


def check_held(db: Session, store, keys, actor_id: int) -> list[dict]:
    out = []
    for p in _held(db):
        blob, why = _stored(store, p.archive_object_name, p.archive_byte_size, p.archive_sha256)
        if why is None:
            why = _unwrap_error(blob, keys)
        p.archive_checked_at, p.archive_check_error = func.now(), why
        p.updated_by, p.row_version = actor_id, p.row_version + 1
        if why is not None:
            audit.record(db, "ARCHIVE_HELD_CHECK_FAILED", actor_id=actor_id, target_table="project_purge",
                         target_id=p.project_purge_id, detail={"project_code": p.project_code, "error": why})
        db.commit()
        out.append({"project_purge_id": p.project_purge_id, "project_code": p.project_code, "ok": why is None,
                    "error": why})
    return out


def last_run(db: Session) -> dict:
    ev = db.scalar(select(AuditEvent).where(AuditEvent.event_type == EVENT)
                   .order_by(AuditEvent.occurred_at.desc(), AuditEvent.audit_event_id.desc()).limit(1))
    now = db.scalar(select(func.now()))
    if ev is None:
        return {"ran_at": None, "summary": None, "stale": True}
    return {"ran_at": ev.occurred_at, "summary": ev.detail.get("summary"), "stale": now - ev.occurred_at > STALE_AFTER}


def card(db: Session) -> dict:
    failing = [{"project_purge_id": p.project_purge_id, "project_code": p.project_code,
                "checked_at": p.archive_checked_at, "error": p.archive_check_error}
               for p in _held(db) if p.archive_check_error]
    return {"last_run": last_run(db), "held_failing": failing, "admin": admin_grant.weekly_admin_lines(db)}


def _reopened_since(db: Session, since) -> list[dict]:
    q = select(AuditEvent).where(AuditEvent.event_type == "PROJECT_REOPENED")
    if since is not None:
        q = q.where(AuditEvent.occurred_at > since)
    events = db.scalars(q.order_by(AuditEvent.occurred_at)).all()
    codes = dict(db.execute(select(Project.project_id, Project.project_code).where(
        Project.project_id.in_([e.project_id for e in events] or [-1]))).all())
    return [{"project_id": e.project_id, "project_code": codes.get(e.project_id), "reopened_at": e.occurred_at,
             "was_closed_on": (e.detail or {}).get("was_closed_on")} for e in events]


def _unfinished_removals(db: Session) -> list[dict]:
    rows = []
    for p in db.scalars(select(ProjectPurge).where(ProjectPurge.cancelled_at.is_(None)).order_by(
            ProjectPurge.project_purge_id)):
        keys_left = 0
        if p.executed_at is not None and p.purge_kind == "DELETE":
            keys_left = db.scalar(select(func.count()).select_from(ProjectPurgeKey).where(
                ProjectPurgeKey.project_purge_id == p.project_purge_id, ProjectPurgeKey.destroyed_at.is_(None)))
        state = purge.state(p)
        if state in ("OPEN", "APPROVED") or keys_left:
            rows.append({"project_purge_id": p.project_purge_id, "purge_kind": p.purge_kind,
                         "project_code": p.project_code, "state": state, "keys_outstanding": keys_left})
    return rows


IMPORT_WINDOW = timedelta(days=7)


def import_lines(db: Session) -> list[dict]:
    start = func.now() - IMPORT_WINDOW
    rejected = dict(db.execute(
        select(ImportBatch.target_entity, func.count())
        .join(CodeMaster, CodeMaster.code_id == ImportBatch.status_code_id)
        .where(CodeMaster.category == "IMPORT_STATUS", CodeMaster.code == "REJECTED", ImportBatch.updated_at >= start)
        .group_by(ImportBatch.target_entity)).all())
    failed = dict(db.execute(
        select(ImportBatch.target_entity, func.count()).select_from(AuditEvent)
        .join(ImportBatch, ImportBatch.import_batch_id == AuditEvent.target_id)
        .where(AuditEvent.event_type == "IMPORT_COMMIT_FAILED", AuditEvent.target_table == "import_batch",
               AuditEvent.occurred_at >= start)
        .group_by(ImportBatch.target_entity)).all())
    return [{"target": t, "rejected": rejected.get(t, 0), "failed_commits": failed.get(t, 0)}
            for t in sorted(set(rejected) | set(failed))]


def report(db: Session, since) -> dict:
    ov = purge.overview(db)
    return {"due_for_archiving": ov["due_for_archiving"], "reopened_since_last_run": _reopened_since(db, since),
            "owed_files": ov["archive_backlog"], "unfinished_removals": _unfinished_removals(db),
            "live_platform_admins": ov["live_platform_admins"], "approvers_required": ov["approvers_required"],
            "admin": admin_grant.weekly_admin_lines(db), "imports": import_lines(db)}


def run(db: Session, store, keys, actor_id: int, operator: str) -> dict:
    since = last_run(db)["ran_at"]
    failed = check_files(db, store, actor_id)
    held = check_held(db, store, keys, actor_id)
    rep = report(db, since) | {"failed_files": failed, "held_archives": held}
    summary = {"due": len(rep["due_for_archiving"]), "reopened": len(rep["reopened_since_last_run"]),
               "owed_files": sum(o["owed_files"] for o in rep["owed_files"]), "failed_files": len(failed),
               "held_archives": len(held), "held_failing": sum(1 for h in held if not h["ok"]),
               "unfinished_removals": len(rep["unfinished_removals"]),
               "admins_without_a_grant": len(rep["admin"]["admins_without_a_grant"]),
               "open_admin_requests_over_7_days": len(rep["admin"]["open_over_7_days"])}
    audit.record(db, EVENT, actor_id=actor_id, target_table="weekly_check",
                 detail={"summary": summary, "operator": operator[:200]})
    db.commit()
    return rep | {"summary": summary}
