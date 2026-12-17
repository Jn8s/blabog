# Changelog

## 1.7 (random ids)
- People and photos get a random public id (UUID v4). Links (`#elev-…`), API paths (`/api/pages/…`, `/api/photos/…`, `/api/admin/students/…`) and every id the API returns use it, so pages and photos can no longer be found by counting 1, 2, 3. Numeric ids are refused with 404.
- The integer ids stay as internal database keys; they never leave the server.
- Migration: on the first start of 1.7, every existing person and photo gets a UUID (`students.uid`, `page_photos.uid`, unique index). Login codes, pages, photos, rights, reactions and requests keep working; only old bookmarked links change. A trigger fills in a UUID for rows added by hand.
- Export ZIP folders are named `Name-<first 8 characters of the id>` instead of `Name-<number>`.
- Footer version text was still 1.5; now 1.7.
- Tests for the random ids, the permission dialog by id, photo order by id and the migration of a 1.6 database.

## 1.6 (security hardening)
- Dependencies updated to versions without known vulnerabilities (`pip-audit` clean): fastapi 0.168.1 with starlette 1.10.0, uvicorn 0.57.0, pillow 13.0.0, python-multipart 0.0.34. Starlette is pinned too.
- Photos: only the JPEG, PNG, WebP and MPO parsers may open an upload; images over 60 MP are refused before decoding; decoding runs in a worker thread (max 2 at once).
- Request size limits: 200 MB for saving a page, 64 KB for every other request, in Caddy and in the app (also for chunked uploads). Saving a page checks login and write permission before the upload is read.
- Login codes are stored as HMAC-SHA256 with the new required `BLABOG_SECRET` (from `.env`). Codes from 1.5 keep working: they are recognised once and re-stored with the new hash at the next login. The app refuses to start without the secret.
- First admin code: `data/admin-code.txt` is private (600) and deleted at the main admin's first login. New "Ny admin-kode" button in Redaktion (main admin only) makes a new 12-character code, shown once, so the code printed in the log stops working.
- Backups (`backup.sh`, `deploy/backup-pull.sh`) are encrypted with age for `BLABOG_BACKUP_AGE_RECIPIENT` and named `blabog-STAMP.tar.gz.age`; without the variable they refuse to run. `backup-pull.sh` encrypts before writing to disk. Restore steps in the README.
- Dockerfile no longer trusts `X-Forwarded-For` by default (`docker-compose.prod.yml` still trusts Caddy only).
- Failed-login store: entries older than 10 minutes are removed for all addresses on every login call (as the privacy policy says), at most 10,000 addresses are kept, IPv6 counts per /64, and after 300 wrong codes within 10 minutes across all addresses everyone gets "For mange forsøg" until it calms down.
- Privacy policy (German and Danish): section 8 now says photos are removed by the committee on request (participants can't delete photos themselves); section 7 says backups are stored encrypted. README lists the print-shop placeholder as a launch TODO.
- Headers: `Permissions-Policy` (no camera, microphone, geolocation) and `Cross-Origin-Opener-Policy: same-origin`; Caddy drops the `Server` header.
- The page script moved from `index.html` to `static/app.js`; the CSP no longer allows inline scripts. Operator details reach the legal texts through a non-executed JSON block.
- Text history: the last 20 versions of each page's text are kept (`page_history`); admins see them under the edit form ("Tidligere udgaver") and can restore one. Deleted together with the person and by "Slet alt". Privacy policy (sections 5 and 8, both languages) says so.
- `tests/test_security.py` (pytest + FastAPI TestClient, deps in `requirements-dev.txt`): legacy code migration, missing secret, uploads, body limits, login limits.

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
