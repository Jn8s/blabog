# Security

If you find a security problem, please don't open a public issue. Report it privately through GitHub: **Security → Report a vulnerability** on this repository. You'll get an answer as soon as possible.

This is a small hobby project without a bug bounty.

## Notes for people running their own copy
- Keep `data/` and `.env` out of version control (both are in `.gitignore`).
- Use HTTPS (`docker-compose.prod.yml`) for anything reachable from the internet, so `COOKIE_SECURE=1` is set.
- The first admin code is printed to the log once and stored in `data/admin-code.txt`. Treat it like a password.
