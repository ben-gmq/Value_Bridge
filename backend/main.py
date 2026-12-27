import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import get_settings
from database import SessionLocal
from routers import (admin, auth, baselines, benefits, bulk, change_requests, code_lists, control, decisions, issues,
                     phasing, process_flow, projects, purge, reports, risks, scope)
from routers.guards import GuardedRouter
from services import errors, instance, login_guard, restore_guard
from services.body_limit import BodyLimitMiddleware

logging.basicConfig(level=logging.INFO)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app):
    with SessionLocal() as db:
        login_guard.check_startup(db)
        instance.check_startup(db, settings.vb_instance_id, settings.vb_installation_kind)
        restore_guard.check_startup(db, settings)
    yield


_docs = settings.enable_api_docs
app = FastAPI(title="Value Bridge API", version="0.1.0", lifespan=lifespan,
              docs_url="/docs" if _docs else None, redoc_url=None,
              openapi_url="/openapi.json" if _docs else None)
# Added first, so CORS wraps it: a 413 still carries the CORS headers the browser needs.
app.add_middleware(BodyLimitMiddleware, default_cap=settings.max_body_bytes)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_url], allow_credentials=False,
                   allow_methods=["*"], allow_headers=["Authorization", "Content-Type", "X-VB-File-Name"],
                   expose_headers=["X-VB-Error", "Content-Disposition"])
errors.install(app)

api = GuardedRouter(prefix="/api/v1")
api.include_router(admin.router)
api.include_router(projects.router)
api.include_router(code_lists.router)
api.include_router(scope.router)
api.include_router(issues.router)
api.include_router(risks.router)
api.include_router(benefits.router)
api.include_router(decisions.router)
api.include_router(change_requests.router)
api.include_router(phasing.router)
api.include_router(process_flow.router)
api.include_router(bulk.router)
api.include_router(baselines.router)
api.include_router(purge.router)
api.include_router(reports.router)
api.include_router(control.router)

app.include_router(auth.router)
app.include_router(api)
