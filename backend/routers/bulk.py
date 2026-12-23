"""Slice 4a routes (§9 of docs/slice4a_spec.md): the one import pipeline — template, export,
validate, preview, commit. Every route declares one guard. A batch is addressed by its own id
under object_guard, so a batch in a project you cannot see is a 404.

The upload is the raw request body (application/vnd.openxmlformats-officedocument.spreadsheetml.sheet),
never multipart, so nothing is spooled to disk (A-4a-7); BodyLimitMiddleware has already capped
it at 10 MB before this module runs. The display name arrives percent-encoded in X-VB-File-Name
(4a-R8) and is never used as a path or a Content-Disposition."""
from contextlib import contextmanager

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from auth.dependencies import current_user
from database import get_db
from models import AppUser, ImportBatch
from routers.guards import GuardedRouter, object_guard, project_ctx
from services import audit, bulk, flow_import, xlsx

router = GuardedRouter(tags=["bulk"])
_read = project_ctx("VIEW")
_edit = project_ctx("EDIT")
_batch = object_guard(ImportBatch, "EDIT", id_param="batch_id")


class CommitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_version: int
    acknowledged_inserts: int | None = Field(default=None, ge=0)
    acknowledged_updates: int | None = Field(default=None, ge=0)          # a flow or function file's changes (FI-7)
    acknowledged_retires: int | None = Field(default=None, ge=0)          # a flow or function file's removals


def _xlsx(content: bytes, name: str) -> Response:
    return Response(content, media_type=xlsx.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def _upload(request: Request) -> bytes:
    """The raw .xlsx body, already size-capped at ingress."""
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != xlsx.XLSX_MEDIA_TYPE:
        raise HTTPException(415, "Send the .xlsx file itself as the request body.")
    return await request.body()


async def _json_upload(request: Request) -> bytes:
    """The raw .json body of a flow file, already size-capped at ingress (2 MB)."""
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != "application/json":
        raise HTTPException(415, "Send the .json file itself as the request body.")
    return await request.body()


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@contextmanager
def _recorded(db: Session, user: AppUser, project_id: int, target: str, request: Request):
    """B6 (SB-4): a hostile file is refused as before, and the attempt is kept — who, which import, why, from where."""
    try:
        yield
    except xlsx.HostileFile as e:
        db.rollback()
        audit.record(db, "IMPORT_VALIDATE_REFUSED", actor_id=user.app_user_id, project_id=project_id,
                     detail={"target": target, "reason": e.reason}, source_ip=_ip(request))
        db.commit()
        raise


@router.get("/projects/{project_id}/bulk/templates/{target}", **_edit.route)
def template(project_id: int, target: str, db: Session = Depends(get_db)):
    """`target` is a target's slug, or `data-model`: both sheets in one workbook (S4-12)."""
    books = bulk.book_for(target)
    return _xlsx(bulk.template_book(db, project_id, books), bulk.download_name(target, "template", project_id))


@router.get("/projects/{project_id}/bulk/{target}/export", **_read.route)
def export(project_id: int, target: str, db: Session = Depends(get_db)):
    books = bulk.book_for(target)
    return _xlsx(bulk.export_book(db, project_id, books), bulk.download_name(target, "export", project_id))


@router.post("/projects/{project_id}/bulk/{target}/check", **_edit.route)
def check(project_id: int, target: str, request: Request, body: bytes = Depends(_upload),
          user: AppUser = Depends(current_user), db: Session = Depends(get_db)):
    """The file-level checks alone; nothing is staged (the data-model wizard, before step 1 commits)."""
    t = bulk.target_for(target)
    with _recorded(db, user, project_id, t.slug, request):
        return bulk.check_file(db, project_id, t, body)


@router.post("/projects/{project_id}/bulk/process-flow/validate", status_code=201, **_edit.route)
def validate_flow(project_id: int, anchor_bfc_node_id: int, mode: str = "merge", body: bytes = Depends(_json_upload),
                  file_name: str | None = Header(default=None, alias="X-VB-File-Name"),
                  user: AppUser = Depends(current_user), db: Session = Depends(get_db)):
    """A vb-process-flow/2.0 file (slice 1e-b, design §7.2b), the raw JSON body (≤ 2 MB at ingress, §7.12a). The
    anchor and mode are chosen on screen (R2-P3); its DFD component is checked from the anchor (P3). Declared before
    the sheet route, so `process-flow` never reaches it."""
    batch = flow_import.validate(db, user.app_user_id, project_id, anchor_bfc_node_id, mode, body,
                                 bulk.clean_file_name(file_name))
    return bulk.preview(db, batch)


@router.post("/projects/{project_id}/bulk/{target}/validate", status_code=201, **_edit.route)
def validate(project_id: int, target: str, request: Request, body: bytes = Depends(_upload),
             file_name: str | None = Header(default=None, alias="X-VB-File-Name"),
             user: AppUser = Depends(current_user), db: Session = Depends(get_db)):
    t = bulk.target_for(target)
    with _recorded(db, user, project_id, t.slug, request):
        batch = bulk.validate(db, user.app_user_id, project_id, t, body, bulk.clean_file_name(file_name))
    return bulk.preview(db, batch)


@router.get("/bulk/batches/{batch_id}", **_batch.route)
def read_batch(batch_id: int, batch: ImportBatch = Depends(_batch.dep), db: Session = Depends(get_db)):
    return bulk.batch_out(db, batch)


@router.get("/bulk/batches/{batch_id}/preview", **_batch.route)
def preview(batch_id: int, batch: ImportBatch = Depends(_batch.dep), db: Session = Depends(get_db)):
    return bulk.preview(db, batch)


@router.post("/bulk/batches/{batch_id}/commit", **_batch.route)
def commit(batch_id: int, body: CommitIn, request: Request, user: AppUser = Depends(current_user),
           batch: ImportBatch = Depends(_batch.dep), db: Session = Depends(get_db)):
    done = bulk.commit(db, user.app_user_id, batch.import_batch_id, body.row_version,
                       body.acknowledged_inserts, _ip(request), body.acknowledged_updates,
                       body.acknowledged_retires)
    return bulk.batch_out(db, done)
