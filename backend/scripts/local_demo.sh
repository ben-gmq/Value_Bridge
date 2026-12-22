#!/usr/bin/env bash
# LOCAL DEMO ONLY, made-up data. Starts a self-contained test environment (G3.5 part c): its own PostgreSQL cluster
# (local socket, no network port), the API and the web server. Ctrl+C stops all three. The first run installs the
# packages and builds the demo database; later runs reuse it, so what was typed in is kept.
#   ./backend/scripts/local_demo.sh            then open http://localhost:5181
# Data, settings and the sign-in file live in ~/.vb-demo (VB_DEMO_HOME), outside the repo; it reads no .env file's
# database and touches no other cluster. To start afresh: stop it, move that folder away, run it again.
set -euo pipefail
BACKEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND="$(cd "$BACKEND/../frontend" && pwd)"
HOME_DIR="${VB_DEMO_HOME:-$HOME/.vb-demo}"
API_PORT="${VB_API_PORT:-8111}"
WEB_PORT="${VB_WEB_PORT:-5181}"
DB=vb_s1_demo_db
INSTANCE=local-demo
LOGIN="$HOME_DIR/login.txt"
SOCK="$HOME_DIR/run"
PY="$BACKEND/venv/bin/python"

say() { echo "[demo] $*"; }
die() { echo "[demo] $*" >&2; exit 1; }
port_busy() { (exec 3<>"/dev/tcp/localhost/$1") 2>/dev/null; }

PG_BIN="${VB_PG_BIN:-$(find /usr/lib/postgresql -mindepth 2 -maxdepth 2 -name bin 2>/dev/null | sort -V | tail -1)}"
[[ -x "$PG_BIN/pg_ctl" ]] || die "PostgreSQL is not installed (looked in /usr/lib/postgresql)."
for port in "$API_PORT" "$WEB_PORT"; do
  if port_busy "$port"; then die "Port $port is in use: this environment may already be running in another window."; fi
done

umask 077
mkdir -p "$SOCK"
if [[ -d "$HOME_DIR/pgdata" && ! -f "$HOME_DIR/ready" ]]; then
  die "The first setup did not finish. Move $HOME_DIR away and run this again."
fi

[[ -x "$PY" ]] || { say "Installing the Python packages (first run)…"; python3 -m venv "$BACKEND/venv"; }
"$PY" -c 'import fastapi, psycopg' 2>/dev/null || "$PY" -m pip install -q -r "$BACKEND/requirements.txt"
[[ -d "$FRONTEND/node_modules" ]] || { say "Installing the web packages (first run)…"; (cd "$FRONTEND" && npm ci --no-fund); }

if [[ ! -d "$HOME_DIR/pgdata" ]]; then
  say "Creating the demo database cluster…"
  # Trust is safe here: the only way in is a socket inside a folder only this OS account can open.
  "$PG_BIN/initdb" -D "$HOME_DIR/pgdata" -U demo_admin --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
fi

pids=()
cleanup() {
  trap - EXIT INT TERM
  say "Stopping…"
  if ((${#pids[@]})); then kill "${pids[@]}" 2>/dev/null || true; wait "${pids[@]}" 2>/dev/null || true; fi
  "$PG_BIN/pg_ctl" -D "$HOME_DIR/pgdata" -m fast -w stop >/dev/null 2>&1 || true
  say "Stopped. The data is kept in $HOME_DIR."
}
trap cleanup EXIT
trap 'exit 0' INT TERM
"$PG_BIN/pg_ctl" -D "$HOME_DIR/pgdata" status >/dev/null 2>&1 \
  || "$PG_BIN/pg_ctl" -D "$HOME_DIR/pgdata" -l "$HOME_DIR/pg.log" -w \
       -o "-c listen_addresses= -c unix_socket_directories='$SOCK'" start >/dev/null

url() { echo "postgresql+psycopg://$1@/$DB?host=$SOCK"; }
as_owner() { (cd "$BACKEND" && MIGRATION_DATABASE_URL="$(url vb_owner)" "$@"); }
if [[ ! -f "$HOME_DIR/app.env" ]]; then
  secret() { "$PY" -c 'import secrets; print(secrets.token_urlsafe(48))'; }
  printf '%s\n' "JWT_SECRET_KEY=$(secret)" "ROW_TOKEN_KEY=$(secret)" > "$HOME_DIR/app.env"
fi
set -a
# shellcheck disable=SC1091
. "$HOME_DIR/app.env"
DATABASE_URL="$(url vb_app)"
FRONTEND_URL="http://localhost:$WEB_PORT"
ALLOWED_EMAIL_DOMAINS=example.test
ALLOW_FIRST_RUN_SETUP=false
VB_INSTANCE_ID=$INSTANCE
VB_ARCHIVE_DIR="$HOME_DIR/archive/files"
VB_ARCHIVE_KEY_DIR="$HOME_DIR/archive/keys"
set +a
unset VB_INSTALLATION_KIND MIGRATION_DATABASE_URL TEST_MIGRATION_DATABASE_URL VB_ALEMBIC_URL

if [[ ! -f "$HOME_DIR/ready" ]]; then
  say "Building the demo data (first run)…"
  sql() { "$PG_BIN/psql" -X -q -v ON_ERROR_STOP=1 -h "$SOCK" -U demo_admin -d "$1" -c "$2"; }
  sql postgres "CREATE ROLE vb_owner LOGIN"
  sql postgres "CREATE ROLE vb_app LOGIN"
  sql postgres "CREATE DATABASE $DB OWNER vb_owner"
  sql "$DB" "REVOKE ALL ON DATABASE $DB FROM PUBLIC"
  sql "$DB" "GRANT CONNECT ON DATABASE $DB TO vb_app"
  sql "$DB" "ALTER SCHEMA public OWNER TO vb_owner"
  as_owner "$BACKEND/venv/bin/alembic" upgrade head
  as_owner "$PY" -m scripts.stamp_instance "$INSTANCE" --operator "local demo"
  as_owner "$PY" -m seeds.seed_code_master
  as_owner "$PY" -m seeds.seed_project_templates
  VB_ALLOW_DEMO_SEED=1 as_owner "$PY" -m seeds.seed_demo --domain example.test --secrets-out "$LOGIN"
  as_owner "$PY" -m scripts.apply_launch_scope --actor-email uat.admin@example.test --operator "local demo"
  touch "$HOME_DIR/ready"
else
  as_owner "$BACKEND/venv/bin/alembic" upgrade head      # picks up a newer version of the app
fi

(cd "$BACKEND" && exec ./venv/bin/uvicorn main:app --port "$API_PORT" --no-access-log) & pids+=($!)
(cd "$FRONTEND" && VB_API_PORT=$API_PORT VB_WEB_PORT=$WEB_PORT exec ./node_modules/.bin/vite) & pids+=($!)
for _ in $(seq 60); do
  if port_busy "$API_PORT" && port_busy "$WEB_PORT"; then up=1; break; fi
  for p in "${pids[@]}"; do kill -0 "$p" 2>/dev/null || die "A server did not start; see the messages above."; done
  sleep 0.5
done
[[ -n "${up:-}" ]] || die "The servers did not answer within 30 seconds; see the messages above."
say "Ready: open http://localhost:$WEB_PORT   (sign-in details: $LOGIN)"
say "Keep this window open. Ctrl+C stops everything."
wait -n "${pids[@]}" || true
die "One of the servers stopped; see the messages above."
