import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth.security import create_token, hash_password, verify_password
from models import AppUser, AuditEvent, PlatformAdminGrant
from services import audit
from services.user_admin import SET_AT_CREATION, check_password

RESET = "PASSWORD_RESET"
CHANGED = "PASSWORD_CHANGED"
RESET_BY_CLI = "PASSWORD_RESET_BY_CLI"
CHANGE_FAILED = "PASSWORD_CHANGE_FAILED"
PASSWORD_EVENTS = (RESET, CHANGED, RESET_BY_CLI, SET_AT_CREATION)
TEMPORARY = (RESET, SET_AT_CREATION)
RESET_HOLD = timedelta(days=30)
MAX_GUESSES, GUESS_WINDOW = 5, timedelta(minutes=15)
TOO_MANY = ("Too many wrong passwords. Wait 15 minutes and try again, or ask an administrator to reset it. "
            "Administrators: ask Fortience IS.")

_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def temporary_password() -> str:
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))


def is_temporary(db: Session, user_id: int) -> bool:
    latest = db.scalar(select(AuditEvent.event_type)
                       .where(AuditEvent.target_table == AppUser.__tablename__, AuditEvent.target_id == user_id,
                              AuditEvent.event_type.in_(PASSWORD_EVENTS))
                       .order_by(AuditEvent.audit_event_id.desc()).limit(1))
    return latest in TEMPORARY


def _resets(db: Session, user_ids: set[int]) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent)
                           .where(AuditEvent.target_table == AppUser.__tablename__,
                                  AuditEvent.target_id.in_(user_ids or {-1}), AuditEvent.event_type == RESET)
                           .order_by(AuditEvent.occurred_at.desc(), AuditEvent.audit_event_id.desc())))


def last_reset(db: Session, user_ids: set[int]) -> dict[int, AuditEvent]:
    out: dict[int, AuditEvent] = {}
    for e in _resets(db, user_ids):
        out.setdefault(e.target_id, e)
    return out


def reset_refusal(db: Session, user_id: int, actor_id: int | None) -> str | None:
    resets = _resets(db, {user_id})
    if actor_id is not None and any(e.app_user_id == actor_id for e in resets):
        return ("You reset this user's password, so another admin must request and approve their admin rights "
                "(PW-4)")
    if resets and db.scalar(select(func.now())) - resets[0].occurred_at < RESET_HOLD:
        return ("This user's password was reset in the app in the last 30 days, so admin rights cannot be "
                "requested or approved until then (PW-4)")
    if is_temporary(db, user_id):        # sara HIGH: whoever set it still knows it, however long ago (PW-4, PW-5)
        return ("This user has not yet chosen their own password, so admin rights cannot be requested or approved "
                "until they sign in and change it (PW-4)")
    return None


def reset_password(db: Session, actor: AppUser, user_id: int) -> str:
    user = db.scalar(select(AppUser).where(AppUser.app_user_id == user_id)
                     .with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise HTTPException(404, "Not found")
    if user.app_user_id == actor.app_user_id:
        raise HTTPException(422, "Use Change password for your own account")
    if not user.is_active:
        raise HTTPException(422, "This account is deactivated; a deactivated account's password is not reset")
    if user.is_platform_admin:
        raise HTTPException(422, "An administrator's password is reset by the server owner, not in the app")
    if db.scalar(select(PlatformAdminGrant.platform_admin_grant_id)
                 .where(PlatformAdminGrant.target_user_id == user_id, PlatformAdminGrant.approved_at.is_(None),
                        PlatformAdminGrant.rejected_at.is_(None), PlatformAdminGrant.cancelled_at.is_(None))):
        # One admin could otherwise take over an account a second admin is about to make an admin.
        raise HTTPException(422, "This user has an open request for admin rights; settle it first")
    password = temporary_password()
    user.password_hash = hash_password(password)
    user.updated_by = actor.app_user_id
    audit.record(db, RESET, actor_id=actor.app_user_id, target_table=AppUser.__tablename__, target_id=user_id,
                 detail={"email": user.email})
    db.commit()
    return password


def recent():
    """Only events of the last 15 minutes that belong to no project, as every sign-in and password event does: with both
    conditions the count reads ix_audit_event_project, not the whole audit log (G3 sara M3)."""
    return AuditEvent.project_id.is_(None), AuditEvent.occurred_at > func.now() - GUESS_WINDOW


def _too_many_guesses(db: Session, user_id: int) -> bool:
    mine = (*recent(), AuditEvent.target_table == AppUser.__tablename__, AuditEvent.target_id == user_id)
    since = select(func.max(AuditEvent.audit_event_id)).where(*mine, AuditEvent.event_type.in_(PASSWORD_EVENTS))
    return db.scalar(select(func.count()).select_from(AuditEvent).where(
        *mine, AuditEvent.event_type == CHANGE_FAILED,
        AuditEvent.audit_event_id > func.coalesce(since.scalar_subquery(), 0))) >= MAX_GUESSES


def change_password(db: Session, user: AppUser, remember_me: bool, current: str, new: str,
                    source_ip: str | None) -> str:
    """The signed-in user changes their own password. Returns a fresh token for this session; every other session
    ends, since its password fingerprint no longer matches. The row is locked and re-read first, so two changes (or
    a change and an admin reset) cannot both check against the same old hash."""
    locked = db.scalar(select(AppUser).where(AppUser.app_user_id == user.app_user_id)
                       .with_for_update().execution_options(populate_existing=True))
    if _too_many_guesses(db, user.app_user_id):              # under the row lock, so guesses are counted in turn
        raise HTTPException(429, TOO_MANY)
    if not verify_password(current, locked.password_hash):
        audit.record(db, CHANGE_FAILED, actor_id=user.app_user_id, target_table=AppUser.__tablename__,
                     target_id=user.app_user_id, source_ip=source_ip)
        db.commit()
        raise HTTPException(422, "Your current password is not right")
    check_password(new, "The new password")
    if verify_password(new, locked.password_hash):
        raise HTTPException(422, "The new password must be different from the current one")
    locked.password_hash = hash_password(new)
    locked.updated_by = user.app_user_id
    audit.record(db, CHANGED, actor_id=user.app_user_id, target_table=AppUser.__tablename__,
                 target_id=user.app_user_id, source_ip=source_ip)
    db.commit()
    return create_token(locked.app_user_id, remember_me, locked.password_hash)
