# Security

If you find a security problem, please don't open a public issue. Report it privately through GitHub: **Security → Report a vulnerability** on this repository. You'll get an answer as soon as possible.

This is a small hobby project without a bug bounty.

---

# Notes for people running their own copy

## Ground rules
- Anything reachable from the internet runs with `docker-compose.prod.yml`: Caddy terminates HTTPS, the app container publishes no port, cookies are `Secure`. `docker-compose.yml` is plain HTTP for local testing and listens on `127.0.0.1` unless you set `BLABOG_BIND`. Never forward its port to the internet.
- Keep only ports 22, 80 and 443 open in a firewall *in front of* the server (e.g. the Hetzner Cloud Firewall). Docker bypasses `ufw`.
- Keep `data/`, `.env` and backups out of version control (all in `.gitignore`). `chmod 600 .env`, `chmod 700 data`.
- Anyone in the `docker` group is effectively root on the server.

## `BLABOG_SECRET`
Login codes are stored as HMAC-SHA256 with this key, so a copied database or backup can't be used to guess codes offline. It lives only in `.env`, never in `data/` or in backups.
- Generate: `openssl rand -hex 32`. Required by `docker-compose.prod.yml`.
- Store a copy in your password manager. A restore needs it.
- Existing installations (1.5 and older) keep working: old hashes are accepted once and replaced by the keyed hash at each person's next login.
- Changing or losing it makes every code invalid. Recovery: `manage.py admin-code` (below), then give everyone a new code in **Redaktion → Ny kode**.
- Without it (local testing only), codes fall back to plain SHA-256 and the app logs a warning at startup.

## The main admin account
Nothing is printed to the container log and no code file is written. After the first start, from a terminal on the server:

```sh
docker compose -f docker-compose.prod.yml exec blabog python manage.py admin-code
```

This creates the main admin (or gives it a new code) and prints a 16-character code once to your terminal. Output of `docker compose exec` is not stored in the container log. Put the code in your password manager. Running it again is also the recovery path if the code is lost: the old code stops working and the main admin's sessions end.

**Upgrading from 1.5 or older:** the existing admin code keeps working. `data/admin-code.txt` is made private at startup and deleted after the next main admin login. The old log line with the code is still in the container's log until the container is recreated: `docker compose -f docker-compose.prod.yml up -d --force-recreate blabog` (for the local file, leave out `-f …`).

Other `manage.py` commands: `logout-all` (end every session) and `clear-login-limits` (lift a login block for everyone, e.g. after a class kept mistyping on one school network).

## Login protection
- 20 wrong codes per 10 minutes per client address, then "For mange forsøg" until the oldest attempt is 10 minutes old. IPv6 addresses count per /64 network. The counter is stored in the database, so a restart doesn't reset it. Only a keyed hash of the address is stored, and only for 10 minutes.
- The client address is taken from `X-Forwarded-For` only when the request comes from the trusted proxy (Caddy's fixed address in the prod compose file; localhost otherwise). The limit holds across restarts and for the single app container in this setup; if you ever run several app containers, they share the database and therefore the limit.
- There is no global lockout on purpose: an attacker could otherwise lock everybody out. With 8-character codes (40 bits) and about 100 accounts, spread-out guessing has a negligible chance; the app logs a warning when more than about 50 wrong codes arrive within 10 minutes across all addresses. Check `docker logs blabog-web` if you get suspicious.
- A school network behind one public address shares the 20 attempts. If a class gets blocked, wait 10 minutes or run `manage.py clear-login-limits`.

## Sessions
- Participants: valid for 14 days, ends after 7 days without use. Admins: 12 hours, ends after 4 hours without use.
- A session ends when the person logs out, gets a new code, is deleted, or gets or loses admin rights (promoted people log in again to get an admin session).
- **Redaktion → Log alle ud** ends every session except your own; `manage.py logout-all` ends all of them.
- Cookie: `HttpOnly`, `SameSite=Strict`, and over HTTPS `Secure` with the `__Host-` prefix (`__Host-blabog_session`). Only a SHA-256 of the session token is stored.
- Updating from 1.5 ends all existing sessions once.

## Request protection
- Requests that change data must carry the `X-Blabog: 1` header (set by the page) and come from the same origin (`Origin` / `Sec-Fetch-Site`). Together with `SameSite=Strict` this blocks cross-site request forgery.
- Body limits: 130 MB for saving a page (text + up to 12 photos), 64 KB for everything else. Caddy enforces the same 130 MB and times out slow clients.
- Photos: max 15 MB per file, max 50 megapixels / 12000 px per side (checked before decoding), only the JPEG, PNG and WebP decoders are used, at most 2 photos are processed at once in a worker thread, and every photo is re-encoded (drops EXIF/GPS). Uploads are spooled to `data/tmp`, not RAM.
- Security headers: strict CSP (the page's inline script is allowed by hash only), `frame-ancestors 'none'`, `nosniff`, `no-referrer`, `Permissions-Policy`, COOP/CORP, `Cache-Control: no-store` on the API; HSTS from Caddy.
- If you change the inline `<script>` in `static/index.html`, nothing else is needed: the hash is computed at startup.

## Data on the server
- `data/blabog.db` (SQLite), `data/photos/`, `data/tmp/`. Created with mode 600/700 for the app user (uid 10001). SQLite `secure_delete` overwrites deleted content.
- Texts and photos are not encrypted at rest on the server; access to the server = access to the data. Protect the Hetzner, SSH and domain accounts with 2FA.
- Admin exports (ZIP) contain everything needed for printing. Delete them from your computer when done.

## Encrypted backups
Backups are encrypted on the web server with [age](https://age-encryption.org) before they leave it. The private key never touches the web server or the backup machine.

1. **Key pair, on your own computer** (not the server, not the backup machine):
   `age-keygen -o blabog-backup.key` → prints the public key `age1…`. Keep `blabog-backup.key` on your computer and a copy offline (USB stick in a drawer).
2. **Web server:** `sudo apt install age`, then
   ```sh
   sudo mkdir -p /etc/blabog && echo 'age1…' | sudo tee /etc/blabog/backup-recipients.txt
   sudo install -o root -g root -m 755 deploy/backup-export.sh /usr/local/sbin/blabog-backup-export
   ```
   If the app is not in `/opt/blabog`, set `BLABOG_APP` in the sudoers/forced command or edit the default at the top of the installed script.
3. **Restricted backup user on the web server**, so the backup machine's key can only fetch a backup, nothing else:
   ```sh
   sudo adduser --disabled-password --gecos "" blabog-backup
   echo 'blabog-backup ALL=(root) NOPASSWD: /usr/local/sbin/blabog-backup-export' | sudo tee /etc/sudoers.d/blabog-backup
   sudo chmod 440 /etc/sudoers.d/blabog-backup
   ```
   In `/home/blabog-backup/.ssh/authorized_keys` put the backup machine's public SSH key with a forced command:
   ```
   restrict,command="sudo -n /usr/local/sbin/blabog-backup-export" ssh-ed25519 AAAA… blabog-backup@backup-machine
   ```
   Add `blabog-backup` to `AllowUsers` if you use it in `sshd_config`.
4. **Backup machine:** `BLABOG_REMOTE=blabog-backup@your-server deploy/backup-pull.sh` (weekly cron line at the top of the script). It stores only `blabog-YYYYMMDD-HHMM.tar.gz.age`, mode 600, keeps 4, and refuses anything that isn't an age file.
   `backup.sh` does the same on the web server itself (run as root).
5. Old unencrypted backups (`blabog-*.tar.gz` from 1.5 and earlier) are not touched by the new scripts. Delete them yourself once you have a tested encrypted backup.

## Restore
On a computer that has the private key:

```sh
mkdir restore && age -d -i blabog-backup.key blabog-YYYYMMDD-HHMM.tar.gz.age | tar -xzf - -C restore
# restore/blabog.db and restore/photos/
```

On the server (or locally for a test):

```sh
docker compose -f docker-compose.prod.yml stop blabog
sudo mv data data.old && sudo mkdir -p data
sudo cp restore/blabog.db data/ && sudo cp -r restore/photos data/
sudo chown -R 10001 data && sudo chmod -R go-rwx data
# .env must contain the SAME BLABOG_SECRET as before
docker compose -f docker-compose.prod.yml up -d
```

If `BLABOG_SECRET` is lost: set a new one, run `manage.py admin-code`, log in and give everyone a new code (**Ny kode**). Texts and photos are unaffected. Test a restore once before real data goes in, then delete `restore/` and `data.old`.

## Dependencies
Pinned in `requirements.txt` (including Starlette, which FastAPI pulls in). 1.6 updated all of them because the 1.5 versions had published vulnerabilities, among others Starlette's Range-header DoS on file downloads (CVE-2025-62727), multipart parsing DoS bugs in Starlette and python-multipart, and many Pillow decoder memory bugs. Rebuild monthly with `docker compose -f docker-compose.prod.yml build --pull` to get Python, Debian and Caddy security updates, and check `pip-audit -r requirements.txt` before bumping versions.
