"""current_user — the per-request dependency. Re-reads the user every request (finding S4),
so deactivating someone takes effect on their very next call.

G1: a token whose password fingerprint no longer matches the user's password hash is refused (401) — a reset or a
change has ended that session. A token issued for a temporary password is refused everywhere (403) except the two
routes that take `session_user`: /auth/me and /auth/password, so the user can only change it."""
import hmac

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from auth.security import TokenClaims, decode_token, password_fingerprint
from database import get_db
from models import AppUser

_bearer = HTTPBearer(auto_error=False)

PASSWORD_CHANGE_REQUIRED = "Change your temporary password before you go on"


def _session(creds: HTTPAuthorizationCredentials | None, db: Session) -> tuple[AppUser, TokenClaims]:
    claims = decode_token(creds.credentials) if creds else None
    user = db.get(AppUser, claims.user_id) if claims else None
    if (user is None or not user.is_active
            or not hmac.compare_digest(claims.pwf, password_fingerprint(user.password_hash))):
        raise HTTPException(401, "Not authenticated")
    return user, claims


def session_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> tuple[AppUser, TokenClaims]:
    """The signed-in user and their token's claims, temporary password or not. Only /auth/me and /auth/password."""
    return _session(creds, db)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> AppUser:
    user, claims = _session(creds, db)
    if claims.temporary:
        raise HTTPException(403, PASSWORD_CHANGE_REQUIRED)
    return user
