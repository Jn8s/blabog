# Security

If you find a security problem, please don't open a public issue. Report it privately through GitHub: **Security → Report a vulnerability** on this repository. You'll get an answer as soon as possible.

This is a small hobby project without a bug bounty.

## Notes for people running their own copy
- Keep `data/` and `.env` out of version control (both are in `.gitignore`) and out of the Docker image (`.dockerignore`).
- Use HTTPS (`docker-compose.prod.yml`) for anything reachable from the internet, so `COOKIE_SECURE=1` is set.
- Go through `deploy/SERVER-HARDENING.md` before the site goes public.

## Keys and secrets

| What | Where | Made by | Needed for |
| --- | --- | --- | --- |
| `BLABOG_SECRET` | `.env` on the server (mode 600), copy in your password manager | `deploy/make-env.sh` (`openssl rand -hex 32`) | storing and checking login codes |
| Code key | `data/code-key.json` (mode 600), inside the encrypted backups | the app, `secrets.token_bytes(32)`, at the first admin login and at every "Ny nøgle" | storing and checking login codes |
| Session tokens | browser cookie; only a SHA-256 of each is stored | the app, `secrets.token_urlsafe(32)` | staying logged in (30 days) |
| Login codes | handed out on paper / Teams; only a keyed hash is stored | the app, `secrets.choice`, 8 characters (admins 16) from 32 letters/digits | logging in |
| Backup key (age) | private key offline on your own computer + a second copy | `age-keygen` | reading backups |
| TLS certificate | Caddy's volume `caddy_data` | Let's Encrypt, renewed by Caddy | HTTPS |

Login codes are stored as HMAC-SHA256 with a key derived from **both** `BLABOG_SECRET` and the code key: `HMAC(BLABOG_SECRET, "blabog-code-key:" + code key)`. A stolen database alone, or a database plus one of the two, is not enough to test codes offline.

The app refuses to start when `BLABOG_SECRET` is shorter than 32 characters or looks made up by hand (fewer than 10 different characters, or words like "changeme"/"secret"). Don't reuse it anywhere else and never paste it into a chat, ticket or note that other people can read.

### First admin login: new code key
On a new install (and after upgrading from 1.7 or older) the code key is "version 0": only `BLABOG_SECRET`. At the main admin's first login, Blåbog shows **"Første login: lav en ny nøgle"** and Redaktion stays closed (HTTP 428) until the main admin presses it. That makes a new random code key and a new 16-character admin code (shown once), and the first-admin code from the log and `data/admin-code.txt` stop working (the file is deleted).

### Changing the code key later
**Redaktion → Nøgle til login-koder → Ny nøgle** (main admin only) makes a new key at any time, for example when you think `.env` or a backup was seen by someone. Nobody needs a new code: the previous key is kept as "old", and each person's code is moved to the new key at their next login. The card shows how many people are still on the old key. When that is 0 (or when you want to cut them off), press **Glem gammel nøgle**: the old key is deleted, together with support for the unkeyed SHA-256 hashes of 1.5. Anyone still on it then needs a new code from Redaktion.

Only one old key is kept. If people are still on it, a second "Ny nøgle" asks first, because their codes would stop working.

### Lost main admin code
Reset it from a terminal on the server (prints a new 16-character code once; the old one stops working and the main admin is logged out). Output of `docker compose exec` is not stored in the container log.

```sh
docker compose -f docker-compose.prod.yml exec blabog python -c "import app; print(app.reset_main_admin())"
```

## Limits against floods and guessing
- Per address (IPv6 per /64): 300 reads and 60 writes a minute, then HTTP 429 for the rest of that minute. Set with `RATE_READ_PER_MIN` / `RATE_WRITE_PER_MIN`.
- Wrong login codes: 10 per address per 10 minutes. After 300 wrong codes from all addresses within 10 minutes, every address that sent a wrong code is stopped; addresses without one can still log in, so a flood can't lock the class out.
- Request size: 200 MB for saving a page, 64 KB for everything else (Caddy and app).
- uvicorn: at most 64 requests in progress (`--limit-concurrency`, then 503), 5 s keep-alive. Caddy: 10 s to send the headers, 16 KB of headers, idle connections closed after 2 minutes.
- Containers (`docker-compose.prod.yml`): read-only file system, no Linux capabilities (Caddy only `NET_BIND_SERVICE`), no privilege escalation, memory/process/log limits.
- Caddy answers the usual scanner paths (`/.env`, `/.git`, `/wp-admin`, `*.php`, ...) with an empty 404 and closes the connection.
- `robots.txt` and `X-Robots-Tag: noindex` keep the site out of search engines.

Failed-login addresses and the per-minute counters live only in memory (at most 10 and about 2 minutes) and are never written to disk; there is no access log.

## What is encrypted
- In transit: everything between browser and server is HTTPS (TLS by Caddy, HSTS for a year). Caddy → app traffic stays inside the server's Docker network.
- At rest: login codes (keyed hash), session tokens (hash) and backups (age). Names, texts and photos in `data/` are not encrypted on the server's disk; protect the server itself (`deploy/SERVER-HARDENING.md`) and delete everything after printing ("Slet alt").
