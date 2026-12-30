# Changelog

## 1.14 (only the main admin manages admins, Dashboard)
- Only the main admin can give and take away admin rights. The server refuses it for promoted admins, and their buttons are gone.
- Promoted admins can no longer delete another admin or make a new login code for one. They can still make a new code for themselves and do everything else as before.
- "Redaktion" is now called "Dashboard". Old `#redaktion` links still work.

## 1.13.2 (print shop named)
- Section 5 of the privacy policy (German and Danish, "Stand" 30 Dec 2026) names the print shop, FLYERALARM GmbH in Würzburg.

## 1.13.1 (privacy policy texts in legal/)
- The corrected privacy policy (German and Danish, "Stand" 28 Dec 2026) is in `legal/`, with placeholders instead of the operator's details. The real details come only from `.env`.

## 1.13 (privacy policy outside the repository)
- The privacy policy (German and Danish) is no longer in the code. The app reads it from `legal/` on the server, mounted read-only and ignored by git, and serves it at `/legal/datenskydd` and `/legal/databeskyttelse`. The files must be on the server **before** the update.
- If a file is missing, the page shows a contact note and the log says so.

## 1.12 (opening in early January, login page without class names)
- The login page no longer names the classes, the same as the waiting page.
- The "under construction" page and the API message say "i starten af januar 2027" instead of 1 January. The opening itself still follows `LAUNCH_AT` in `.env`.

## 1.11.3 (waiting page without class names)
- The "under construction" page no longer names the classes.

## 1.11.2 (waiting page in the new look, more natural texts)
- The "under construction" page (`soon.html`) looks like the front of the book, the same as the login page. It has no design or dark mode buttons and follows the setting of the device.
- Its heading "Sådan kommer du med" is now "Sådan er du med".
- The Danish texts in menus, buttons, headings and hints read more naturally, e.g. "Skriv om andre" instead of "Jeg skriver". Legal texts and consent texts are unchanged.

## 1.11.1 (two designs)
- The design button has two choices: "Bøger" (standard) and "Original med bøger". The original without book covers is gone; a browser that had saved it gets the original with book covers.

## 1.11 (new design, dark mode button, design button)
- New standard design "Bøger": every person is a small blue book, thicker the more is written, white while the page is empty. A red bookmark marks the pages you may write on. The rules from the footer have their own page (`#regler`).
- Button "Design" with three choices: "Bøger" (standard), "Original" (the design up to 1.10) and "Original med bøger" (the original with a book cover per person).
- Button "Mørk"/"Lys" for all designs. Until someone presses it, the site follows the setting of the device.
- Both choices are kept only in the visitor's own browser (local storage). The privacy policy says so in section 6, in both languages.
- Original design: the initials in the coloured circles are white and readable again.
- New files `static/bog.css` (standard design and book covers) and `static/theme.js` (the two buttons), and two more self-hosted fonts, Besley and Source Sans 3 (OFL).

## 1.10 (four parts per page)
- Every page now has four parts: "Lidt om", "Pinlig situation / Største bommert" (400 characters), "Om ti år" (1 to 2 sentences, 200 characters) and "Citater" (up to 20 quotes, each with an optional where/when). Empty parts are not shown.
- The existing text of a page becomes "Lidt om"; nothing is lost. The database gets three new columns at the first start.
- Rights, the lock, reactions and reports work as before and apply to the whole page.
- Earlier versions and the export (`tekst.txt`, `oversigt.csv`) include all four parts. In `oversigt.csv` the column `tekst` is now `lidt_om`, followed by three new columns.
- Restoring a version from before 1.10 leaves the three newer parts as they are.

## 1.9.3 (IPv6 visitors)
- The inner Docker network has IPv6, so IPv6 visitors keep their own address. Before, Docker forwarded them through a helper process and the app saw all of them as one internal address, so they shared one login fail limit and one request limit.
- Caddy reaches the app by its fixed IPv4 address and sends it exactly one address in `X-Forwarded-For` (`{client_ip}`); anything the client sent is dropped.
- Cloudflare was tried as a proxy and left out on purpose: DNS only, so no visitor traffic passes through it and the privacy policy is unchanged.

## 1.9.2 (version label)
- Footer says "Version 1.9.2" instead of "Prototype version 1.9". After login it shows the version the server reports, so it no longer goes out of date.

## 1.9.1 (tab icon)
- Favicon and app icon: the blue Blåbog book with the gold spine (`static/icons/`, `static/favicon.ico`, SVG for sharp tabs, `apple-touch-icon` for phone home screens) and `theme-color`. Shown on the under-construction page too.

## 1.9 (under construction page)
- New optional launch gate: with `LAUNCH_AT` in `.env` (e.g. `2027-01-01T00:00:00+01:00`) everyone sees "Siden er under opbygning" (`soon.html`, Danish, with Impressum and a short Datenschutz note) and the API answers 503 until that moment. The gate turns itself off at that time.
- `/vorschau/<PREVIEW_KEY>` sets an HttpOnly preview cookie (30 days) so the operator can use and test the real site before the launch. Wrong keys get 404. `deploy/make-env.sh` fills in a random `PREVIEW_KEY`.

## 1.8 (launch hardening)
- **Code key + forced key change at the first admin login.** Login codes are now hashed with a key derived from `BLABOG_SECRET` and a random 256-bit code key in `data/code-key.json` (mode 600, made with `secrets.token_bytes`). New installs and upgrades start without a code key; the main admin's first login shows "Første login: lav en ny nøgle", and Redaktion answers 428 until it is done. The key change also gives the main admin a new 16-character code, so the first-admin code from the log stops working.
- Redaktion card "Nøgle til login-koder" (main admin): version, fingerprint, "Ny nøgle" at any time, "Glem gammel nøgle". Existing codes keep working after a change and move to the new key at the next login; one old key is kept.
- `BLABOG_SECRET` must look random: the app refuses short ones, ones with fewer than 10 different characters and placeholder words. New `deploy/make-env.sh` makes `.env` with a random secret (mode 600).
- Request limit per address: 300 reads and 60 writes a minute (429 after that), counters only in memory for about 2 minutes. Privacy policy (both languages, "Stand" 17 Dec 2026) mentions it.
- Login flood no longer locks everyone out: after 300 wrong codes in 10 minutes only addresses that sent a wrong code are stopped.
- Caddy: fixed the upload limit for page saves (the pattern still expected numeric ids from before 1.7, so saving photos would have hit the 64 KB limit); slow-client timeouts and a 16 KB header limit; scanner paths (`/.env`, `/.git`, `/wp-*`, `*.php`, ...) get an empty 404; `X-Robots-Tag: noindex`; `Via` header removed. Includes the www redirect and punycode note from the open Caddy PR.
- uvicorn: `--limit-concurrency 64`, `--timeout-keep-alive 5`, no `Server` header.
- Production containers: read-only file system, small `/tmp` tmpfs, all capabilities dropped (Caddy keeps `NET_BIND_SERVICE`), `no-new-privileges`, memory/process limits, log rotation.
- Headers: CSP adds `object-src 'none'`, `base-uri 'none'`, `form-action 'self'`, `frame-ancestors 'none'`; `Cross-Origin-Resource-Policy: same-origin`; `robots.txt` disallows everything.
- Fonts are checked against fixed SHA-256 hashes at build time.
- Backups include `code-key.json` (still useless without `BLABOG_SECRET`). `.dockerignore`/`.gitignore` also keep backups, keys and `.env.*` files out.
- Invalid JSON bodies get 400 instead of 500. New `app.reset_main_admin()` for a lost main admin code.
- `SECURITY.md` rewritten (keys table, limits, what is encrypted); new `deploy/SERVER-HARDENING.md`.
- Tests for the key change, rotation, weak secrets, request limits, robots and bad JSON (30 tests).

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
