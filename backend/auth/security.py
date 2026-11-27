"""Password hashing and JWT. The token carries the SUBJECT ONLY (finding S4): no role, no
admin flag — both are re-read from the database on every request.

G1 (password reset and change): the token also carries `pwf`, a keyed fingerprint of the password hash it was issued
against, so a reset or a change ends every other session on its next request (the hash, and so the fingerprint,
changes), and `tmp` when it was issued for a temporary password an admin set — such a token opens only the
change-password route and /auth/me (auth.dependencies)."""
import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from config import get_settings

ALGORITHM = "HS256"


def _pw(password: str) -> bytes:
    # bcrypt reads at most 72 bytes; truncate explicitly rather than reject (FTC-PC landmine 7).
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_pw(password), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_pw(password), password_hash.encode())
    except ValueError:
        return False


def password_fingerprint(password_hash: str) -> str:
    """Keyed with the JWT secret, so the token never carries anything derived from the hash alone."""
    key = get_settings().jwt_secret_key.encode()
    return hmac.new(key, password_hash.encode(), hashlib.sha256).hexdigest()[:32]


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    pwf: str
    temporary: bool
    remember_me: bool


def create_token(user_id: int, remember_me: bool, password_hash: str, temporary: bool = False) -> str:
    s = get_settings()
    days = s.token_days_remember if remember_me else s.token_days_default
    exp = datetime.now(UTC) + timedelta(days=days)
    claims = {"sub": str(user_id), "exp": exp, "pwf": password_fingerprint(password_hash)}
    if remember_me:
        claims["rm"] = True              # so the token a password change hands back keeps the same lifetime
    if temporary:
        claims["tmp"] = True
    return jwt.encode(claims, s.jwt_secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> TokenClaims | None:
    """None for anything unreadable, expired, or issued before G1 (no `pwf`) — those sign in again once."""
    try:
        claims = jwt.decode(token, get_settings().jwt_secret_key, algorithms=[ALGORITHM],
                            options={"require": ["sub", "exp", "pwf"]})
        return TokenClaims(int(claims["sub"]), str(claims["pwf"]), claims.get("tmp") is True,
                           claims.get("rm") is True)
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
