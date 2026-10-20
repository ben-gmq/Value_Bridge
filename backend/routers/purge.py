"""Slice 16 routes (slice16_spec §9): archive state, the due list, and the four-eyes requests to archive or delete a
project. Every request route is platform-admin only. There is no route that deletes: execution is the owner-run
`scripts/purge_project.py` (design §6.6)."""
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from models import AppUser, Baseline, BaselineArchive, ProjectPurge
from routers.guards import GuardedRouter, authenticated, object_guard, platform_admin, project_ctx
from schemas.purge import (ApproveIn, ArchiveAdminOut, BaselineArchiveOut, CancelIn, DeleteArchiveIn, PurgeOut,
                           PurgeRequestIn)
from services import archive, purge

router = GuardedRouter(tags=["purge"])
_admin = platform_admin()
_baseline = object_guard(Baseline, "VIEW")
_project_admin = project_ctx("PLATFORM")      # a {project_id} route; only platform admins hold PLATFORM
_auth = authenticated()                        # the acting user on the project-guarded route


def _get(db: Session, id: int) -> ProjectPurge:
    from fastapi import HTTPException
    pp = db.get(ProjectPurge, id)
    if pp is None:
        raise HTTPException(404, "Not found")
    return pp


@router.get("/purge-requests", response_model=list[PurgeOut], **_admin.route)
def list_requests(db: Session = Depends(get_db)):
    return purge.list_requests(db)


@router.post("/projects/{project_id}/purge-requests", response_model=PurgeOut, status_code=201, **_project_admin.route)
def request_purge(project_id: int, body: PurgeRequestIn, actor: AppUser = Depends(_auth.dep),
                  db: Session = Depends(get_db)):
    return purge.request(db, actor, project_id, body.purge_kind, body.reason, body.confirm_text)


@router.post("/purge-requests/{id}/delete-archive", response_model=PurgeOut, status_code=201, **_admin.route)
def request_delete_archive(id: int, body: DeleteArchiveIn, actor: AppUser = Depends(_admin.dep),
                           db: Session = Depends(get_db)):
    return purge.request_delete_archive(db, actor, _get(db, id), body.reason, body.confirm_text)


@router.post("/purge-requests/{id}/approve", response_model=PurgeOut, **_admin.route)
def approve(id: int, body: ApproveIn, actor: AppUser = Depends(_admin.dep), db: Session = Depends(get_db)):
    return purge.approve(db, actor, _get(db, id), body.row_version, body.confirm_text)


@router.post("/purge-requests/{id}/cancel", response_model=PurgeOut, **_admin.route)
def cancel(id: int, body: CancelIn, actor: AppUser = Depends(_admin.dep), db: Session = Depends(get_db)):
    return purge.cancel(db, actor, _get(db, id), body.row_version)


@router.get("/admin/archive", response_model=ArchiveAdminOut, **_admin.route)
def archive_admin(db: Session = Depends(get_db)):
    backlog = archive.backlog(db)
    return {"due": purge.due_projects(db), **purge.admin_status(db), "archive_owed": backlog["owed"],
            "archive_failing": backlog["failing"], "archive_oldest_owed": backlog["oldest"]}


@router.get("/baselines/{id}/archive", response_model=list[BaselineArchiveOut], **_baseline.route)
def baseline_archive(id: int, b: Baseline = Depends(_baseline.dep), db: Session = Depends(get_db)):
    out = []
    for r in db.scalars(select(BaselineArchive).where(BaselineArchive.baseline_id == b.baseline_id)
                        .order_by(BaselineArchive.archive_part, BaselineArchive.file_seq)):
        state = ("check failed" if r.check_failed_at else "written" if r.written_at else
                 "failing" if r.last_error else "owed")
        out.append({"archive_part": r.archive_part, "file_seq": r.file_seq, "state": state,
                    "object_name": r.object_name, "byte_size": r.byte_size, "written_at": r.written_at,
                    "attempt_count": r.attempt_count, "last_error": r.last_error})
    return out
