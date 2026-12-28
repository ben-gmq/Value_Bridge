#!/usr/bin/env bash
# Made-up data only. Turns the demo environment of this computer (backend/scripts/local_demo.sh) into one file for a NEW
# server's empty database, before its first install: docs/DEPLOY.md §2, "Starting with the demo data". Sends nothing.
#   ./backend/scripts/demo_for_server.sh       writes ~/vb-demo.tgz
# It works on a copy; the demo environment itself is only read. In the copy: the present version, the server's own identity,
# the first admin of scripts/deploy.env (who types the password here), and every demo account switched off.
set -euo pipefail
umask 077
BACKEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEMO="${VB_DEMO_HOME:-$HOME/.vb-demo}"
OUT="${VB_DEMO_FILE:-$HOME/vb-demo.tgz}"
SETTINGS="${VB_DEPLOY_ENV:-$BACKEND/../scripts/deploy.env}"
DB=vb_s1_demo_db
PY="$BACKEND/venv/bin/python"
PG_BIN="${VB_PG_BIN:-$(find /usr/lib/postgresql -mindepth 2 -maxdepth 2 -name bin 2>/dev/null | sort -V | tail -1)}"

die() { echo "STOPPED: $*" >&2; exit 1; }
[[ -f "$DEMO/ready" ]] || die "There is no finished demo environment in $DEMO."
[[ ! -e "$DEMO/pgdata/postmaster.pid" ]] || die "The demo is running. Stop it first (Ctrl+C in its window)."
[[ -x "$PY" ]] || die "Start the demo once with backend/scripts/local_demo.sh: it installs the packages."
[[ ! -e "$OUT" ]] || die "$OUT exists already. Move it away first."
[[ -f "$SETTINGS" ]] || die "$SETTINGS does not exist (docs/DEPLOY.md §2)."
# shellcheck disable=SC1090
. "$SETTINGS"
for v in VB_DB_HOST VB_DB_PORT VB_DB_NAME VB_INSTANCE_ID VB_EMAIL_DOMAINS VB_ADMIN_EMAIL VB_ADMIN_NAME VB_OPERATOR; do
  [[ -n "${!v:-}" ]] || die "$v is empty in $SETTINGS."
done
[[ "$VB_INSTANCE_ID" == *demo* ]] || die "Set VB_INSTANCE_ID=ftc-demo-1 in $SETTINGS (docs/DEPLOY.md §2)."

WORK="$(mktemp -d "$HOME/.vb-demo-copy.XXXXXX")"
finished() {
  "$PG_BIN/pg_ctl" -D "$WORK/pgdata" -m fast -w stop > /dev/null 2>&1 || true
  rm -rf -- "$WORK"
}
trap finished EXIT
cp -a "$DEMO/pgdata" "$WORK/pgdata"
mkdir "$WORK/run"
"$PG_BIN/pg_ctl" -D "$WORK/pgdata" -l "$WORK/pg.log" -w \
  -o "-c listen_addresses= -c unix_socket_directories='$WORK/run'" start > /dev/null || die "The copy did not start."
sql() { "$PG_BIN/psql" -X -P pager=off -v ON_ERROR_STOP=1 -h "$WORK/run" -U demo_admin -d "$DB" "$@"; }

echo "What the file will hold:"
sql -c "SELECT c.client_name AS client, p.project_code AS project, p.project_name AS name, p.created_at::date AS made
        FROM project p JOIN client c USING (client_id) ORDER BY p.project_id" -c "SELECT client_name AS every_client FROM client"
read -r -p "Is every one of these made up, with no real client's data in it? Type yes to continue: " answer || true
[[ "$answer" == yes ]] || die "No file was made."

set -a
MIGRATION_DATABASE_URL="postgresql+psycopg://vb_owner@/$DB?host=$WORK/run"
DATABASE_URL="postgresql+psycopg://vb_app@/$DB?host=$WORK/run"
ALLOWED_EMAIL_DOMAINS="$VB_EMAIL_DOMAINS"; FRONTEND_URL=http://localhost; ALLOW_FIRST_RUN_SETUP=false
JWT_SECRET_KEY="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')"
ROW_TOKEN_KEY="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')"
set +a
unset VB_INSTALLATION_KIND VB_ALEMBIC_URL
cd "$BACKEND"
"$BACKEND/venv/bin/alembic" upgrade head
echo "Type the password $VB_ADMIN_EMAIL will sign in with on the server, twice."
"$PY" -m seeds.create_admin --email "$VB_ADMIN_EMAIL" --name "$VB_ADMIN_NAME" --operator "$VB_OPERATOR" \
  --actor-email uat.admin@example.test
"$PY" - "$VB_ADMIN_EMAIL" <<'PYTHON'
import sys

from sqlalchemy import func, select

from database import SessionLocal
from models import AppUser
from services.user_admin import deactivate_user

with SessionLocal() as db:
    admin = db.scalars(select(AppUser).where(func.lower(AppUser.email) == sys.argv[1].lower())).one()
    for user_id in db.scalars(select(AppUser.app_user_id).where(AppUser.is_active,
                                                                AppUser.app_user_id != admin.app_user_id)).all():
        print(f"switched off: {deactivate_user(db, admin, user_id).email}")
PYTHON
"$PY" -m scripts.stamp_instance "$VB_INSTANCE_ID" --operator "$VB_OPERATOR" --restamp

# Text, not pg_dump's own format: this computer's PostgreSQL may be newer than the server's, whose pg_restore then
# cannot read it. transaction_timeout is the one setting that version 16 does not know.
"$PG_BIN/pg_dump" -h "$WORK/run" -U demo_admin "$DB" | sed '/^SET transaction_timeout = 0;$/d' | gzip > "$WORK/data.sql.gz"
[[ "$(gzip -cd "$WORK/data.sql.gz" | grep -c '^-- PostgreSQL database dump complete')" == 1 ]] || die "The file is not complete."
# The demo's baseline files and their keys go along: the server refuses to start when a written file's folder is missing.
# Keys may travel only because this is made-up data; a real installation's never do (docs/DEPLOY.md §5).
mkdir "$WORK/vb-demo"
mv "$WORK/data.sql.gz" "$WORK/vb-demo/"
cp -r "$DEMO/archive/files" "$WORK/vb-demo/archive"
cp -r "$DEMO/archive/keys" "$WORK/vb-demo/keys"
cp "$BACKEND/../scripts/server_load_demo.sh" "$WORK/vb-demo/load.sh"
printf '%s=%q\n' VB_DB_HOST "$VB_DB_HOST" VB_DB_PORT "$VB_DB_PORT" VB_DB_NAME "$VB_DB_NAME" > "$WORK/vb-demo/database.conf"
tar -czf "$WORK/file" -C "$WORK" vb-demo
mv "$WORK/file" "$OUT"
echo "Made: $OUT ($(du -h "$OUT" | cut -f1)). Nothing was sent."
