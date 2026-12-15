# Blåbog

A small self-hosted yearbook ("blåbog") website for final-year classes. Every student and teacher has one page with a shared text and photos. Everyone who is logged in can read every page; only people an admin gives writing rights can write on a page, and nobody can edit their own page. The interface is in Danish, the legal texts (Impressum, Datenschutzerklärung) are in German with a Danish translation.

Stack: Python (FastAPI, uvicorn, Pillow), SQLite, one static HTML file, Docker.

## Run it locally

```sh
cp .env.example .env && chmod 600 .env   # fill in the operator details; BLABOG_SECRET=$(openssl rand -hex 32)
mkdir -p data && sudo chown 10001 data && sudo chmod 700 data
docker compose up -d --build
docker compose exec blabog python manage.py admin-code   # prints the main admin code once, to this terminal
```

Open http://localhost:8080 and log in with the admin code. The local setup is plain HTTP and only listens on this computer; set `BLABOG_BIND` in `.env` to reach it from your home network, but never expose it to the internet. Under **Redaktion → Tilføj deltagere** paste participants as `Navn;klasse`, one per line. `examples/participants.txt` has made-up example names to try it out. Classes are set in `CLASSES` at the top of `app.py`.

## Run it on a server with HTTPS

Point a domain at the server, set `DOMAIN` and `BLABOG_SECRET` in `.env`, then:

```sh
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec blabog python manage.py admin-code
```

Caddy gets and renews the certificate by itself. Only ports 80 and 443 (and 22 for SSH) need to be open. Read `SECURITY.md` before going live: it covers the secret, sessions, login limits, encrypted backups and restore.

## Configuration (`.env`)

| Variable | Used for |
| --- | --- |
| `OPERATOR_NAME`, `OPERATOR_STREET`, `OPERATOR_CITY`, `OPERATOR_EMAIL` | Impressum and privacy policy |
| `SCHOOL_NAME` | "not run by the school" notice |
| `BLABOG_SECRET` | key for storing login codes (required in production, see `SECURITY.md`) |
| `DOMAIN` | HTTPS setup (`docker-compose.prod.yml`) |
| `BLABOG_BIND`, `BLABOG_PORT`, `COOKIE_SECURE` | local setup (`docker-compose.yml`) |

The legal texts in `static/index.html` were written for one German school project. Have them checked before you use them for your own site.

## Backups

Backups are encrypted with [age](https://age-encryption.org) on the server; the private key stays offline.

- `deploy/backup-export.sh`: writes one encrypted backup (database + photos) to stdout; runs on the server.
- `backup.sh`: local encrypted backup on the server (keeps 7 days).
- `deploy/backup-pull.sh`: pulls an encrypted backup to another machine over SSH with a restricted user (keeps 4).

None is scheduled by default; the comments at the top show a cron line. Setup and restore: `SECURITY.md`. All data lives in `data/`, which is ignored by git and Docker.

## License

MIT, see `LICENSE`. Security problems: see `SECURITY.md`.
