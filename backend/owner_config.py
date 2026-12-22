"""The owner database login (vb_owner), for migrations and the operator's jobs only (VB-011; design §6.6, §15.2).

The web server never loads this module: its settings (config.Settings) know only `DATABASE_URL`, the limited vb_app
login, and it refuses to start when the owner login is within its reach (services/login_guard). The owner jobs read
`MIGRATION_DATABASE_URL` from their own environment, or on a development machine from backend/.env.owner."""
import os
from pathlib import Path

from dotenv import dotenv_values

KEY = "MIGRATION_DATABASE_URL"
OWNER_FILE = Path(__file__).resolve().parent / ".env.owner"


def owner_url() -> str:
    url = os.environ.get(KEY) or dotenv_values(OWNER_FILE).get(KEY)
    if not url:
        raise SystemExit(f"{KEY} is not set: this job runs as the database owner. Set it in the job's own environment, "
                         "or in backend/.env.owner on a development machine (an older .env that still holds it: "
                         "python -m scripts.split_env). Never put it in the web server's settings.")
    return url
