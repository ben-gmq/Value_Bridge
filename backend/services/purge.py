"""Requests to take a project out of VB (slice16_spec §7, §9, §15a, §20; schema §3.2, §12.5; AR-1, AR-5, AR-9, AR-11,
AR-13, Q-73, Q15). The one owner of `project_purge` writes from the app. Nothing here deletes anything: execution is
the owner-run `scripts/purge_project.py` (spec §9: there is no HTTP route that deletes).

Kinds: ARCHIVE (only once the project is due — two years after it closed, AR-11), DELETE (a contract, any time,
Q15) and DELETE_ARCHIVE (an executed ARCHIVE's keys and files, AR-9). Every request names a reason and is confirmed
by typing `<client_code>/<project_code>` (R3); a different live platform admin approves (four eyes, R2), the same
code typed again; any platform admin may cancel an open one. While an ARCHIVE or DELETE is open every write to the
project is refused (services/access.refuse_if_purge_pending, Q-73).

AR-13 (a), the interim independence rule, with build assumption A-16-9: an approver's standing as platform admin dates
from their latest admin event — PLATFORM_ADMIN_GRANTED naming them, FIRST_ADMIN_CREATED or ADMIN_CREATED_BY_CLI by
them. The approval is refused when that event was made by the requester, is under 30 days old, or does not exist.

Purge events are audited with project_id NULL and the ids in `detail` (Q-69 b), so they survive the purge."""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from models import AppUser, AuditEvent, Client, Project, ProjectPurge
from services import audit
from services.baseline import local_today

KINDS = ("ARCHIVE", "DELETE", "DELETE_ARCHIVE")
INDEPENDENCE = timedelta(days=30)
ADMIN_EVENTS = ("PLATFORM_ADMIN_GRANTED", "FIRST_ADMIN_CREATED", "ADMIN_CREATED_BY_CLI")
# The purge record a purge never deletes (S8; migration 0075 names the same seven in its trigger function).
KEPT_EVENTS = ("PURGE_REQUESTED", "PURGE_APPROVED", "PURGE_CANCELLED", "PURGE_ARCHIVE_WRITTEN", "PROJECT_PURGED",
               "PURGE_KEYS_DESTROYED", "PURGE_ARCHIVE_DELETED")


def _live_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(AppUser).where(AppUser.is_active, AppUser.is_platform_admin))


def _two_admins(db: Session) -> None:
    if _live_admins(db) < 2:
        raise HTTPException(409, "At least two FTC platform admins must exist before a project can be archived or "
                                 "deleted (four eyes)")


def _reason(reason: str | None) -> str:
    r = (reason or "").strip()
    if not r:
        raise HTTPException(422, "Give the reason: the contract clause, or Ben's instruction")
    if len(r) > 2000:
        raise HTTPException(422, "The reason is longer than 2000 characters")
    return r


def _confirm(client_code: str, project_code: str, typed: str | None) -> None:
    want = f"{client_code}/{project_code}"
    if (typed or "").strip() != want:
        raise HTTPException(422, f"Type {want} to confirm")


def due_on(closed_on: date | None) -> date | None:
    """AR-1: two years after the project closed (closed_on, AR-8)."""
    if closed_on is None:
        return None
    try:
        return closed_on.replace(year=closed_on.year + 2)
    except ValueError:                                                  # 29 February
        return closed_on.replace(year=closed_on.year + 2, day=28)


def _event(db: Session, kind: str, actor_id: int, pp: ProjectPurge, **extra) -> None:
    audit.record(db, kind, actor_id=actor_id, project_id=None, target_table="project_purge",
                 target_id=pp.project_purge_id,
                 detail={"project_purge_id": pp.project_purge_id, "project_id": pp.project_id,
                         "purge_kind": pp.purge_kind, "project_code": pp.project_code, **extra})


def out(db: Session, pp: ProjectPurge) -> dict:
    client = db.get(Client, pp.client_id)
    state = ("cancelled" if pp.cancelled_at else "executed" if pp.executed_at else
             "approved" if pp.approved_at else "requested")
    return {"project_purge_id": pp.project_purge_id, "project_id": pp.project_id, "purge_kind": pp.purge_kind,
            "client_code": client.client_code if client else None, "project_code": pp.project_code,
            "reason": pp.reason, "state": state, "archive_purge_id": pp.archive_purge_id,
            "requested_at": pp.requested_at, "requested_by_user_id": pp.requested_by_user_id,
            "approved_at": pp.approved_at, "approved_by_user_id": pp.approved_by_user_id,
            "runnable_from": pp.approved_at + timedelta(hours=24) if pp.approved_at and not pp.executed_at else None,
            "cancelled_at": pp.cancelled_at, "executed_at": pp.executed_at,
            "backups_age_out_on": pp.backups_age_out_on, "archive_object_name": pp.archive_object_name,
            "files_deleted_at": pp.files_deleted_at, "row_version": pp.row_version}


def request(db: Session, actor: AppUser, project_id: int, kind: str, reason: str | None,
            confirm_text: str | None) -> dict:
    """ARCHIVE or DELETE of a live project. The project row is locked FOR UPDATE, so a write already holding it (FOR
    KEY SHARE) finishes first and every later write sees the open request."""
    if kind not in ("ARCHIVE", "DELETE"):
        raise HTTPException(422, "kind is ARCHIVE or DELETE here; an archive is deleted from its ARCHIVE request")
    r = _reason(reason)
    p = db.scalars(select(Project).where(Project.project_id == project_id).with_for_update(of=Project)).one_or_none()
    if p is None:
        raise HTTPException(404, "Not found")
    client = db.get(Client, p.client_id)
    _confirm(client.client_code, p.project_code, confirm_text)
    if kind == "ARCHIVE":                                                # AR-11: only when due
        due = due_on(p.closed_on)
        if due is None:
            raise HTTPException(409, "Only a closed project is archived; close it first")
        if due > local_today():
            raise HTTPException(409, f"{p.project_code} is due for archiving on {due.isoformat()}; an earlier removal "
                                     "is a contract DELETE")
    _two_admins(db)
    if db.scalar(select(ProjectPurge.project_purge_id).where(
            ProjectPurge.project_id == project_id, ProjectPurge.executed_at.is_(None),
            ProjectPurge.cancelled_at.is_(None))) is not None:
        raise HTTPException(409, "This project already has an open request")
    pp = ProjectPurge(project_id=p.project_id, client_id=p.client_id, project_code=p.project_code, purge_kind=kind,
                      reason=r, requested_by_user_id=actor.app_user_id)
    db.add(pp)
    db.flush()
    _event(db, "PURGE_REQUESTED", actor.app_user_id, pp)
    db.commit()
    db.refresh(pp)
    return out(db, pp)


def request_delete_archive(db: Session, actor: AppUser, archive: ProjectPurge, reason: str | None,
                           confirm_text: str | None) -> dict:
    """AR-9: the archive of an executed ARCHIVE — its keys destroyed and files deleted, four eyes as any purge."""
    if archive.purge_kind != "ARCHIVE" or archive.executed_at is None:
        raise HTTPException(409, "Only an executed ARCHIVE has an archive to delete")
    r = _reason(reason)
    client = db.get(Client, archive.client_id)
    _confirm(client.client_code, archive.project_code, confirm_text)
    _two_admins(db)
    if db.scalar(select(ProjectPurge.project_purge_id).where(ProjectPurge.archive_purge_id == archive.project_purge_id,
                                                             ProjectPurge.cancelled_at.is_(None))) is not None:
        raise HTTPException(409, "This archive already has a deletion request")
    pp = ProjectPurge(project_id=archive.project_id, client_id=archive.client_id, project_code=archive.project_code,
                      purge_kind="DELETE_ARCHIVE", archive_purge_id=archive.project_purge_id, reason=r,
                      requested_by_user_id=actor.app_user_id)
    db.add(pp)
    db.flush()
    _event(db, "PURGE_REQUESTED", actor.app_user_id, pp, archive_purge_id=archive.project_purge_id)
    db.commit()
    db.refresh(pp)
    return out(db, pp)


def _admin_since(db: Session, user_id: int) -> AuditEvent | None:
    """A-16-9: the latest event that made this user a platform admin."""
    return db.scalars(select(AuditEvent).where(or_(
        (AuditEvent.event_type == "PLATFORM_ADMIN_GRANTED") & (AuditEvent.target_table == "app_user")
        & (AuditEvent.target_id == user_id),
        AuditEvent.event_type.in_(("FIRST_ADMIN_CREATED", "ADMIN_CREATED_BY_CLI")) & (AuditEvent.app_user_id == user_id)))
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.audit_event_id.desc()).limit(1)).one_or_none()


def independent(db: Session, approver_id: int, requester_id: int) -> str | None:
    """AR-13 (a): None when the approver is independent of the requester, else why not."""
    ev = _admin_since(db, approver_id)
    if ev is None:
        return "no record shows when you became a platform admin"
    if ev.event_type == "PLATFORM_ADMIN_GRANTED" and ev.app_user_id == requester_id:
        return "the requester made you a platform admin"
    if ev.occurred_at > db.scalar(select(func.now())) - INDEPENDENCE:
        return "you became a platform admin less than 30 days ago"
    return None


def approve(db: Session, actor: AppUser, pp: ProjectPurge, row_version: int, confirm_text: str | None) -> dict:
    db.refresh(pp, with_for_update={"of": ProjectPurge})
    if pp.row_version != row_version:
        raise HTTPException(409, "Updated by another user. Please refresh.")
    if pp.cancelled_at or pp.executed_at or pp.approved_at:
        raise HTTPException(409, "Only an open, unapproved request can be approved")
    if pp.requested_by_user_id == actor.app_user_id:
        raise HTTPException(403, "A different platform admin must approve (four eyes)")
    why = independent(db, actor.app_user_id, pp.requested_by_user_id)
    if why:
        raise HTTPException(403, f"You cannot approve this request: {why}")
    client = db.get(Client, pp.client_id)
    _confirm(client.client_code, pp.project_code, confirm_text)
    _two_admins(db)
    pp.approved_by_user_id = actor.app_user_id
    pp.approved_at = func.now()                                          # the guard forces now() as well
    pp.updated_by = actor.app_user_id
    db.flush()
    _event(db, "PURGE_APPROVED", actor.app_user_id, pp)
    db.commit()
    db.refresh(pp)
    return out(db, pp)


def cancel(db: Session, actor: AppUser, pp: ProjectPurge, row_version: int) -> dict:
    """Any platform admin, any time before execution — cancelling is the safe direction."""
    db.refresh(pp, with_for_update={"of": ProjectPurge})
    if pp.row_version != row_version:
        raise HTTPException(409, "Updated by another user. Please refresh.")
    if pp.cancelled_at or pp.executed_at:
        raise HTTPException(409, "Only an open request can be cancelled")
    pp.cancelled_by_user_id = actor.app_user_id
    pp.cancelled_at = func.now()
    pp.updated_by = actor.app_user_id
    db.flush()
    _event(db, "PURGE_CANCELLED", actor.app_user_id, pp)
    db.commit()
    db.refresh(pp)
    return out(db, pp)


def list_requests(db: Session) -> list[dict]:
    return [out(db, pp) for pp in db.scalars(select(ProjectPurge).order_by(ProjectPurge.project_purge_id.desc()))]


def due_projects(db: Session) -> list[dict]:
    """AR-1: closed two years ago or more, with no ARCHIVE or DELETE request open — the weekly reminder's list."""
    today = local_today()
    rows = db.execute(select(Project, Client).join(Client, Client.client_id == Project.client_id)
                      .where(Project.closed_on.is_not(None),
                             Project.closed_on <= text("(:t)::date - interval '2 years'").bindparams(t=today))
                      .order_by(Project.closed_on, Project.project_id)).all()
    open_ = set(db.scalars(select(ProjectPurge.project_id).where(ProjectPurge.executed_at.is_(None),
                                                                 ProjectPurge.cancelled_at.is_(None))))
    return [{"project_id": p.project_id, "client_code": c.client_code, "project_code": p.project_code,
             "closed_on": p.closed_on, "due_on": due_on(p.closed_on), "request_open": p.project_id in open_}
            for p, c in rows]


def admin_status(db: Session) -> dict:
    """For /admin: whether four eyes is possible at all (AR-5), and the weekly check's last run (U5)."""
    from services import archive_check
    n = _live_admins(db)
    return {"live_platform_admins": n, "four_eyes_possible": n >= 2, **archive_check.status(db)}
