"""/auth — at the root, not under /api/v1 (FTC-PC landmine 6: the frontend depends on it)."""
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from auth.dependencies import session_user
from database import get_db
from routers.guards import GuardedRouter, authenticated, public
from schemas.common import (LoginIn, MeOut, PasswordChangeIn, PasswordChangeOut, SetupIn, TokenOut,
                            UserOut)
from services import auth_service, passwords

router = GuardedRouter(prefix="/auth", tags=["auth"])
_public = public()
_session = authenticated(temporary_password_ok=True)     # G1: the two routes a temporary password reaches


@router.post("/login", response_model=TokenOut, **_public.route)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else None
    token, user, temporary = auth_service.login(db, body.email, body.password, body.remember_me, ip)
    return TokenOut(access_token=token, user=UserOut.model_validate(user), must_change_password=temporary)


@router.get("/setup", **_public.route)
def setup_status(db: Session = Depends(get_db)):
    return {"setup_required": auth_service.setup_required(db)}


@router.post("/setup", response_model=UserOut, status_code=201, **_public.route)
def setup(body: SetupIn, db: Session = Depends(get_db)):
    return auth_service.first_run_setup(db, body.email, body.display_name, body.password)


@router.get("/me", response_model=MeOut, **_session.route)
def me(session: tuple = Depends(session_user), db: Session = Depends(get_db)):
    # D-40: no grant to describe — the admin flag and the kind decide; a project's own level comes
    # with GET /projects/{id} (my_access_level), since a restricted project may cap it.
    user, claims = session
    return MeOut(user=UserOut.model_validate(user), user_kind=user.user_kind,
                 scope="PLATFORM_ADMIN" if user.is_platform_admin else "STAFF",
                 must_change_password=claims.temporary)


@router.post("/password", response_model=PasswordChangeOut, **_session.route)
def change_password(body: PasswordChangeIn, request: Request, session: tuple = Depends(session_user),
                    db: Session = Depends(get_db)):
    """G1: the signed-in user changes their own password; this session gets a fresh token, every other one ends."""
    user, claims = session
    ip = request.client.host if request.client else None
    token = passwords.change_password(db, user, claims.remember_me, body.current_password, body.new_password, ip)
    return PasswordChangeOut(access_token=token)
