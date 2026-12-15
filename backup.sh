#!/bin/sh
# Local Blåbog backup on the machine where the blabog-web container runs: same ENCRYPTED format as the
# remote backup (deploy/backup-export.sh), written to BLABOG_BACKUP_DIR. Keeps the last KEEP_DAYS days.
# Run as root (data/ is only readable by the app user). Needs age and a public key in
# BLABOG_BACKUP_RECIPIENTS (default /etc/blabog/backup-recipients.txt); see SECURITY.md.
# Not scheduled by default; e.g. with cron:
#   30 3 * * * /path/to/blabog/backup.sh >> /path/to/backups/backup.log 2>&1
set -eu
APP=${BLABOG_APP:-$(cd "$(dirname "$0")" && pwd)}
DEST=${BLABOG_BACKUP_DIR:-$APP/backups}
KEEP_DAYS=${KEEP_DAYS:-7}
STAMP=$(date +%Y%m%d-%H%M)
umask 077
mkdir -p "$DEST"
chmod 700 "$DEST"
PART="$DEST/.blabog-$STAMP.part"
trap 'rm -f "$PART"' EXIT INT TERM
BLABOG_APP="$APP" sh "$APP/deploy/backup-export.sh" > "$PART"
mv "$PART" "$DEST/blabog-$STAMP.tar.gz.age"
find "$DEST" -name 'blabog-*.tar.gz.age' -mtime +$((KEEP_DAYS - 1)) -delete
echo "$(date -Is) ok blabog-$STAMP.tar.gz.age"
