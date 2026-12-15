# Changelog

## 1.6 (security hardening, not deployed yet)
- Login codes are stored as HMAC-SHA256 with `BLABOG_SECRET` from `.env`; old hashes are upgraded at each person's next login, so nobody needs a new code.
- Failed-login limit is kept in the database (survives restarts), groups IPv6 per /64, stores only a keyed hash of the address for 10 minutes, and allows 20 wrong codes per 10 minutes per address. A warning is logged when many addresses fail at once.
- The first admin is no longer created at startup: no code in the container log, no `data/admin-code.txt`. `python manage.py admin-code` creates or resets the main admin and prints a 16-character code once. An old `admin-code.txt` is deleted after the next main admin login.
- Sessions: 14 days absolute / 7 days idle (admins 12 h / 4 h) instead of 30 days; ended when admin rights change; `__Host-` cookie over HTTPS; "Log alle ud" button in Redaktion and `manage.py logout-all`. Existing sessions end once at the update.
- Uploads: request body limits (130 MB for saving a page, 64 KB elsewhere), 50 MP / 12000 px image limit checked before decoding, only JPEG/PNG/WebP decoders, reduced-size JPEG decoding, processing in a worker thread (max 2 at once). The export ZIP is written to a temp file instead of memory.
- CSRF: requests that change data need the `X-Blabog` header and a same-origin `Origin`/`Sec-Fetch-Site`.
- Headers: CSP allows the inline script only by hash (no `'unsafe-inline'` for scripts), plus `frame-ancestors`, `base-uri`, `object-src`, `Permissions-Policy`, COOP/CORP, `no-store` for API responses; no `Server` header.
- Production compose: app container read-only with no capabilities, no-new-privileges, memory/process limits, log rotation; Caddy body limit and timeouts; `BLABOG_SECRET` required.
- Local compose binds to 127.0.0.1 by default (`BLABOG_BIND`); the Docker image trusts `X-Forwarded-For` only from localhost.
- Data files are created private (umask 077, `data/` mode 700); SQLite `secure_delete` is on.
- Backups are encrypted with age on the server (`deploy/backup-export.sh`); `backup-pull.sh` and `backup.sh` store only `.tar.gz.age` files. Restricted backup user and restore steps in `SECURITY.md`.
- Dependencies updated for known vulnerabilities: fastapi 0.168.1 + starlette 1.10.0, uvicorn 0.57.0, pillow 13.0.0, python-multipart 0.0.34.
- Privacy texts (Danish and German) updated for the new cookie name and lifetime and the hashed IP addresses.

## Unreleased (before 1.6)
- Operator and school details for the Impressum and privacy policy come from `.env` (`OPERATOR_*`, `SCHOOL_NAME`); `static/index.html` only holds placeholders.
- README, `.env.example` and made-up example participants in `examples/participants.txt`.
- Backup scripts take their paths from environment variables.
- `.env` and `.git` are kept out of the Docker image.

## 1.5
- Inbox icon in the top bar with a badge: participants see the status of their write-access requests (Venter, Godkendt, Afvist); admins see open requests and reports.
- Rettigheder dialog fits on phones.

## 1.4
- "Spørg om lov til at skrive" button on pages you can read but not write, with an optional message to the committee.
- "Anmodninger" card in Redaktion to approve or reject write-access requests; approving gives the same right as the Rettigheder dialog.
- Privacy texts (German and Danish) cover write requests.

## 1.3
- Reworked site and legal texts; full Danish translation of the privacy policy at `#databeskyttelse`.
- `docker-compose.prod.yml` + `deploy/Caddyfile`: Caddy in front with automatic HTTPS, app only reachable through Caddy, secure cookies.
- Login rate limit no longer trusts a client-supplied X-Forwarded-For header.
- `deploy/backup-pull.sh`: pull backups from the web server to another machine over SSH.

## 1.2
- Emoji reactions on pages (names on hover, one per emoji per person, not part of the print export).
- "Vælg alle i …" per class in the Rettigheder dialog.

## 1.1
- One shared page per person (one text field up to 6000 characters, up to 12 photos); everyone logged in reads every page; nobody edits their own page.
- Writing rights per person, admin promote/demote, printable code cards, page lock with deadline, overview, content reports, export as one folder per person, unsaved-changes warning.
- Only admins can delete photos. `backup.sh` for local backups.

## 1.0
- First prototype: personal login codes (stored hashed), messages and photos per class, admin area, photo re-encoding that strips EXIF/GPS, no tracking and no external content.
