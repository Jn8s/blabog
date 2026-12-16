# Security

If you find a security problem, please don't open a public issue. Report it privately through GitHub: **Security → Report a vulnerability** on this repository. You'll get an answer as soon as possible.

This is a small hobby project without a bug bounty.

## Notes for people running their own copy
- Keep `data/` and `.env` out of version control (both are in `.gitignore`).
- Use HTTPS (`docker-compose.prod.yml`) for anything reachable from the internet, so `COOKIE_SECURE=1` is set.
- The first admin code is printed to the log once and stored in `data/admin-code.txt` (mode 600). The file is deleted at the main admin's first login. Right after that, use **Redaktion → Ny admin-kode** so the code in the log stops working, then recreate the container to drop the old log (`docker compose -f docker-compose.prod.yml up -d --force-recreate blabog`).
- Lost the main admin code? Reset it from a terminal on the server (prints a new code once; the old one stops working and the main admin is logged out):
  ```sh
  docker compose -f docker-compose.prod.yml exec blabog python -c "import app,sqlite3; c=app.new_code(3); d=sqlite3.connect(app.DB); d.execute(\"UPDATE students SET code_hash=? WHERE cls='admin'\", (app.h(c),)); d.execute(\"DELETE FROM sessions WHERE student_id IN (SELECT id FROM students WHERE cls='admin')\"); d.commit(); print(c)"
  ```
