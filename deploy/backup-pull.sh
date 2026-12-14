#!/bin/sh
# Remote Blåbog backup: run on a backup machine, pulls the database + photos from the web server over SSH.
# The backup machine connects out; nothing has to connect in to it. Keeps the last KEEP copies.
# Not scheduled by default; e.g. weekly with cron:
#   15 4 * * 0 /path/to/blabog/deploy/backup-pull.sh >> /path/to/backups/backup.log 2>&1
# Settings (environment): BLABOG_REMOTE (SSH target, key login), BLABOG_REMOTE_APP (app folder on the
# server), BLABOG_BACKUP_DIR (local target folder), KEEP (number of copies, default 4).
set -eu
REMOTE=${BLABOG_REMOTE:-root@blabog-server}   # SSH target of the web server (key login)
APP=${BLABOG_REMOTE_APP:-/opt/blabog}           # app folder on the server
DEST=${BLABOG_BACKUP_DIR:-$HOME/blabog-backups}
KEEP=${KEEP:-4}
STAMP=$(date +%Y%m%d-%H%M)
mkdir -p "$DEST"
ssh "$REMOTE" "docker exec blabog-web python -c \"import sqlite3;s=sqlite3.connect('/data/blabog.db');d=sqlite3.connect('/tmp/weekly.db');s.backup(d);d.close()\" \
  && docker cp blabog-web:/tmp/weekly.db /tmp/weekly.db && docker exec blabog-web rm -f /tmp/weekly.db \
  && tar -czf - -C /tmp weekly.db -C $APP/data photos; rc=\$?; rm -f /tmp/weekly.db; exit \$rc" > "$DEST/blabog-$STAMP.tar.gz"
chmod 600 "$DEST/blabog-$STAMP.tar.gz"
ls -1t "$DEST"/blabog-*.tar.gz | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "$(date -Is) ok blabog-$STAMP.tar.gz"
