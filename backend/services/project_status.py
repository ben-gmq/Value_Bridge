from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import AppUser, CodeMaster, Project, ProjectMember, UserAccessGrant
from services import access, audit
from services.baseline import local_today
from services.code_master import resolve, validate_required_code
from services.lifecycle import lock, soft_delete

CATEGORY = "PROJECT_STATUS"


def _fresh(project: Project, row_version: int) -> None:
    if project.row_version != row_version:
        raise HTTPException(409, "Updated by another user. Please refresh.")


def _live(db: Session, project: Project) -> None:
    """sara MEDIUM-1, LOW-2: a retired project takes no status change (reopening it would stop its clock for good, and
    it would never come due); and the row is locked, then re-checked for an open removal request (Q-73), so a request
    opened while this runs cannot slip past the guard's earlier check."""
    lock(db, project)
    if not project.is_active:
        raise HTTPException(409, "The project is retired")
    access.require_not_pending(db, project.project_id)


def _move(project: Project, new: CodeMaster) -> None:
    if new.behaviour_code == "CLOSED" and project.status_behaviour != "CLOSED":
        project.closed_on = local_today()
    elif new.behaviour_code != "CLOSED":
        project.closed_on = None
    project.status_code_id, project.status_behaviour = new.code_id, new.behaviour_code


def _event(db: Session, kind: str, actor: AppUser, project: Project, before: CodeMaster | None,
           after: CodeMaster | None, **more) -> None:
    audit.record(db, kind, actor_id=actor.app_user_id, project_id=project.project_id, target_table="project",
                 target_id=project.project_id,
                 detail={"from": before.code if before else None, "to": after.code if after else None,
                         "closed_on": project.closed_on.isoformat() if project.closed_on else None, **more})


def _current(db: Session, project: Project) -> CodeMaster:
    return db.get(CodeMaster, project.status_code_id)


def set_status(db: Session, actor: AppUser, project: Project, code: str | None, row_version: int) -> Project:
    _live(db, project)
    new = validate_required_code(db, None, CATEGORY, code, "status_code")
    if project.status_behaviour == "CLOSED" and new.behaviour_code != "CLOSED":
        raise HTTPException(403, "Reopening a closed project is for a platform admin: it stops the archive clock")
    _fresh(project, row_version)
    if new.code_id == project.status_code_id:
        raise HTTPException(409, f"The project is already {new.label}")
    before = _current(db, project)
    _move(project, new)
    project.updated_by = actor.app_user_id
    _event(db, "PROJECT_STATUS_CHANGED", actor, project, before, new)
    db.commit()
    return project


def reopen(db: Session, actor: AppUser, project: Project, code: str | None, row_version: int) -> Project:
    _live(db, project)
    _fresh(project, row_version)
    new = validate_required_code(db, None, CATEGORY, code, "status_code")
    if project.status_behaviour != "CLOSED":
        raise HTTPException(409, "The project is not closed")
    if new.behaviour_code == "CLOSED":
        raise HTTPException(422, "Reopen to an open status")
    before = _current(db, project)
    closed_on = project.closed_on
    _move(project, new)
    project.updated_by = actor.app_user_id
    _event(db, "PROJECT_REOPENED", actor, project, before, new, was_closed_on=closed_on.isoformat())
    db.commit()
    return project


def retire(db: Session, actor: AppUser, project: Project, confirm_text: str | None, row_version: int) -> Project:
    _live(db, project)
    _fresh(project, row_version)
    if (confirm_text or "").strip() != project.project_code:
        raise HTTPException(422, f"Type the project code to confirm: {project.project_code}")
    holders = db.scalars(select(AppUser.display_name).join(ProjectMember, ProjectMember.app_user_id == AppUser.app_user_id)
                         .where(ProjectMember.project_id == project.project_id, ProjectMember.is_active)
                         .order_by(AppUser.display_name)).all()
    grants = db.scalar(select(func.count()).select_from(UserAccessGrant).where(
        UserAccessGrant.project_id == project.project_id, UserAccessGrant.is_active))
    if holders or grants:
        who = ", ".join(holders) + (f" and {grants} legacy access grant(s)" if grants else "")
        raise HTTPException(409, f"Remove the project's members first ({who}): a retired project keeps none")
    before = _current(db, project)
    after = before
    if project.status_behaviour != "CLOSED":
        closed = [c for c in resolve(db, None, CATEGORY) if c.behaviour_code == "CLOSED"]
        if not closed:
            raise HTTPException(409, "No live closed project status exists, so the project cannot be retired")
        after = closed[0]
        _move(project, after)
    soft_delete(project, actor.app_user_id)
    project.updated_by = actor.app_user_id
    _event(db, "PROJECT_RETIRED", actor, project, before, after)
    db.commit()
    return project
