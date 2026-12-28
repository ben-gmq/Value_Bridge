#!/usr/bin/env bash
# Value Bridge — put a new version on the server, or go back to one that is still there. Started by scripts/deploy.sh.
#   server_update.sh                       the version in the holding folder
#   server_update.sh --rollback <commit>   an earlier version, only if no database change lies between
# If it fails, the version that last worked is started again, but only when it fits the database as it is then. Otherwise the
# app stays stopped, also through a restart of the machine, and the steps back are printed.
set -euo pipefail
# shellcheck source=server_lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/server_lib.sh"

STOPPED=no; OLD=""; GOOD=""; REVISION=""

migrations() { "$VB_PYTHON" -I "$STAGE/scripts/pending_migrations.py" "$1/backend/alembic/versions" "$2"; }
fits() { local left; left="$(migrations "$1" "$2" 2>/dev/null)" && [[ -z "$left" ]]; }     # fits <version folder> <revision>

finished() {
  local rc=$? now backup
  [[ $rc -ne 0 ]] || return 0
  set +e
  trap '' INT TERM HUP          # going back must finish, whatever happens to the terminal
  printf '\n%sThe update did not finish.%s It stopped at: %s\n' "$BOLD" "$OFF" "$STEP"
  if [[ $STOPPED == no ]]; then
    if systemctl is-active -q "$SERVICE"; then info "Nothing live was changed; the version from before is still running."
    else info "Nothing was changed. The app was already stopped, and still is."; fi
    exit "$rc"
  fi
  now="$(db revision "$SHARED/.env.owner" MIGRATION_DATABASE_URL 2>/dev/null)"
  if [[ -n "$now" ]] && fits "$GOOD" "$now"; then
    switch_to "$GOOD"
    systemctl restart "$SERVICE"
    if api_answers; then
      systemctl enable -q "$SERVICE"
      timers enable -q --now
      record "FAILED at: $STEP; $(basename "$GOOD") running"
      ok "The version from before fits the database and is running again: $(basename "$GOOD")"
      exit "$rc"
    fi
  fi
  systemctl disable -q --now "$SERVICE"
  record "FAILED at: $STEP; app stopped"
  # shellcheck disable=SC2012
  backup="$(ls -1t "$BACKUP_DIR"/*_at-"$(migrations "$GOOD" head)".dump 2>/dev/null | head -1)"
  printf '%s  THE APP IS STOPPED, and so are its scheduled jobs.%s Keep it that way and do this:\n' "$RED" "$OFF"
  info "1. Send Lilly the lines above."
  info "2. If the cause can be fixed, run scripts/deploy.sh again: every step is safe to repeat."
  info "3. To go back instead (docs/DEPLOY.md §3, Going back): scripts/deploy.sh --rollback $(basename "$GOOD")"
  info "   If it answers that the version does not fit the database, restore this backup first:"
  info "   ${backup:-none from an update fits that version: look in nightly/, or ask IS for the daily Azure Backup}"
  exit "$rc"
}
trap finished EXIT
trap 'exit 130' INT TERM HUP

load_conf "$CONF"
lock
OLD="$(readlink -f "$APP/current" || true)"
[[ -f "$OLD/.complete" && -f $APP/DEPLOYED ]] || die "No installed version was found." "First: scripts/deploy.sh --first-install"
PY_DB=$OLD
read -r _ GOOD _ < "$APP/DEPLOYED"
GOOD=$APP/releases/$GOOD

if [[ "${1:-}" == --rollback ]]; then
  ROLLBACK=yes
  RELEASE="${2:-}"
  [[ "$RELEASE" =~ ^[0-9a-f]{40}$ && -f "$APP/releases/$RELEASE/.complete" ]] \
    || die "That version is not on the server." "There: $(cd "$APP/releases" && echo *)"
  NEW=$APP/releases/$RELEASE
else
  ROLLBACK=no
  read_release
  prepare_release
fi

step "Database changes"
REVISION="$(db revision "$SHARED/.env.owner" MIGRATION_DATABASE_URL)"
[[ -n "$REVISION" ]] || die "The database's version could not be read."
pending="$(migrations "$NEW" "$REVISION")" \
  || die "This version does not fit the database (see above). Nothing was changed." \
         "Going back across a database change means restoring a backup: docs/DEPLOY.md §3."
if [[ -n "$pending" ]]; then
  printf '%s\n' "$pending" | sed 's/^/    /'
else
  ok "none"
fi

no_job_running() {
  local job
  for job in "${JOBS[@]}"; do
    case "$(systemctl is-active "$job.service" || true)" in      # these jobs are "activating" as long as they run
      active|activating|deactivating)
        die "The scheduled job $job is running." "Wait a few minutes and run this again.";;
    esac
  done
}

step "Stop the app"
no_job_running
info "now running: $(basename "$OLD")"
info "next:        $RELEASE"
info "The app is down from here until the end, about two minutes. Unsaved typing is lost: tell the users first."
if [[ -n "$pending" ]]; then word=APPLY; else word=yes; fi
confirm "Type $word to continue:" "$word" || { ok "Nothing was changed."; exit 0; }
STOPPED=yes
# disabled too: a restart of the machine must not bring the app up in the middle of a change
timers disable -q --now
no_job_running                  # again: one may have started while the question above waited
systemctl disable -q --now "$SERVICE"
ok "stopped"

step "Back up the database"
file="$BACKUP_DIR/${VB_DB_NAME}_$(date -u +%Y%m%d_%H%M%S)_at-$REVISION.dump"
# .part until it is read back: only a complete backup is a *.dump, which is what is counted, kept and named for a restore
rm -f "$BACKUP_DIR"/*.part
db dump "$SHARED/.env.owner" MIGRATION_DATABASE_URL "$file.part" || die "The backup failed. Nothing was updated."
contents="$(as_ops pg_restore --list "$file.part")" || die "The backup cannot be read back. Nothing was updated."
for table in alembic_version app_user audit_event project baseline code_master; do
  grep -qE "TABLE DATA public $table " <<< "$contents" || die "The backup holds no $table. Nothing was updated."
done
mv "$file.part" "$file"
ok "$file ($(du -h "$file" | cut -f1)), read back and complete"

if [[ $ROLLBACK == no ]]; then
  if [[ -n "$pending" ]]; then
    step "Change the database"
    in_new ./venv/bin/alembic upgrade head
    ok "done; read the lines above (CLAUDE.md says what each asks)"
  fi
  step "Lists and control rules"
  run_seeds "$VB_ADMIN_EMAIL"
  ok "done"
fi

step "Start version ${RELEASE:0:7}"
switch_to "$NEW"
systemctl start "$SERVICE"
api_answers || { show_api_log; die "The new version did not start." "docs/DEPLOY.md §8 says what the last line means."; }
ok "the app answers and reaches its database"
systemctl enable -q "$SERVICE"
timers enable -q --now
printf 'OK %s %s\n' "$RELEASE" "$(date -u +%FT%TZ)" > "$APP/DEPLOYED.new"
mv "$APP/DEPLOYED.new" "$APP/DEPLOYED"          # never half written: every later update reads it
STOPPED=no
record "$([[ $ROLLBACK == yes ]] && echo "WENT BACK" || echo UPDATED)"
if screens_served; then ok "$SITE serves the new screens"
else warn "The app runs, but $SITE does not serve the new screens: sudo tail -20 /var/log/nginx/error.log"; fi

# Only now, after a success: backups hold client data and password hashes: the last few only, and none older than 90 days.
# shellcheck disable=SC2012
ls -1t "$BACKUP_DIR"/*.dump | tail -n +$((KEEP + 1)) | xargs -r rm -f --
find "$BACKUP_DIR" -name '*.dump' -mtime +90 -delete
# Old versions: keep the newest few, never the running one or the one before it.
# shellcheck disable=SC2012
ls -1dt "$APP"/releases/*/ | tail -n +$((KEEP + 1)) | while read -r dir; do
  dir="${dir%/}"
  [[ "$dir" == "$NEW" || "$dir" == "$OLD" || "$dir" == "$GOOD" ]] || rm -rf -- "$dir"
done

step "Done"
diff -rq "$GOOD/deploy" "$NEW/deploy" >/dev/null 2>&1 \
  || warn "This version brings other service or nginx files (deploy/); an update does not install them. Ask Lilly."
info "Open $SITE, press Ctrl+Shift+R, sign in and open one project."
[[ "$GOOD" == "$NEW" ]] || info "Back to the version before: scripts/deploy.sh --rollback $(basename "$GOOD")"
