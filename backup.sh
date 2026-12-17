#!/bin/sh
# Local Blåbog backup: database (consistent SQLite copy) + photos, ENCRYPTED with age. Keeps the last KEEP_DAYS days.
# Run on the machine where the blabog-web container runs. Not scheduled by default; e.g. with cron:
#   30 3 * * * BLABOG_BACKUP_AGE_RECIPIENT=age1... /path/to/blabog/backup.sh >> /path/to/backups/backup.log 2>&1
# Settings (environment): BLABOG_BACKUP_AGE_RECIPIENT (required: age public key "age1..."),
# BLABOG_APP (app folder, default: this script's folder), BLABOG_BACKUP_DIR (default: ./backups next to the app),
# KEEP_DAYS (default 7).
#
# Make the key pair on your own computer, NOT on this server: `age-keygen -o blabog-backup-key.txt`.
# It prints the public key (age1...) for BLABOG_BACKUP_AGE_RECIPIENT. Keep key.txt offline (and a second copy).
# Restore: age -d -i blabog-backup-key.txt blabog-STAMP.tar.gz.age | tar -xz   (gives blabog.db + photos/ + code-key.json)
set -eu
RECIPIENT=${BLABOG_BACKUP_AGE_RECIPIENT:-}
[ -n "$RECIPIENT" ] || { echo "BLABOG_BACKUP_AGE_RECIPIENT is not set: refusing to write an unencrypted backup." >&2; exit 1; }
command -v age >/dev/null 2>&1 || { echo "age is not installed (e.g. apt install age): no backup written." >&2; exit 1; }
APP=${BLABOG_APP:-$(cd "$(dirname "$0")" && pwd)}
DEST=${BLABOG_BACKUP_DIR:-$APP/backups}
KEEP_DAYS=${KEEP_DAYS:-7}
STAMP=$(date +%Y%m%d-%H%M)
umask 077
mkdir -p "$DEST"
TMPD=$(mktemp -d "$DEST/.tmp-$STAMP.XXXXXX")
PART="$DEST/.blabog-$STAMP.part"
RC="$DEST/.blabog-$STAMP.rc"
trap 'rm -rf "$TMPD"; rm -f "$PART" "$RC"' EXIT INT TERM
docker exec blabog-web python -c "import sqlite3;s=sqlite3.connect('/data/blabog.db');d=sqlite3.connect('/tmp/nightly.db');s.backup(d);d.close()"
docker cp blabog-web:/tmp/nightly.db "$TMPD/blabog.db"
docker exec blabog-web rm -f /tmp/nightly.db
# plaintext only ever goes through the pipe; what lands on disk is encrypted
# (sh has no pipefail: tar's exit code goes to $RC and is checked)
# code-key.json (1.8+) is needed to log in after a restore; it is useless without BLABOG_SECRET from .env
KEYF=""; [ -f "$APP/data/code-key.json" ] && KEYF=code-key.json
{ tar -czf - -C "$TMPD" blabog.db -C "$APP/data" photos $KEYF && echo 0 > "$RC" || echo 1 > "$RC"; } | age -r "$RECIPIENT" > "$PART"
[ "$(cat "$RC" 2>/dev/null)" = 0 ] || { echo "$(date -Is) FAILED: tar failed, nothing kept" >&2; exit 1; }
mv "$PART" "$DEST/blabog-$STAMP.tar.gz.age"
chmod 600 "$DEST/blabog-$STAMP.tar.gz.age"
find "$DEST" -name 'blabog-*.tar.gz.age' -mtime +$((KEEP_DAYS - 1)) -delete
echo "$(date -Is) ok blabog-$STAMP.tar.gz.age"
