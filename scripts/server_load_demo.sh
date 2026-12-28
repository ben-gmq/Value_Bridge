#!/usr/bin/env bash
# Runs on a NEW server, as root, before the first install: puts the package made by backend/scripts/demo_for_server.sh into
# the empty database and the archive folders (docs/DEPLOY.md §2, "Starting with the demo data").
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE="${VB_STATE_DIR:-/var/lib/vb}"
die() { echo "STOPPED: $*" >&2; exit 1; }
# shellcheck source=/dev/null
. "$HERE/database.conf"
[[ ! -e /opt/vb/DEPLOYED ]] || die "Value Bridge is already installed here. This is only for a new server."
[[ -z "$(ls -A "$STATE/archive" "$STATE/keys" 2>/dev/null | grep -v ':$' || true)" ]] || die "$STATE already holds archive files or keys."

echo "The password of the database login vb_owner is asked next (nothing appears as you type)."
gzip -cd "$HERE/data.sql.gz" | psql -X -q -v ON_ERROR_STOP=1 --single-transaction \
  -h "$VB_DB_HOST" -p "$VB_DB_PORT" -U vb_owner -d "$VB_DB_NAME" > /dev/null \
  || die "The data was not loaded; the database is as it was. Is it the empty one of deploy/db_setup.sql?"

getent group vb > /dev/null || groupadd --system vb          # the install finds it and goes on
umask 007
mkdir -p "$STATE"; chmod 755 "$STATE"
mkdir -p "$STATE/archive" "$STATE/keys"
cp -r "$HERE/archive/." "$STATE/archive/"
cp -r "$HERE/keys/." "$STATE/keys/"
chgrp -R vb "$STATE/archive" "$STATE/keys"
find "$STATE/archive" "$STATE/keys" -type d -exec chmod 2770 {} +
find "$STATE/archive" "$STATE/keys" -type f -exec chmod 440 {} +
echo "The demo data is in. Next, on Ben's computer: ./scripts/deploy.sh --first-install"
