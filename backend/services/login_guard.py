import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.orm import Session

import owner_config
from config import Settings
from models import VbInstance


class OwnerLoginReachable(RuntimeError):
    pass


OWNER_KEYS = (owner_config.KEY, f"TEST_{owner_config.KEY}", "VB_ALEMBIC_URL")

HAS_OWNER_RIGHTS = text("SELECT pg_has_role(session_user, relowner, 'MEMBER') FROM pg_class "
                        "WHERE oid = 'public.vb_instance'::regclass")


def check_startup(db: Session, environ: Mapping[str, str] | None = None, env_file: str | Path | None = None,
                  owner_file: Path | None = None) -> None:
    environ = os.environ if environ is None else environ
    env_file = env_file or Settings.model_config["env_file"]
    owner_file = owner_file or owner_config.OWNER_FILE
    held = next((k for k in OWNER_KEYS if environ.get(k)), None)
    if held:
        raise OwnerLoginReachable(f"{held} is in the web server's environment: remove it. Only migrations "
                                  "and the operator's jobs hold the owner login")
    values = dotenv_values(env_file)
    held = next((k for k in OWNER_KEYS[:2] if values.get(k)), None)
    if held:
        raise OwnerLoginReachable(f"{held} is in the web server's .env: run python -m scripts.split_env, "
                                  "which moves it to .env.owner")
    if db.scalar(HAS_OWNER_RIGHTS):
        raise OwnerLoginReachable("DATABASE_URL signs in with the database owner's rights: the web server must use the "
                                  "limited login (vb_app)")
    kind = db.scalar(text(f"SELECT installation_kind FROM {VbInstance.__tablename__}"))
    if kind == "SHARED" and os.access(owner_file, os.R_OK):
        raise OwnerLoginReachable("The web server can read .env.owner on a shared installation: keep the owner login "
                                  "where only the operator's own account can read it")
