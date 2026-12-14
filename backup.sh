#!/bin/sh
# Local Blåbog backup: database (consistent SQLite copy) + photos. Keeps the last KEEP_DAYS days.
# Run on the machine where the blabog-web container runs. Not scheduled by default; e.g. with cron:
#   30 3 * * * /path/to/blabog/backup.sh >> /path/to/backups/backup.log 2>&1
# Settings (environment): BLABOG_APP (app folder, default: this script's folder),
# BLABOG_BACKUP_DIR (default: ./backups next to the app), KEEP_DAYS (default 7).
set -eu
APP=${BLABOG_APP:-$(cd "$(dirname "$0")" && pwd)}
DEST=${BLABOG_BACKUP_DIR:-$APP/backups}
KEEP_DAYS=${KEEP_DAYS:-7}
STAMP=$(date +%Y%m%d-%H%M)
mkdir -p "$DEST"
docker exec blabog-web python -c "import sqlite3;s=sqlite3.connect('/data/blabog.db');d=sqlite3.connect('/tmp/nightly.db');s.backup(d);d.close()"
docker cp blabog-web:/tmp/nightly.db "$DEST/tmp-$STAMP.db"
docker exec blabog-web rm -f /tmp/nightly.db
tar -czf "$DEST/blabog-$STAMP.tar.gz" -C "$DEST" "tmp-$STAMP.db" -C "$APP/data" photos
rm -f "$DEST/tmp-$STAMP.db"
chmod 600 "$DEST/blabog-$STAMP.tar.gz"
find "$DEST" -name 'blabog-*.tar.gz' -mtime +$((KEEP_DAYS - 1)) -delete
echo "$(date -Is) ok blabog-$STAMP.tar.gz"
