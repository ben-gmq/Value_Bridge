#!/usr/bin/env bash
# Value Bridge — deploy from Ben's computer. Ben runs it (AR-32); steps and what to expect: docs/DEPLOY.md.
#   ./scripts/deploy.sh --check               can the server be reached, and what runs there? Changes nothing
#   ./scripts/deploy.sh --first-install       once per server
#   ./scripts/deploy.sh                       put the version on GitHub's main on the server
#   ./scripts/deploy.sh --rollback <commit>   go back to a version still on the server
# It always ships exactly what is on GitHub's main, never what lies in this folder. No password is kept here: the server
# asks for its own.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
SETTINGS=scripts/deploy.env
export GIT_PAGER=cat SYSTEMD_PAGER=   # never stop in a pager
HOLD=vb-release                     # the holding folder, in the login's own home on the server

step() { printf '\n\033[1m▸ %s\033[0m\n' "$1"; }
ok()   { printf '  \033[32m✓ %s\033[0m\n' "$1"; }
die()  { printf '\n\033[31mSTOPPED: %s\033[0m\n' "$1"; [[ $# -lt 2 ]] || printf '  → %s\n' "$2"; exit 1; }

MODE="${1:-update}"
case "$MODE" in
  update|--check|--first-install) ;;
  --rollback) [[ "${2:-}" =~ ^[0-9a-f]{40}$ ]] || die "Give the full commit: --rollback <40 characters>";;
  *) sed -n '2,8s/^# \{0,1\}//p' "$0"; exit 2;;
esac

[[ -f $SETTINGS ]] || die "$SETTINGS does not exist." "cp scripts/deploy.env.example $SETTINGS, then fill it in."
git check-ignore -q "$SETTINGS" || die "$SETTINGS is not ignored by git."
# shellcheck disable=SC1090
. "$SETTINGS"
# An Entra ID login is itself an address, so there may be two @: ssh takes what follows the last one as the server.
[[ "${VB_SSH_TARGET:-}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*(@[A-Za-z0-9.-]+)?@[A-Za-z0-9][A-Za-z0-9.-]*$ ]] \
  || die "VB_SSH_TARGET must be login@server, or name@company.com@server for an Entra ID login."

TMP="$(mktemp -d)"
SSH=(-o ConnectTimeout=10 -o ControlMaster=auto -o "ControlPath=$TMP/ssh" -o ControlPersist=900)
finished() { ssh -O exit "${SSH[@]}" "$VB_SSH_TARGET" 2>/dev/null || true; rm -rf -- "$TMP"; }
trap finished EXIT
on_server() { ssh "${SSH[@]}" "$VB_SSH_TARGET" "$@"; }
as_root()   { ssh -t "${SSH[@]}" "$VB_SSH_TARGET" "sudo bash $*"; }     # -t: sudo and the installer ask questions

step "The server"
on_server true || die "$VB_SSH_TARGET cannot be reached." "Is the VPN connected? Has the Entra ID login run out (docs/DEPLOY.md §2)?"
ok "$VB_SSH_TARGET answers"
running="$(on_server 'cat /opt/vb/DEPLOYED 2>/dev/null || true')"
ok "running there: ${running:-nothing yet}"

if [[ $MODE == --check ]]; then
  on_server "systemctl list-units --all --no-pager --no-legend 'vb-*'; systemctl list-timers --all --no-pager 'vb-*'" || true
  if [[ -n "$running" ]]; then
    # asked directly: an app that keeps restarting never shows as "failed"
    on_server "curl -fsS --max-time 10 --retry 4 --retry-delay 2 --retry-connrefused http://127.0.0.1:${VB_API_PORT:?}/auth/setup" > /dev/null 2>&1 \
      || die "THE APP DOES NOT ANSWER on the server." "ssh $VB_SSH_TARGET, then sudo journalctl -u vb-api -n 50; docs/DEPLOY.md §8"
    ok "the app answers and reaches its database"
  fi
  printf '\n  A line with "failed" needs a person: ssh %s, then sudo journalctl -u <name> -n 50\n' "$VB_SSH_TARGET"
  exit 0
fi
if [[ $MODE == --rollback ]]; then
  as_root "$HOLD/scripts/server_update.sh --rollback $2"
  exit
fi

step "The version"
git fetch -q origin main || die "GitHub cannot be reached."
RELEASE="$(git rev-parse origin/main)"
git log -1 --format='  %h  %ad  %s' --date=short "$RELEASE"
old="$(cut -d' ' -f2 <<< "$running")"
if [[ -n "$old" ]] && git cat-file -e "$old^{commit}" 2>/dev/null; then
  git merge-base --is-ancestor "$old" "$RELEASE" || die "The server runs $old, which is not on main." "Ask Lilly."
  printf '  changes since the server'"'"'s version:\n'
  git log --format='    %h %s' "$old..$RELEASE" > "$TMP/log"
  head -20 "$TMP/log"
  [[ "$(wc -l < "$TMP/log")" -le 20 ]] || printf '    … %s in all\n' "$(wc -l < "$TMP/log")"
fi
printf '\n\033[1mSend this version to %s? Type yes to continue:\033[0m ' "$VB_SSH_TARGET"
read -r answer || true
[[ "$answer" == yes ]] || { ok "Nothing was sent."; exit 0; }

step "Build the screens"
mkdir "$TMP/code" "$TMP/out"
git archive "$RELEASE" backend frontend scripts deploy > "$TMP/code.tar"
tar -xf "$TMP/code.tar" -C "$TMP/code"
(cd "$TMP/code/frontend" && npm ci --silent --no-audit --no-fund && npm run build > "$TMP/build.log" 2>&1) \
  || { tail -20 "$TMP/build.log" 2>/dev/null || true; die "The screens could not be built. Nothing was sent."; }
[[ -f "$TMP/code/frontend/dist/index.html" ]] || die "The build made no index.html."
ok "built"

step "Send it to the holding folder"
rm -rf "$TMP/code/backend/tests"
mv "$TMP/code/backend" "$TMP/code/scripts" "$TMP/code/deploy" "$TMP/out/"
mv "$TMP/code/frontend/dist" "$TMP/out/web"
echo "$RELEASE" > "$TMP/out/RELEASE"
for v in VB_WEB_NAME VB_HTTPS_PORT VB_TLS_CERT VB_TLS_KEY VB_API_PORT VB_DB_HOST VB_DB_PORT VB_DB_NAME VB_INSTANCE_ID \
         VB_EMAIL_DOMAINS VB_ADMIN_EMAIL VB_ADMIN_NAME VB_OPERATOR VB_PYTHON; do
  printf '%s=%q\n' "$v" "${!v:-}"
done > "$TMP/out/deploy.conf"
tar -czf "$TMP/out.tgz" -C "$TMP/out" .
on_server "umask 077 && rm -rf $HOLD && mkdir $HOLD && tar -xzf - -C $HOLD" < "$TMP/out.tgz" \
  || die "Sending failed. Nothing live was changed."
ok "sent; nothing live has changed yet"

if [[ $MODE == --first-install ]]; then as_root "$HOLD/scripts/first_install.sh"; else as_root "$HOLD/scripts/server_update.sh"; fi
