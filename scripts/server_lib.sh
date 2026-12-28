# Shared by first_install.sh and server_update.sh; runs on the server, as root. Never `set -x` in any of them.
#
# /opt/vb/releases/<commit>/   one folder per version: backend (with its own Python packages) and web, owned by root
# /opt/vb/current              points at the version that runs
# /opt/vb/shared/              .env (web server's account) and .env.owner (operator's account)
# /var/lib/vb/archive|keys     baseline files and their keys, shared by the two accounts
# /var/backups/vb/             database backups taken before an update, operator only; in nightly/ the nightly ones
STAGE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/opt/vb
SHARED=$APP/shared
CONF=/etc/vb/deploy.conf
ARCHIVE_DIR=/var/lib/vb/archive
KEY_DIR=/var/lib/vb/keys
BACKUP_DIR=/var/backups/vb
WEB_USER=vbweb
OPS_USER=vbops
GROUP=vb
SERVICE=vb-api
JOBS=(vb-backup-db vb-purge-imports vb-write-archives vb-weekly-check)
KEEP=5                              # backups, and versions, kept on the server

BOLD=$'\033[1m'; RED=$'\033[31m'; YEL=$'\033[33m'; GRN=$'\033[32m'; OFF=$'\033[0m'
STEP=start
step() { STEP="$1"; printf '\n%s▸ %s%s\n' "$BOLD" "$1" "$OFF"; }
info() { printf '  %s\n' "$*"; }
ok()   { printf '  %s✓ %s%s\n' "$GRN" "$*" "$OFF"; }
warn() { printf '  %s! %s%s\n' "$YEL" "$*" "$OFF"; }
die()  { printf '\n%sSTOPPED: %s%s\n' "$RED" "$1" "$OFF"; [[ $# -lt 2 ]] || printf '  → %s\n' "$2"; exit 1; }

confirm() {                         # confirm <question> <word to type>; in capitals or not
  local answer=""
  printf '%s%s%s ' "$BOLD" "$1" "$OFF"
  read -r answer || true
  [[ "${answer^^}" == "${2^^}" ]]
}

load_conf() {
  [[ $EUID -eq 0 ]] || die "This runs as root." "Start it from Ben's computer with scripts/deploy.sh."
  [[ -f "$1" ]] || die "$1 does not exist." "Has first_install.sh been run?"
  # shellcheck disable=SC1090
  . "$1"
  local v
  for v in VB_WEB_NAME VB_HTTPS_PORT VB_TLS_CERT VB_TLS_KEY VB_API_PORT VB_DB_HOST VB_DB_PORT VB_DB_NAME \
           VB_INSTANCE_ID VB_EMAIL_DOMAINS VB_ADMIN_EMAIL VB_ADMIN_NAME VB_OPERATOR VB_PYTHON; do
    [[ -n "${!v:-}" ]] || die "$v is empty." "Fill it in scripts/deploy.env on Ben's computer."
  done
  # These land in service and web server files: plain names only.
  [[ "$VB_WEB_NAME" =~ ^[a-z0-9.-]+$ ]] || die "VB_WEB_NAME is not a web name: $VB_WEB_NAME"
  [[ "$VB_HTTPS_PORT$VB_API_PORT$VB_DB_PORT" =~ ^[0-9]+$ ]] || die "A port is not a number."
  [[ "$VB_ADMIN_EMAIL" =~ ^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$ ]] || die "VB_ADMIN_EMAIL is not an address."
  [[ "$VB_OPERATOR" != *[\"\\%\$]* && "$VB_TLS_CERT$VB_TLS_KEY" =~ ^[A-Za-z0-9/._-]+$ ]] \
    || die "VB_OPERATOR or a certificate path holds a character that is not allowed."
  SITE="https://$VB_WEB_NAME"; [[ "$VB_HTTPS_PORT" == 443 ]] || SITE+=":$VB_HTTPS_PORT"
}

lock() { exec 9>/run/lock/vb-deploy.lock; flock -n 9 || die "Another install or update is running."; }

read_release() {                    # the version waiting in the holding folder
  RELEASE="$(head -1 "$STAGE/RELEASE" 2>/dev/null || true)"
  [[ "$RELEASE" =~ ^[0-9a-f]{40}$ ]] || die "The holding folder names no version." "Run scripts/deploy.sh again."
  [[ -f "$STAGE/backend/main.py" && -d "$STAGE/backend/alembic/versions" && -f "$STAGE/web/index.html" ]] \
    || die "The holding folder is not complete." "Nothing was changed. Run scripts/deploy.sh again."
  NEW=$APP/releases/$RELEASE
}

# The two accounts. Operator jobs see only the PATH and their own home, never root's environment.
as_ops() { runuser -u "$OPS_USER" -- env -i PATH="$PATH" HOME=/ LANG=C.UTF-8 TERM="${TERM:-dumb}" "$@"; }
in_new() { (cd "$NEW/backend" && as_ops "$@"); }
db()     { local job="$1"; shift; as_ops "$PY_DB/backend/venv/bin/python" -I "$PY_DB/scripts/server_db.py" "$job" "$@"; }

prepare_release() {                 # code, packages and screens, next to the running version; touches nothing live
  step "Prepare version ${RELEASE:0:7}"
  if [[ -f "$NEW/.complete" ]]; then ok "already on the server"; return; fi
  rm -rf -- "${NEW:?}"
  install -d -m 755 "$APP" "$APP/releases" "$NEW" "$NEW/scripts"
  cp -r "$STAGE/backend" "$STAGE/web" "$STAGE/deploy" "$NEW/"
  cp "$STAGE"/scripts/server_db.py "$STAGE"/scripts/pending_migrations.py "$NEW/scripts/"
  rm -rf -- "$NEW/backend/tests" "$NEW/backend/venv" "$NEW/backend/.env" "$NEW/backend/.env.owner"
  "$VB_PYTHON" -m venv "$NEW/backend/venv"
  "$NEW/backend/venv/bin/python" -m pip install -q --disable-pip-version-check -r "$NEW/backend/requirements.txt" \
    || die "The Python packages could not be installed." "Nothing live was changed. Can the server reach pypi.org?"
  "$NEW/backend/venv/bin/python" -m compileall -q "$NEW/backend" -x '/venv/' >/dev/null
  ln -s "$SHARED/.env" "$NEW/backend/.env"
  ln -s "$SHARED/.env.owner" "$NEW/backend/.env.owner"
  chown -R root:root "$NEW"
  chmod -R u=rwX,go=rX "$NEW"
  if command -v restorecon >/dev/null; then restorecon -R "$NEW"; fi
  touch "$NEW/.complete"
  ok "ready"
}

switch_to() { ln -sfn "$1" "$APP/current.new"; mv -T "$APP/current.new" "$APP/current"; }

run_seeds() {                       # safe to run again; $1 = the admin, once there is one
  in_new ./venv/bin/python -m seeds.seed_code_master || return 1
  in_new ./venv/bin/python -m seeds.seed_project_templates || return 1
  in_new ./venv/bin/python -m seeds.seed_control_rules ${1:+--actor-email "$1"} || return 1
}

api_answers() {                     # a page that asks the database, needs no sign-in
  local i
  for i in $(seq 30); do
    [[ "$(curl -fsS --max-time 5 "http://127.0.0.1:$VB_API_PORT/auth/setup" 2>/dev/null)" \
         != *'"setup_required":false'* ]] || return 0
    systemctl is-active -q "$SERVICE" || return 1
    sleep 1
  done
  return 1
}

show_api_log() { journalctl -u "$SERVICE" -n 15 --no-pager -o cat 2>/dev/null | sed 's/^/      /' || true; }

screens_served() {
  local want
  want="$(grep -o 'index-[A-Za-z0-9_-]*\.js' "$APP/current/web/index.html" | head -1)"
  [[ -n "$want" && "$(curl -kfsS --max-time 10 --resolve "$VB_WEB_NAME:$VB_HTTPS_PORT:127.0.0.1" \
    "https://$VB_WEB_NAME:$VB_HTTPS_PORT/" 2>/dev/null)" == *"$want"* ]]
}

timers() { systemctl "$@" "${JOBS[@]/%/.timer}"; }

record() { printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "${RELEASE:-?}" "$VB_OPERATOR" >> "$APP/deploy.log"; }
