#!/bin/sh
# Writes one ENCRYPTED Blåbog backup (database snapshot + photos, tar.gz encrypted with age) to stdout.
# Runs on the web server as root, because data/ belongs to the app user (uid 10001) and is mode 700.
#
# Encryption uses age public keys only (BLABOG_BACKUP_RECIPIENTS, one "age1..." key per line). The matching
# private key must NOT be on this server or on the backup machine; keep it offline (e.g. your laptop + a USB
# stick). Then a stolen backup disk or a stolen server reveals nothing. See SECURITY.md for setup and restore.
#
# Not included on purpose: .env (BLABOG_SECRET, operator details). Keep BLABOG_SECRET in your password manager;
# a restore needs it, or every login code has to be renewed (SECURITY.md, "Restore").
#
# Install for the restricted backup user (see SECURITY.md):
#   sudo install -o root -g root -m 755 deploy/backup-export.sh /usr/local/sbin/blabog-backup-export
set -eu
APP=${BLABOG_APP:-/opt/blabog}
RECIPIENTS=${BLABOG_BACKUP_RECIPIENTS:-/etc/blabog/backup-recipients.txt}
CONTAINER=${BLABOG_CONTAINER:-blabog-web}
command -v age >/dev/null 2>&1 || { echo "age is not installed (apt install age)" >&2; exit 1; }
grep -q '^age1' "$RECIPIENTS" 2>/dev/null || { echo "no age public key in $RECIPIENTS" >&2; exit 1; }
umask 077
TMPD=$(mktemp -d)
cleanup() { rm -rf "$TMPD"; docker exec "$CONTAINER" rm -f /tmp/backup.db >/dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM
# consistent SQLite snapshot (safe while the app is running)
docker exec "$CONTAINER" python -c "import sqlite3;s=sqlite3.connect('/data/blabog.db');d=sqlite3.connect('/tmp/backup.db');s.backup(d);d.close();s.close()"
docker exec "$CONTAINER" cat /tmp/backup.db > "$TMPD/blabog.db"
tar -czf - -C "$TMPD" blabog.db -C "$APP/data" photos | age -R "$RECIPIENTS"
