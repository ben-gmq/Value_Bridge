"""Login and first-run setup (§7.10, scaffold §1)."""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from auth.security import create_token, hash_password, verify_password
from config import get_settings
from models import AppUser, AuditEvent
from services import audit, passwords
from services.user_admin import check_ftc_address

BAD_LOGIN = "Incorrect email or password"
# M10: a real bcrypt check runs even for an unknown email, so timing does not reveal accounts.
_DUMMY_HASH = hash_password("value-bridge-timing-equaliser")


def _too_many_failures(db: Session, email: str) -> int | None:
    """B2 (SB-4): five failed sign-ins for one address in 15 minutes. Counted by the address typed, account or not, so
    the refusal reveals nothing; a good sign-in, or a password reset by an admin or the server owner, starts the count
    again. A refused attempt is not a failure, so the wait ends 15 minutes after the fifth wrong password at the latest.
    Returns the last counted failure's event id, or None below five."""
    since = select(func.max(AuditEvent.audit_event_id)).join(AppUser, func.lower(AppUser.email) == email).where(
        *passwords.recent(),
        ((AuditEvent.event_type == "LOGIN_OK") & (AuditEvent.app_user_id == AppUser.app_user_id))
        | (AuditEvent.event_type.in_((passwords.RESET, passwords.RESET_BY_CLI))
           & (AuditEvent.target_table == AppUser.__tablename__) & (AuditEvent.target_id == AppUser.app_user_id)))
    failed, last = db.execute(select(func.count(), func.max(AuditEvent.audit_event_id)).where(
        *passwords.recent(), AuditEvent.event_type == "LOGIN_FAILED", AuditEvent.detail["email"].astext == email,
        AuditEvent.audit_event_id > func.coalesce(since.scalar_subquery(), 0))).one()
    return last if failed >= passwords.MAX_GUESSES else None


def _refusal_recorded(db: Session, email: str, after: int) -> bool:
    """One LOGIN_REFUSED per lock, so a caller who goes on trying cannot fill the audit log (G3 sara M3)."""
    return bool(db.scalar(select(func.count()).select_from(AuditEvent).where(
        *passwords.recent(), AuditEvent.event_type == "LOGIN_REFUSED", AuditEvent.detail["email"].astext == email,
        AuditEvent.audit_event_id > after)))


def login(db: Session, email: str, password: str, remember_me: bool,
          source_ip: str | None) -> tuple[str, AppUser, bool]:
    typed = email.strip().lower()[:254]
    # One attempt per address at a time, so guesses sent together cannot all pass the count before any is written.
    db.execute(text("SELECT pg_advisory_xact_lock(4243, hashtext(:e))"), {"e": typed})
    locked_by = _too_many_failures(db, typed)
    if locked_by is not None:
        if not _refusal_recorded(db, typed, locked_by):
            audit.record(db, "LOGIN_REFUSED", detail={"email": typed}, source_ip=source_ip)
        db.commit()
        raise HTTPException(429, passwords.TOO_MANY)
    user = db.scalars(select(AppUser).where(func.lower(AppUser.email) == typed)).one_or_none()
    ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not user.is_active or not ok:
        # Same message either way — never distinguish "no such user" from "wrong password".
        audit.record(db, "LOGIN_FAILED", detail={"email": typed}, source_ip=source_ip)
        db.commit()
        raise HTTPException(401, BAD_LOGIN)
    temporary = passwords.is_temporary(db, user.app_user_id)      # G1: an admin-set password opens only its change
    user.last_login_at = datetime.now(UTC)
    audit.record(db, "LOGIN_OK", actor_id=user.app_user_id, source_ip=source_ip)
    db.commit()
    return create_token(user.app_user_id, remember_me, user.password_hash, temporary), user, temporary


def setup_enabled() -> bool:
    return get_settings().allow_first_run_setup


def setup_required(db: Session) -> bool:
    """False whenever setup is switched off (H1) — cloud environments never offer it."""
    return setup_enabled() and db.scalar(select(func.count()).select_from(AppUser)) == 0


def first_run_setup(db: Session, email: str, display_name: str, password: str) -> AppUser:
    """Creates the first platform admin. Permanently disabled once any user exists.
    The table lock stops two concurrent first-run requests both succeeding."""
    if not setup_enabled():
        raise HTTPException(404, "Not found")
    db.execute(select(func.pg_advisory_xact_lock(4242)))
    if not setup_required(db):
        raise HTTPException(409, "Setup is already complete")
    check_ftc_address(email)
    user = AppUser(email=email.strip(), display_name=display_name.strip(),
                   password_hash=hash_password(password), is_platform_admin=True,
                   user_kind="USER")                  # D-40: an admin falls back to USER (sara 7b L7)
    db.add(user)
    db.flush()
    audit.record(db, "FIRST_ADMIN_CREATED", actor_id=user.app_user_id,
                 target_table="app_user", target_id=user.app_user_id)
    db.commit()
    return user
