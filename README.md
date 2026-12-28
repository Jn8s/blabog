# Blåbog

A small self-hosted yearbook ("blåbog") website for final-year classes. Every student and teacher has one page with four parts (about, most embarrassing moment, in ten years, quotes) and photos. Everyone who is logged in can read every page; only people an admin gives writing rights can write on a page, and nobody can edit their own page. The interface is in Danish, the legal texts (Impressum, Datenschutzerklärung) are in German with a Danish translation.

Stack: Python (FastAPI, uvicorn, Pillow), SQLite, one static HTML file, Docker.

## Run it locally

```sh
sh deploy/make-env.sh       # makes .env with a random BLABOG_SECRET (mode 600); then fill in the operator details
mkdir -p data && sudo chown 10001 data
docker compose up -d --build
docker logs blabog-web | grep "admin login code"   # first admin code, also in data/admin-code.txt
```

Open http://localhost:8080 and log in with the admin code. At this first login Blåbog makes a new random **code key** (256 bits, stored in `data/code-key.json`) and gives you a new 16-character admin code, shown once: store it in your password manager. Redaktion stays closed until that is done. The code from the log and `data/admin-code.txt` stop working (the file is deleted). The old log line stays in `docker logs` until the container is recreated (`docker compose up -d --force-recreate`), but it is useless by then. Under **Redaktion → Tilføj deltagere** paste participants as `Navn;klasse`, one per line. `examples/participants.txt` has made-up example names to try it out. Classes are set in `CLASSES` at the top of `app.py`.

## Run it on a server with HTTPS

Point a domain at the server, run `sh deploy/make-env.sh`, fill in `DOMAIN` and the operator details in `.env`, then:

```sh
docker compose -f docker-compose.prod.yml up -d --build
```

Caddy gets and renews the certificate by itself. Only ports 80 and 443 (and 22 for SSH) need to be open. `deploy/SERVER-HARDENING.md` is the checklist for the server itself (firewall, SSH, updates); `SECURITY.md` explains the keys, limits and what is encrypted.

## Before launch (TODO for the operator)

- [ ] Put your own privacy policy in `legal/datenskydd.html` (German) and `legal/databeskyttelse.html` (Danish) next to the compose file. The folder is ignored by git. The files are HTML without `<html>`/`<body>`; `{{OPERATOR_NAME}}`, `{{OPERATOR_STREET}}`, `{{OPERATOR_CITY}}`, `{{OPERATOR_EMAIL}}` and `{{SCHOOL_NAME}}` are filled in from `.env`. Without them the site only shows a contact note.
- [ ] Make `.env` with `deploy/make-env.sh` and fill in the operator details.
- [ ] Log in once as main admin to make the code key, and store the new admin code.
- [ ] Go through `deploy/SERVER-HARDENING.md`.
- [ ] Set up encrypted backups (see "Backups").

## Configuration (`.env`)

| Variable | Used for |
| --- | --- |
| `OPERATOR_NAME`, `OPERATOR_STREET`, `OPERATOR_CITY`, `OPERATOR_EMAIL` | Impressum and privacy policy |
| `SCHOOL_NAME` | "not run by the school" notice |
| `BLABOG_SECRET` | **required**: secret for storing login codes, 64 random hex characters (`deploy/make-env.sh` or `openssl rand -hex 32`); the app refuses short or hand-made ones. Keep a copy in your password manager |
| `RATE_READ_PER_MIN`, `RATE_WRITE_PER_MIN` | optional: requests per address and minute (default 300 reads, 60 writes) |
| `DOMAIN` | HTTPS setup (`docker-compose.prod.yml`) |
| `BLABOG_PORT`, `COOKIE_SECURE` | local setup (`docker-compose.yml`) |

The Impressum in `static/app.js` was written for one German school project. Have it checked before you use it for your own site. The privacy policy is not included.

## Backups

Backups are encrypted with [age](https://age-encryption.org). Both scripts refuse to run without a public key, so they never write plaintext.

- `backup.sh`: local backup of the database and photos (keeps 7 days).
- `deploy/backup-pull.sh`: pulls a backup from the server to another machine over SSH and encrypts it before writing it to disk (keeps 4).

Setup: install `age` (`apt install age` / `brew install age`). On your own computer (not the server or the backup machine) run `age-keygen -o blabog-backup-key.txt`; it prints the public key `age1…`. Set it as `BLABOG_BACKUP_AGE_RECIPIENT` for the script. Keep `blabog-backup-key.txt` offline with a second copy (e.g. a USB stick); without it the backups can't be read.

Restore:

```sh
age -d -i blabog-backup-key.txt blabog-YYYYMMDD-HHMM.tar.gz.age | tar -xz   # gives the .db file, photos/ and code-key.json
```

Stop the container, put the `.db` file as `data/blabog.db`, the photos into `data/photos/` and `code-key.json` into `data/`, `chown -R 10001 data`, and start it again with the **same `BLABOG_SECRET`** in `.env` (it is not in the backup). Login codes need both: the code key from the backup and the secret from your password manager. Without either, every participant needs a new code.

Neither script is scheduled by default; the comments at the top show a cron line. All data lives in `data/`, which is ignored by git and Docker. Old unencrypted backups (`*.tar.gz` from 1.5) are not touched; delete them by hand.

## License

MIT, see `LICENSE`. Security problems: see `SECURITY.md`.
