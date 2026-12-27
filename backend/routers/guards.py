from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from auth.dependencies import current_user, session_user
from database import get_db
from models import AppUser
from services import access

GUARD_KEY = "x-vb-guard"
# Every guard dependency ever built, by identity → its kind. Criterion 49 checks that each
# route's declared kind is backed by an attached dependency of the same kind — a hand-written
# openapi_extra marker without the real Depends cannot pass (sara H2d).
GUARD_DEPS: dict[int, "Guard"] = {}


class Guard(str, Enum):
    PUBLIC = "PUBLIC"
    AUTHENTICATED = "AUTHENTICATED"
    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    PROJECT_CTX = "PROJECT_CTX"
    OBJECT_GUARD = "OBJECT_GUARD"
    PROGRAM_CTX = "PROGRAM_CTX"


class RouteDefinitionError(RuntimeError):
    pass


@dataclass(frozen=True)
class GuardSpec:
    kind: Guard
    dep: Callable[..., Any]
    min_level: str | None = None
    model: type | None = None
    component: object = None
    extra: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        GUARD_DEPS[id(self.dep)] = self.kind

    @property
    def route(self) -> dict:
        comp = self.component
        if callable(comp):
            comp = f"<{comp.__name__}>"
        elif isinstance(comp, tuple):
            comp = list(comp)
        return {"dependencies": [Depends(self.dep)],
                "openapi_extra": {GUARD_KEY: {"kind": self.kind.value, "min_level": self.min_level,
                                              "model": self.model.__name__ if self.model else None,
                                              "component": comp}}}


class GuardedRouter(APIRouter):
    def add_api_route(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        extra = kwargs.get("openapi_extra") or {}
        if GUARD_KEY not in extra:
            methods = ",".join(sorted(kwargs.get("methods") or []))
            raise RouteDefinitionError(f"{methods} {self.prefix}{path} declares no guard")
        super().add_api_route(path, endpoint, **kwargs)


def _public() -> None:
    return None


def public() -> GuardSpec:
    return GuardSpec(Guard.PUBLIC, _public)


def authenticated(temporary_password_ok: bool = False) -> GuardSpec:
    if temporary_password_ok:
        def dep(session: tuple = Depends(session_user)) -> AppUser:
            return session[0]
    else:
        def dep(user: AppUser = Depends(current_user)) -> AppUser:
            return user
    return GuardSpec(Guard.AUTHENTICATED, dep)


def platform_admin() -> GuardSpec:
    def dep(user: AppUser = Depends(current_user)) -> AppUser:
        if not user.is_platform_admin:
            raise HTTPException(403, "Platform administrators only")
        return user
    return GuardSpec(Guard.PLATFORM_ADMIN, dep)


def project_ctx(min_level: str, component: str | tuple[str, ...] | None = None,
                share_lock: bool = True) -> GuardSpec:
    """`component`: the project component(s) a write needs on (D-37); 409 COMPONENT_OFF after
    the 404 and 403 checks. Ignored on read guards. `share_lock=False` only for a write whose service takes the
    project row FOR UPDATE first (wave 1g code lists), so it never upgrades a share lock."""
    def dep(project_id: int, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db)) -> access.EffectiveAccess:
        return access.require_project(db, user, project_id, min_level, component, share_lock)
    return GuardSpec(Guard.PROJECT_CTX, dep, min_level, component=component)


def program_ctx(min_level: str) -> GuardSpec:
    def dep(program_id: int, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db)) -> access.EffectiveAccess:
        return access.require_program(db, user, program_id, min_level)
    return GuardSpec(Guard.PROGRAM_CTX, dep, min_level)


def program_object_guard(model: type, min_level: str, id_param: str = "id") -> GuardSpec:
    if not hasattr(model, "owning_program_id"):
        raise RouteDefinitionError(f"{model.__name__} has no owning_program_id()")

    def dep(request: Request, user: AppUser = Depends(current_user), db: Session = Depends(get_db)):
        raw = request.path_params.get(id_param)
        obj = db.get(model, int(raw)) if raw and str(raw).isdigit() and len(str(raw)) <= 18 else None
        if obj is None:
            raise HTTPException(404, access.NOT_FOUND)
        access.require_program(db, user, obj.owning_program_id(), min_level)
        return obj
    return GuardSpec(Guard.PROGRAM_CTX, dep, min_level, model)


def object_guard(model: type, min_level: str, id_param: str = "id", component=None,
                 share_lock: bool = True) -> GuardSpec:
    if not hasattr(model, "owning_project_id"):
        raise RouteDefinitionError(f"{model.__name__} has no owning_project_id()")

    def dep(request: Request, user: AppUser = Depends(current_user),
            db: Session = Depends(get_db)):
        raw = request.path_params.get(id_param)
        obj = db.get(model, int(raw)) if raw and str(raw).isdigit() and len(str(raw)) <= 18 else None   # sara 8 L4: no bigint overflow
        if obj is None:
            raise HTTPException(404, access.NOT_FOUND)
        owner = obj.owning_project_id()
        if owner is None:
            if not user.is_platform_admin:
                raise HTTPException(404, access.NOT_FOUND)
        else:
            comp = component(obj) if callable(component) else component
            access.require_project(db, user, owner, min_level, comp, share_lock)
        return obj
    return GuardSpec(Guard.OBJECT_GUARD, dep, min_level, model, component=component)
