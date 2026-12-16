# Blåbog

A small self-hosted yearbook ("blåbog") website for final-year classes. Every student and teacher has one page with a shared text and photos. Everyone who is logged in can read every page; only people an admin gives writing rights can write on a page, and nobody can edit their own page. The interface is in Danish, the legal texts (Impressum, Datenschutzerklärung) are in German with a Danish translation.

Stack: Python (FastAPI, uvicorn, Pillow), SQLite, one static HTML file, Docker.

## Run it locally

```sh
cp .env.example .env        # fill in the operator details and BLABOG_SECRET=$(openssl rand -hex 32)
mkdir -p data && sudo chown 10001 data
docker compose up -d --build
docker logs blabog-web | grep "admin login code"   # first admin code, also in data/admin-code.txt
```

Open http://localhost:8080 and log in with the admin code. `data/admin-code.txt` is deleted at that first login. Then press **Redaktion → Ny admin-kode** right away: it gives you a new 12-character code (shown once, store it in your password manager) and the code from the log stops working. The old log line stays in `docker logs` until the container is recreated (`docker compose up -d --force-recreate`), but it is useless by then. Under **Redaktion → Tilføj deltagere** paste participants as `Navn;klasse`, one per line. `examples/participants.txt` has made-up example names to try it out. Classes are set in `CLASSES` at the top of `app.py`.

## Run it on a server with HTTPS

Point a domain at the server, set `DOMAIN` in `.env`, then:

```sh
docker compose -f docker-compose.prod.yml up -d --build
```

Caddy gets and renews the certificate by itself. Only ports 80 and 443 need to be open.

## Before launch (TODO for the operator)

- [ ] Fill in the print shop in the privacy policy, section 5, in **both** languages (`static/index.html`, search for `Name der Druckerei, Ort`). Until then it shows as a yellow placeholder.
- [ ] Set `BLABOG_SECRET` and the operator details in `.env`.
- [ ] Set up encrypted backups (see "Backups").

## Configuration (`.env`)

| Variable | Used for |
| --- | --- |
| `OPERATOR_NAME`, `OPERATOR_STREET`, `OPERATOR_CITY`, `OPERATOR_EMAIL` | Impressum and privacy policy |
| `SCHOOL_NAME` | "not run by the school" notice |
| `BLABOG_SECRET` | **required**: key for storing login codes (`openssl rand -hex 32`); keep a copy in your password manager |
| `DOMAIN` | HTTPS setup (`docker-compose.prod.yml`) |
| `BLABOG_PORT`, `COOKIE_SECURE` | local setup (`docker-compose.yml`) |

The legal texts in `static/index.html` were written for one German school project. Have them checked before you use them for your own site.

## Backups

Backups are encrypted with [age](https://age-encryption.org). Both scripts refuse to run without a public key, so they never write plaintext.

- `backup.sh`: local backup of the database and photos (keeps 7 days).
- `deploy/backup-pull.sh`: pulls a backup from the server to another machine over SSH and encrypts it before writing it to disk (keeps 4).

Setup: install `age` (`apt install age` / `brew install age`). On your own computer (not the server or the backup machine) run `age-keygen -o blabog-backup-key.txt`; it prints the public key `age1…`. Set it as `BLABOG_BACKUP_AGE_RECIPIENT` for the script. Keep `blabog-backup-key.txt` offline with a second copy (e.g. a USB stick); without it the backups can't be read.

Restore:

```sh
age -d -i blabog-backup-key.txt blabog-YYYYMMDD-HHMM.tar.gz.age | tar -xz   # gives the .db file and photos/
```

Stop the container, put the `.db` file as `data/blabog.db` and the photos into `data/photos/`, `chown -R 10001 data`, and start it again with the **same `BLABOG_SECRET`** in `.env` (it is not in the backup). Without it, every participant needs a new code.

Neither script is scheduled by default; the comments at the top show a cron line. All data lives in `data/`, which is ignored by git and Docker. Old unencrypted backups (`*.tar.gz` from 1.5) are not touched; delete them by hand.

## License

MIT, see `LICENSE`. Security problems: see `SECURITY.md`.
