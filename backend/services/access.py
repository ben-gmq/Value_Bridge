from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import AppUser, Program, ProgramMember, Project, ProjectMember, ProjectPurge

LEVEL_RANK = {"VIEW": 1, "EDIT": 2, "ADMIN": 3, "PLATFORM": 4}
KIND_BASE = {"USER": "EDIT", "VIEWER": "VIEW"}
KIND_CAP = {"USER": "ADMIN", "VIEWER": "VIEW"}
NOT_FOUND = "Not found"


@dataclass(frozen=True)
class EffectiveAccess:
    level: str
    via: str
    member: ProjectMember | None


ADMIN_ACCESS = EffectiveAccess("PLATFORM", "PLATFORM_ADMIN", None)


def rank_ok(level: str, min_level: str) -> bool:
    return LEVEL_RANK[level] >= LEVEL_RANK[min_level]


def _lower(a: str, b: str) -> str:
    return a if LEVEL_RANK[a] <= LEVEL_RANK[b] else b


def level_for(user_kind: str, restricted: bool, member_level: str | None,
              program_level: str | None = None) -> tuple[str, str] | None:
    sources = []
    if member_level is not None:
        sources.append((member_level, "MEMBER"))
    if program_level is not None:
        sources.append((program_level, "PROGRAM"))
    if not restricted:
        sources.append((KIND_BASE[user_kind], "STAFF"))
    if not sources:
        return None
    level, via = max(sources, key=lambda s: LEVEL_RANK[s[0]])
    return _lower(KIND_CAP[user_kind], level), via


def live_member(db: Session, project_id: int, user_id: int) -> ProjectMember | None:
    return db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id,
                                                  ProjectMember.app_user_id == user_id,
                                                  ProjectMember.is_active)).one_or_none()


def live_program_member(db: Session, program_id: int | None, user_id: int) -> ProgramMember | None:
    if program_id is None:
        return None
    return db.scalars(select(ProgramMember).join(Program, Program.program_id == ProgramMember.program_id).where(
        ProgramMember.program_id == program_id, ProgramMember.app_user_id == user_id, ProgramMember.is_active,
        Program.is_active)).one_or_none()


def visible_project_ids(db: Session, user: AppUser) -> set[int] | None:
    if user.is_platform_admin:
        return None
    open_ = set(db.scalars(select(Project.project_id).where(Project.is_active, ~Project.is_restricted)))
    members = set(db.scalars(select(Project.project_id).join(
        ProjectMember, ProjectMember.project_id == Project.project_id).where(
        ProjectMember.app_user_id == user.app_user_id, ProjectMember.is_active,
        Project.is_active, Project.is_restricted)))
    via_program = set(db.scalars(select(Project.project_id).join(
        Program, Program.program_id == Project.program_id).join(
        ProgramMember, ProgramMember.program_id == Program.program_id).where(
        ProgramMember.app_user_id == user.app_user_id, ProgramMember.is_active, Program.is_active,
        Project.is_active, Project.is_restricted)))
    return open_ | members | via_program


def access_to(db: Session, user: AppUser, p: Project | None) -> EffectiveAccess | None:
    if user.is_platform_admin:
        return ADMIN_ACCESS if p is not None else None
    if p is None or not p.is_active:
        return None
    m = live_member(db, p.project_id, user.app_user_id)
    g = live_program_member(db, p.program_id, user.app_user_id)
    got = level_for(user.user_kind, p.is_restricted, m.access_level if m else None, g.access_level if g else None)
    if got is None:
        return None
    return EffectiveAccess(got[0], got[1], m if got[1] == "MEMBER" else None)


def who_can_open(db: Session, project: Project) -> dict:
    admins = list(db.scalars(select(AppUser).where(AppUser.is_platform_admin, AppUser.is_active)
                             .order_by(AppUser.display_name)))
    program = db.get(Program, project.program_id) if project.program_id else None
    via_program: dict[int, tuple[ProgramMember, AppUser]] = {}
    if program is not None and program.is_active:
        for g, u in db.execute(select(ProgramMember, AppUser).join(AppUser, AppUser.app_user_id == ProgramMember.app_user_id)
                               .where(ProgramMember.program_id == program.program_id, ProgramMember.is_active,
                                      AppUser.is_active).order_by(ProgramMember.program_member_id)).all():
            via_program[u.app_user_id] = (g, u)
    rows = db.execute(select(ProjectMember, AppUser).join(AppUser, AppUser.app_user_id == ProjectMember.app_user_id)
                      .where(ProjectMember.project_id == project.project_id, ProjectMember.is_active,
                             AppUser.is_active)
                      .order_by(ProjectMember.project_member_id)).all()

    def level(u: AppUser, m_level: str | None, g_level: str | None) -> tuple[str, str]:
        if u.is_platform_admin:
            return "PLATFORM", "PLATFORM_ADMIN"
        return level_for(u.user_kind, project.is_restricted, m_level, g_level)

    members = []
    for m, u in rows:
        g = via_program.get(u.app_user_id)
        lv, via = level(u, m.access_level, g[0].access_level if g else None)
        members.append({"member": m, "user": u, "level": lv, "via": via,
                        "also_via_program": program.program_code if g else None})
    direct = {u.app_user_id for _, u in rows}
    program_members = []
    for uid, (g, u) in via_program.items():
        if uid in direct:
            continue
        lv, via = level(u, None, g.access_level)
        program_members.append({"program_member": g, "user": u, "level": lv, "via": via,
                                "program_code": program.program_code})
    staff = None
    if not project.is_restricted:
        people = db.scalars(select(AppUser).where(AppUser.is_active, ~AppUser.is_platform_admin))
        staff = {k: 0 for k in KIND_BASE}
        for u in people:
            staff[u.user_kind] += 1
    return {"admins": admins, "members": members, "program_members": program_members, "staff": staff}


def switched_off_holders(db: Session, project: Project) -> dict:
    members = list(db.execute(select(ProjectMember, AppUser).join(
        AppUser, AppUser.app_user_id == ProjectMember.app_user_id).where(
        ProjectMember.project_id == project.project_id, ProjectMember.is_active, ~AppUser.is_active)
        .order_by(ProjectMember.project_member_id)).all())
    program_members = list(db.execute(select(ProgramMember, AppUser, Program.program_code).join(
        AppUser, AppUser.app_user_id == ProgramMember.app_user_id).join(
        Program, Program.program_id == ProgramMember.program_id).where(
        ProgramMember.program_id == project.program_id, ProgramMember.is_active, Program.is_active, ~AppUser.is_active)
        .order_by(ProgramMember.program_member_id)).all())
    return {"members": members, "program_members": program_members}


def require_project(db: Session, user: AppUser, project_id: int, min_level: str,
                    component: str | tuple[str, ...] | None = None, share_lock: bool = True) -> EffectiveAccess:
    eff = access_to(db, user, db.get(Project, project_id))
    if eff is None:
        raise HTTPException(404, NOT_FOUND)
    if not rank_ok(eff.level, min_level):
        raise HTTPException(403, "Your access to this project does not allow that")
    if share_lock and min_level in ("EDIT", "ADMIN"):
        # wave 1g N3: every project write holds the project row FOR KEY SHARE before any row lock or code lookup, so a
        # code-list re-point (FOR UPDATE, services/code_lists) never interleaves with a save that picked a code.
        # KEY SHARE, not SHARE: it still conflicts with the re-point, but not with a plain UPDATE of the project row, so
        # two PATCHes of one project meet at row_version (409), never in a deadlock (sara 1g M1). PLATFORM routes are
        # left out: some of them take the row FOR UPDATE themselves.
        db.execute(select(Project.project_id).where(Project.project_id == project_id)
                   .with_for_update(read=True, key_share=True))          # FOR KEY SHARE
    if min_level != "VIEW":
        require_not_pending(db, project_id)
    if component and rank_ok(min_level, "EDIT"):
        from services import components
        components.require_on(db, project_id, component)
    return eff


PENDING_HEADERS = {"X-VB-Error": "PURGE_PENDING"}


def pending_project_ids(db: Session) -> set[int]:
    return set(db.scalars(select(ProjectPurge.project_id).where(
        ProjectPurge.purge_kind.in_(("ARCHIVE", "DELETE")), ProjectPurge.executed_at.is_(None),
        ProjectPurge.cancelled_at.is_(None))))


def hold_for_script(db: Session, project_id: int) -> bool:
    """B12 (SB-4): for an operator script that writes to every project. True: the project may be written, and no removal
    request can open until this transaction ends (the request takes the project row FOR UPDATE). False: one is open —
    leave the project alone, so what is removed is what was approved."""
    db.execute(select(Project.project_id).where(Project.project_id == project_id)
               .with_for_update(read=True, key_share=True))
    return project_id not in pending_project_ids(db)


def require_not_pending(db: Session, project_id: int) -> None:
    if db.scalar(select(ProjectPurge.project_purge_id).where(
            ProjectPurge.project_id == project_id, ProjectPurge.purge_kind.in_(("ARCHIVE", "DELETE")),
            ProjectPurge.executed_at.is_(None), ProjectPurge.cancelled_at.is_(None)).limit(1)) is not None:
        raise HTTPException(409, "A request to remove this project is open: it cannot be changed until the request "
                                 "is cancelled", headers=PENDING_HEADERS)


def visible_program_ids(db: Session, user: AppUser) -> set[int] | None:
    if user.is_platform_admin:
        return None
    ids = visible_project_ids(db, user)
    via_projects = set(db.scalars(select(Project.program_id).where(Project.project_id.in_(ids or {-1}),
                                                                    Project.program_id.is_not(None))))
    mine = set(db.scalars(select(ProgramMember.program_id).where(ProgramMember.app_user_id == user.app_user_id,
                                                                 ProgramMember.is_active)))
    return via_projects | mine


def require_program(db: Session, user: AppUser, program_id: int, min_level: str) -> EffectiveAccess:
    g = db.get(Program, program_id)
    if user.is_platform_admin:
        if g is None:
            raise HTTPException(404, NOT_FOUND)
        return ADMIN_ACCESS
    if g is None or not g.is_active or program_id not in visible_program_ids(db, user):
        raise HTTPException(404, NOT_FOUND)
    pm = live_program_member(db, program_id, user.app_user_id)
    eff = (EffectiveAccess(_lower(KIND_CAP[user.user_kind], pm.access_level), "PROGRAM", None) if pm
           else EffectiveAccess("VIEW", "STAFF", None))
    if not rank_ok(eff.level, min_level):
        raise HTTPException(403, "Your access does not allow that")
    return eff
