#!/bin/sh
# Remote Blåbog backup: run on a backup machine, pulls the database + photos from the web server over SSH
# and ENCRYPTS them with age before anything is written to disk here. The backup machine connects out;
# nothing has to connect in to it. Keeps the last KEEP copies.
# Not scheduled by default; e.g. weekly with cron:
#   15 4 * * 0 BLABOG_BACKUP_AGE_RECIPIENT=age1... /path/to/blabog/deploy/backup-pull.sh >> /path/to/backups/backup.log 2>&1
# Settings (environment): BLABOG_BACKUP_AGE_RECIPIENT (required: age public key "age1..."),
# BLABOG_REMOTE (SSH target, key login), BLABOG_REMOTE_APP (app folder on the server),
# BLABOG_BACKUP_DIR (local target folder), KEEP (number of copies, default 4).
#
# Make the key pair on your own computer, not on the backup machine: `age-keygen -o blabog-backup-key.txt`.
# Only the public key (age1...) goes here. Then a stolen backup disk reveals nothing.
# Restore: age -d -i blabog-backup-key.txt blabog-STAMP.tar.gz.age | tar -xz   (gives weekly.db + photos/ + code-key.json)
set -eu
RECIPIENT=${BLABOG_BACKUP_AGE_RECIPIENT:-}
[ -n "$RECIPIENT" ] || { echo "BLABOG_BACKUP_AGE_RECIPIENT is not set: refusing to write an unencrypted backup." >&2; exit 1; }
command -v age >/dev/null 2>&1 || { echo "age is not installed (e.g. apt install age): no backup written." >&2; exit 1; }
REMOTE=${BLABOG_REMOTE:-root@blabog-server}   # SSH target of the web server (key login)
APP=${BLABOG_REMOTE_APP:-/opt/blabog}           # app folder on the server
DEST=${BLABOG_BACKUP_DIR:-$HOME/blabog-backups}
KEEP=${KEEP:-4}
STAMP=$(date +%Y%m%d-%H%M)
umask 077
mkdir -p "$DEST"
PART="$DEST/.blabog-$STAMP.part"
RC="$DEST/.blabog-$STAMP.rc"
trap 'rm -f "$PART" "$RC"' EXIT INT TERM
# sh has no pipefail: the exit code of the ssh side is written to $RC and checked below
{ ssh "$REMOTE" "K=''; [ -f $APP/data/code-key.json ] && K=code-key.json; docker exec blabog-web python -c \"import sqlite3;s=sqlite3.connect('/data/blabog.db');d=sqlite3.connect('/tmp/weekly.db');s.backup(d);d.close()\" \
  && docker cp blabog-web:/tmp/weekly.db /tmp/weekly.db && docker exec blabog-web rm -f /tmp/weekly.db \
  && tar -czf - -C /tmp weekly.db -C $APP/data photos \$K; rc=\$?; rm -f /tmp/weekly.db; exit \$rc" && echo 0 > "$RC" || echo 1 > "$RC"; } | age -r "$RECIPIENT" > "$PART"
[ "$(cat "$RC" 2>/dev/null)" = 0 ] || { echo "$(date -Is) FAILED: remote backup command failed, nothing kept" >&2; exit 1; }
mv "$PART" "$DEST/blabog-$STAMP.tar.gz.age"
chmod 600 "$DEST/blabog-$STAMP.tar.gz.age"
ls -1t "$DEST"/blabog-*.tar.gz.age | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "$(date -Is) ok blabog-$STAMP.tar.gz.age"
