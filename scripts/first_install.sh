#!/usr/bin/env bash
# Value Bridge — first install, once per server. Started by `scripts/deploy.sh --first-install`; steps: docs/DEPLOY.md §2.
# Safe to run again after a stop: what is already done is kept. Passwords are typed here, shown nowhere, and written only
# to this server's two settings files.
set -euo pipefail
# shellcheck source=server_lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/server_lib.sh"

finished() {
  local rc=$?
  [[ $rc -eq 0 ]] || printf '\n%sThe install is not finished.%s It stopped at: %s\n  Fix the cause above and run it again: what is done is kept.\n' \
    "$BOLD" "$OFF" "$STEP"
}
[[ ! -e $APP/DEPLOYED ]] || die "Value Bridge is already installed here." "For a new version: scripts/deploy.sh"
trap finished EXIT

ask_password() {                    # ask_password <login> → PASSWORD
  PASSWORD=""
  while [[ -z "$PASSWORD" ]]; do
    read -rs -p "  Password of the database login $1 (nothing appears as you type): " PASSWORD \
      || die "No password was typed."
    echo
  done
}

db_url() { printf '%s\n' "$1" "$PASSWORD" "$VB_DB_HOST" "$VB_DB_PORT" "$VB_DB_NAME" \
             | "$NEW/backend/venv/bin/python" -I "$NEW/scripts/server_db.py" write-env; }
secret() { "$VB_PYTHON" -c 'import secrets; print(secrets.token_urlsafe(48))'; }

put() {                             # put <file> <owner> <mode>: stdin becomes the file, never half-written or readable
  local tmp
  tmp="$(mktemp "$SHARED/.new.XXXXXX")"
  cat > "$tmp"
  chown "$2:$GROUP" "$tmp"; chmod "$3" "$tmp"; mv "$tmp" "$1"
}

fill() {                            # fill <template>: the server's facts into a template
  sed -e "s|@WEB_NAME@|$VB_WEB_NAME|g" -e "s|@HTTPS_PORT@|$VB_HTTPS_PORT|g" -e "s|@API_PORT@|$VB_API_PORT|g" \
      -e "s|@TLS_CERT@|$VB_TLS_CERT|g" -e "s|@TLS_KEY@|$VB_TLS_KEY|g" -e "s|@ADMIN_EMAIL@|$VB_ADMIN_EMAIL|g" \
      -e "s|@OPERATOR@|${VB_OPERATOR//&/\\&}|g" "$STAGE/deploy/$1"
}

# What a visitor without our web name gets on this port: another app on the server must not lose it to us.
other_site() { timeout 5 openssl s_client -connect "127.0.0.1:$VB_HTTPS_PORT" </dev/null 2>/dev/null \
                 | openssl x509 -noout -fingerprint 2>/dev/null || true; }
# The same certificate can serve both apps, so also: does that visitor now get our page?
ours_by_default() { local js; js="$(grep -o 'index-[A-Za-z0-9_-]*\.js' "$NEW/web/index.html" | head -1)"
  [[ "$(curl -ksS --max-time 5 "https://127.0.0.1:$VB_HTTPS_PORT/" 2>/dev/null)" == *"$js"* ]]; }

load_conf "$STAGE/deploy.conf"
lock
read_release

step "Check the server"
for tool in "$VB_PYTHON" nginx pg_dump pg_restore curl openssl runuser flock; do
  command -v "$tool" >/dev/null || die "$tool is not installed." "Ask IS (docs/DEPLOY.md §2)."
done
"$VB_PYTHON" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 11))' \
  || die "$VB_PYTHON is older than 3.11, or has no venv module."
[[ "$(pg_dump --version | grep -oE '[0-9]+' | head -1)" -ge 16 ]] || die "pg_dump must be version 16 or newer."
[[ -r "$VB_TLS_CERT" && -r "$VB_TLS_KEY" ]] || die "The certificate or its key is not at the path given." \
  "VB_TLS_CERT and VB_TLS_KEY in scripts/deploy.env."
[[ "$(openssl x509 -in "$VB_TLS_CERT" -noout -checkhost "$VB_WEB_NAME")" == *"does match"* ]] \
  || die "The certificate is not for $VB_WEB_NAME."
if ! systemctl is-active -q "$SERVICE" && (exec 3<>"/dev/tcp/127.0.0.1/$VB_API_PORT") 2>/dev/null; then
  die "Port $VB_API_PORT is used by another program." "Choose another VB_API_PORT."
fi
ok "tools, certificate and port"

step "Accounts and folders"
getent group "$GROUP" >/dev/null || groupadd --system "$GROUP"
for account in "$WEB_USER" "$OPS_USER"; do
  id "$account" >/dev/null 2>&1 \
    || useradd --system --no-create-home --home-dir / --shell /usr/sbin/nologin --gid "$GROUP" "$account"
done
install -d -m 755 "$APP" /etc/vb /var/lib/vb
install -d -m 750 -g "$GROUP" "$SHARED"
install -d -m 2770 -g "$GROUP" "$ARCHIVE_DIR" "$KEY_DIR"
install -d -m 700 -o "$OPS_USER" -g "$GROUP" "$BACKUP_DIR" "$BACKUP_DIR/nightly"
install -m 644 "$STAGE/deploy.conf" "$CONF"
ok "$WEB_USER (web server) and $OPS_USER (operator), group $GROUP"

prepare_release
PY_DB=$NEW

step "Database logins"
if [[ ! -f $SHARED/.env.owner ]]; then
  ask_password vb_owner
  db_url vb_owner | sed "s/.*/MIGRATION_DATABASE_URL='&'/" | put "$SHARED/.env.owner" "$OPS_USER" 600
fi
db check "$SHARED/.env.owner" MIGRATION_DATABASE_URL vb_owner \
  || { rm -f "$SHARED/.env.owner"; die "The login vb_owner was not accepted." "Run the install again and type it again."; }
[[ -f $SHARED/.env ]] || ask_password vb_app
{ if [[ -f $SHARED/.env ]]; then      # a second run: the login and keys stay, a corrected setting is taken over
    grep -E '^(DATABASE_URL|JWT_SECRET_KEY|ROW_TOKEN_KEY)=' "$SHARED/.env"
  else
    db_url vb_app | sed "s/.*/DATABASE_URL='&'/"
    printf '%s\n' "JWT_SECRET_KEY=$(secret)" "ROW_TOKEN_KEY=$(secret)"
  fi
  printf '%s\n' "FRONTEND_URL=$SITE" "ALLOWED_EMAIL_DOMAINS=$VB_EMAIL_DOMAINS" "ALLOW_FIRST_RUN_SETUP=false" \
    "ENABLE_API_DOCS=false" "VB_INSTANCE_ID=$VB_INSTANCE_ID" "VB_ARCHIVE_DIR=$ARCHIVE_DIR" "VB_ARCHIVE_KEY_DIR=$KEY_DIR"
} | put "$SHARED/.env" "$WEB_USER" 640
db check "$SHARED/.env" DATABASE_URL vb_app \
  || { rm -f "$SHARED/.env"; die "The login vb_app was not accepted." "Run the install again and type it again."; }
unset PASSWORD
ok "both logins work; the app's secret keys were made on this server"

step "Tables and lists"
in_new ./venv/bin/alembic upgrade head
run_seeds
ok "done"

step "Identity"
read -r stamped kind admins _ <<< "$(db ready "$SHARED/.env.owner" MIGRATION_DATABASE_URL)"
if [[ "$stamped" == - ]]; then
  in_new ./venv/bin/python -m scripts.stamp_instance "$VB_INSTANCE_ID" --operator "$VB_OPERATOR"
elif [[ "$stamped" != "$VB_INSTANCE_ID" ]]; then
  die "This database belongs to the installation $stamped, not $VB_INSTANCE_ID." "Is it the right database?"
fi
if [[ "$kind" != SHARED ]]; then
  warn "Next: declare this a shared installation. This cannot be undone; every removal then needs two admins."
  confirm "Type SHARED to continue:" SHARED || die "Not declared."
  in_new ./venv/bin/python -m scripts.instance_settings --declare-kind SHARED --operator "$VB_OPERATOR"
fi
ok "$VB_INSTANCE_ID, shared"

step "The first admin: $VB_ADMIN_EMAIL"
if [[ "$admins" == 0 ]]; then
  info "Type the password this person will sign in with, twice."
  in_new ./venv/bin/python -m seeds.create_admin --email "$VB_ADMIN_EMAIL" --name "$VB_ADMIN_NAME" --operator "$VB_OPERATOR"
else
  ok "there already"
fi
in_new ./venv/bin/python -m scripts.apply_launch_scope --actor-email "$VB_ADMIN_EMAIL" --operator "$VB_OPERATOR"
read -r _ _ _ audit <<< "$(db ready "$SHARED/.env.owner" MIGRATION_DATABASE_URL)"
[[ "$audit" == ok ]] || die "This database allows back-dated audit records." "Do not go live. Tell Lilly."
ok "first-launch scope set; audit records cannot be back-dated"

step "Start the app"
switch_to "$NEW"
for unit in "$STAGE"/deploy/*.service "$STAGE"/deploy/*.timer; do
  fill "${unit##*/}" > "/etc/systemd/system/${unit##*/}"
done
systemctl daemon-reload
systemctl enable -q "$SERVICE"
systemctl restart "$SERVICE"
api_answers || { show_api_log; die "The app did not start." "The last line above says why; docs/DEPLOY.md §8 says what to do."; }
ok "running on the internal port $VB_API_PORT"

step "The web address"
if command -v getenforce >/dev/null && [[ "$(getenforce)" == Enforcing ]]; then setsebool -P httpd_can_network_connect 1; fi
site_file=/etc/nginx/conf.d/zz-value-bridge.conf          # zz: read last, so another app stays the default site
# Debian and Ubuntu read sites-enabled after conf.d, so there "last" is in that folder
if [[ -d /etc/nginx/sites-enabled ]] && grep -q '^[^#]*sites-enabled' /etc/nginx/nginx.conf; then
  site_file=/etc/nginx/sites-enabled/zz-value-bridge.conf
fi
before="$(other_site)"
[[ -f $site_file ]] && before=""                           # a second run: our own site may be the answer already
# HSTS counts for a web name on every port: only when the name is ours alone, which is when we have port 443
if [[ "$VB_HTTPS_PORT" == 443 ]]; then cat "$STAGE/deploy/value-bridge-headers.inc"
else grep -v Strict-Transport-Security "$STAGE/deploy/value-bridge-headers.inc"; fi > /etc/nginx/value-bridge-headers.inc
chmod 644 /etc/nginx/value-bridge-headers.inc
fill nginx-value-bridge.conf > "$site_file"
nginx -t 2>&1 | sed 's/^/      /' || { rm -f "$site_file"; die "nginx refuses the new site; it was taken out again."; }
systemctl is-active -q nginx || systemctl enable -q --now nginx
systemctl reload nginx
sleep 1
if [[ -n "$before" ]] && { [[ "$(other_site)" != "$before" ]] || ours_by_default; }; then
  rm -f "$site_file"; systemctl reload nginx
  die "The new site took over another app's address on port $VB_HTTPS_PORT; it was taken out again." \
      "Nothing else changed. Use another VB_HTTPS_PORT, or ask Lilly."
fi
screens_served || die "The sign-in page is not served at $SITE." "sudo tail -20 /var/log/nginx/error.log"
ok "$SITE answers"

step "Scheduled jobs"
timers enable -q --now
systemctl start vb-backup-db.service \
  || { journalctl -u vb-backup-db -n 10 --no-pager -o cat | sed 's/^/      /'; die "The nightly backup does not work."; }
ok "daily: backup (the first is in $BACKUP_DIR/nightly), import clean-up, archive files; weekly: the archive check"
printf 'OK %s %s\n' "$RELEASE" "$(date -u +%FT%TZ)" > "$APP/DEPLOYED"
record INSTALLED

step "Installed. Still to do by hand (docs/DEPLOY.md §2)"
info "1. Open $SITE on your own computer and sign in."
info "2. Ask IS to confirm: you cannot change or delete their daily Azure Backup, and how it leaves out $KEY_DIR."
info "3. Rehearse one restore before any client data goes in (docs/DEPLOY.md §7)."
