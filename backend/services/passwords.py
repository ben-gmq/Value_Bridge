"""Password reset and change (go-live gate G1; design A-14: an admin resets, no e-mail).

- An admin resets a user's password: the app makes a temporary one, shown to the admin once and never stored, logged
  or returned again. The user's next sign-in with it reaches only the change-password route (auth.dependencies).
- Every user changes their own password; the session that changed it stays signed in, every other one ends.
- An admin account is never reset here (Ben 2026-11-27, decision 1a): one admin who could reset another could sign in
  as them and approve their own admin request. The server owner resets an admin with scripts.reset_admin_password.

Whether a password is temporary is read from the audit trail — the latest password event for the user — so no column
is needed: PASSWORD_RESET makes it temporary, PASSWORD_CHANGED or PASSWORD_RESET_BY_CLI ends that."""
import secrets

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.security import create_token, hash_password, verify_password
from models import AppUser, AuditEvent, PlatformAdminGrant
from services import audit
from services.user_admin import MIN_PASSWORD

RESET = "PASSWORD_RESET"
CHANGED = "PASSWORD_CHANGED"
RESET_BY_CLI = "PASSWORD_RESET_BY_CLI"
CHANGE_FAILED = "PASSWORD_CHANGE_FAILED"
PASSWORD_EVENTS = (RESET, CHANGED, RESET_BY_CLI)

# No 0/O, 1/l/I: the admin reads it out or pastes it into a chat.
_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_PASSWORD = 200


def temporary_password() -> str:
    """Three groups of four, e.g. `Xk7m-Pq2r-Tz9w` — about 70 bits."""
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))


def is_temporary(db: Session, user_id: int) -> bool:
    latest = db.scalar(select(AuditEvent.event_type)
                       .where(AuditEvent.target_table == AppUser.__tablename__, AuditEvent.target_id == user_id,
                              AuditEvent.event_type.in_(PASSWORD_EVENTS))
                       .order_by(AuditEvent.audit_event_id.desc()).limit(1))
    return latest == RESET


def reset_password(db: Session, actor: AppUser, user_id: int) -> str:
    """Platform admin only (route guard). Returns the temporary password — the only time it exists in plain text."""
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


def change_password(db: Session, user: AppUser, remember_me: bool, current: str, new: str,
                    source_ip: str | None) -> str:
    """The signed-in user changes their own password. Returns a fresh token for this session; every other session
    ends, since its password fingerprint no longer matches. The row is locked and re-read first, so two changes (or
    a change and an admin reset) cannot both check against the same old hash."""
    locked = db.scalar(select(AppUser).where(AppUser.app_user_id == user.app_user_id)
                       .with_for_update().execution_options(populate_existing=True))
    if not verify_password(current, locked.password_hash):
        audit.record(db, CHANGE_FAILED, actor_id=user.app_user_id, target_table=AppUser.__tablename__,
                     target_id=user.app_user_id, source_ip=source_ip)
        db.commit()
        raise HTTPException(422, "Your current password is not right")
    if not MIN_PASSWORD <= len(new) <= MAX_PASSWORD:
        raise HTTPException(422, f"The new password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters")
    if verify_password(new, locked.password_hash):
        raise HTTPException(422, "The new password must be different from the current one")
    locked.password_hash = hash_password(new)
    locked.updated_by = user.app_user_id
    audit.record(db, CHANGED, actor_id=user.app_user_id, target_table=AppUser.__tablename__,
                 target_id=user.app_user_id, source_ip=source_ip)
    db.commit()
    return create_token(locked.app_user_id, remember_me, locked.password_hash)
