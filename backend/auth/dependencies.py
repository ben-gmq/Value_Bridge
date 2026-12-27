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
    return _session(creds, db)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> AppUser:
    user, claims = _session(creds, db)
    if claims.temporary:
        raise HTTPException(403, PASSWORD_CHANGE_REQUIRED)
    return user
