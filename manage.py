"""Operator commands. Run them inside the container, from a terminal on the server:

    docker compose exec blabog python manage.py admin-code          # create the main admin, or give it a new code
    docker compose exec blabog python manage.py logout-all          # end every session (everyone logs in again)
    docker compose exec blabog python manage.py clear-login-limits  # lift a login block after many wrong codes

(With the production file add `-f docker-compose.prod.yml` after `docker compose`.)

admin-code prints the code once, to your terminal only. Output of `docker compose exec` is not written to the
container log, and the code is not saved in any file. Store it in your password manager right away.
Running it again replaces the old code and logs the main admin out everywhere, so it is also the recovery
path if the code is lost or BLABOG_SECRET had to be changed.
"""
import sys

import app as blabog


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "admin-code":
        code = blabog.create_or_reset_main_admin()
        print("\nMain admin login code (shown only now, store it in your password manager):\n")
        print("    " + code + "\n")
        print("Any earlier main admin code no longer works, and its sessions have been ended.")
    elif cmd == "logout-all":
        with blabog.db() as c:
            n = c.execute("DELETE FROM sessions").rowcount
        print(f"{n} sessions ended.")
    elif cmd == "clear-login-limits":
        with blabog.db() as c:
            c.execute("DELETE FROM login_fails")
        print("Login limits cleared.")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
