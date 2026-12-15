#!/bin/sh
# Remote Blåbog backup: run on the backup machine (e.g. lizard-doggo). Pulls an ENCRYPTED backup from the web
# server over SSH. The server encrypts it (deploy/backup-export.sh) before it leaves, so this machine never
# sees plaintext and never needs the private key. Keeps the last KEEP copies.
# Not scheduled by default; e.g. weekly with cron:
#   15 4 * * 0 /path/to/blabog/deploy/backup-pull.sh >> /path/to/backups/backup.log 2>&1
# Settings (environment):
#   BLABOG_REMOTE      SSH target, normally the restricted user: blabog-backup@your-server (see SECURITY.md)
#   BLABOG_REMOTE_CMD  command to run there (ignored when the key has a forced command, which is recommended)
#   BLABOG_BACKUP_DIR  local target folder (default ~/blabog-backups)
#   KEEP               number of copies (default 4)
set -eu
REMOTE=${BLABOG_REMOTE:-blabog-backup@blabog-server}
REMOTE_CMD=${BLABOG_REMOTE_CMD:-sudo -n /usr/local/sbin/blabog-backup-export}
DEST=${BLABOG_BACKUP_DIR:-$HOME/blabog-backups}
KEEP=${KEEP:-4}
STAMP=$(date +%Y%m%d-%H%M)
umask 077
mkdir -p "$DEST"
chmod 700 "$DEST"
PART="$DEST/.blabog-$STAMP.part"
trap 'rm -f "$PART"' EXIT INT TERM
ssh -o BatchMode=yes "$REMOTE" "$REMOTE_CMD" > "$PART"
# refuse anything that isn't an age file (e.g. an error message or an unencrypted tar)
[ "$(head -c 21 "$PART")" = "age-encryption.org/v1" ] || { echo "$(date -Is) FAILED: not an encrypted backup" >&2; exit 1; }
mv "$PART" "$DEST/blabog-$STAMP.tar.gz.age"
ls -1t "$DEST"/blabog-*.tar.gz.age | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "$(date -Is) ok blabog-$STAMP.tar.gz.age"
