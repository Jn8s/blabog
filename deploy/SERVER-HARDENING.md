# Server hardening checklist (Hetzner Cloud or any small VPS)

Do this once, before the domain points at the server. Commands are for Ubuntu/Debian.

## 1. Firewall in front of the server
Use the provider's firewall (Hetzner: **Cloud Console → Firewalls**), not only `ufw` on the server: Docker writes its own iptables rules and **bypasses ufw** for published ports.

| Direction | Protocol | Port | Source |
| --- | --- | --- | --- |
| In | TCP | 22 | your own IP addresses only, if they are fixed; otherwise any (SSH keys only, see below) |
| In | TCP | 80 | any (Let's Encrypt + redirect to https) |
| In | TCP | 443 | any |
| In | UDP | 443 | any (HTTP/3) |

Everything else inbound: blocked. Hetzner filters large network floods (DDoS) for every cloud server at no extra cost; the limits in `SECURITY.md` handle the small ones that reach the app.

## 2. SSH
- Log in with an SSH key only. In `/etc/ssh/sshd_config` (or a file in `/etc/ssh/sshd_config.d/`):
  ```
  PasswordAuthentication no
  KbdInteractiveAuthentication no
  PermitRootLogin prohibit-password
  ```
  then `systemctl reload ssh`. Test a second login in a new window before you close the first one.
- `apt install fail2ban` (its default `sshd` jail is enough).
- For the weekly backup, give the backup machine its own key in `authorized_keys`, not your personal key.

## 3. Updates
- `apt install unattended-upgrades && dpkg-reconfigure -plow unattended-upgrades` (security updates every day).
- Every few weeks: `docker compose -f docker-compose.prod.yml pull && docker compose -f docker-compose.prod.yml up -d --build` for new Caddy and Python base images.

## 4. Files
- `.env` is mode 600 (`deploy/make-env.sh` does this) and owned by the user who runs Docker.
- `data/` belongs to uid 10001 (`chown -R 10001 data`); `data/code-key.json` and `data/admin-code.txt` are mode 600.
- No copies of `.env`, the database or exports in home folders, `/tmp` or chat histories. The ZIP export is unencrypted: delete it from your computer when it has gone to the print shop.

## 5. After the first start
- Log in as main admin, make the new code key, store the new admin code.
- Check from outside: `curl -sI https://<domain>/` shows `strict-transport-security`, no `server:` header; `curl -s https://<domain>/.env` gives an empty 404; `curl -sI http://<domain>/` redirects to https.
- Check the port scan from another network: only 22, 80, 443 answer (`nmap -Pn <server-ip>`).

## 6. When the yearbook is printed
"Slet alt" in Redaktion, then delete the server (Hetzner deletes its disk), the backups and the age key.
