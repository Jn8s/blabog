"""Blåbog: every participant has one shared page (text + photos).

Everyone logged in can read every page. Only editors the admin assigns may change a page,
nobody can edit their own page.

Storage: SQLite database + photo folder in DATA_DIR (mounted volume).
Login: one personal code per student, created by an admin. The main admin account is created and
recovered with `python manage.py admin-code` (see manage.py); its code is never logged.
Security notes for operators: SECURITY.md.
"""
import base64, csv, hashlib, hmac, html, io, ipaddress, json, os, re, secrets, sqlite3, tempfile, threading, time, zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

VERSION = "1.6"
REACTIONS = ["❤️", "😂", "🥹", "👏", "🔥", "🎓", "🙌"]
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PHOTOS = DATA / "photos"
DB = DATA / "blabog.db"
CLASSES = ["24a", "24s", "24x", "24dem"]
TEACHER = "lærer"
GROUPS = CLASSES + [TEACHER]
TMP = DATA / "tmp"  # upload spool + export files; TMPDIR points here in the container (see Dockerfile)
MAX_TEXT, MAX_PHOTOS, MAX_SIDE = 6000, 12, 2400
MAX_BYTES = 15_000_000           # one photo file
MAX_PIXELS = 50_000_000          # decoded size limit (phone cameras are 12-50 MP); checked before decoding
MAX_DIM = 12_000                 # longest side, checked before decoding
MAX_UPLOAD_BODY = 130_000_000    # one page save (text + up to 12 photos); Caddy enforces the same
MAX_JSON_BODY = 64_000           # every other request
IMAGE_SLOTS = threading.BoundedSemaphore(2)  # at most 2 photos decoded at the same time
# Sessions: absolute lifetime and idle timeout, shorter for admins. Changing admin rights ends a person's sessions.
SESSION_TTL, SESSION_IDLE = 14 * 86400, 7 * 86400
ADMIN_TTL, ADMIN_IDLE = 12 * 3600, 4 * 3600
SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
# Over HTTPS the __Host- prefix pins the cookie to this exact host (no Domain attribute, Path=/, Secure).
COOKIE = "__Host-blabog_session" if SECURE else "blabog_session"
# Failed logins: per client IP (IPv6 per /64 network), kept in the database so a restart doesn't reset them.
# Only a keyed hash of the address is stored, and only for FAIL_WINDOW seconds (the privacy policy says 10 minutes).
FAIL_WINDOW, FAIL_LIMIT = 600, 20
FAIL_ALERT = 300                 # failed logins per hour across all addresses before a warning is logged
ALPH = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# BLABOG_SECRET: login codes are stored as HMAC-SHA256 with this key, so a stolen database or backup can't be
# used to guess codes offline. Keep it in .env only (never in data/ or backups). See SECURITY.md.
SECRET = os.environ.get("BLABOG_SECRET", "").strip().encode()
if SECRET and len(SECRET) < 32:
    raise SystemExit("BLABOG_SECRET is too short: use at least 32 characters, e.g. `openssl rand -hex 32`.")

Image.MAX_IMAGE_PIXELS = MAX_PIXELS
os.umask(0o077)  # database, photos and temp files are only readable by the app user
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def now():
    return int(time.time())


def _norm(code):
    return re.sub(r"[^A-Z0-9]", "", str(code).upper()[:64]).encode()


def legacy_hash(code):
    """Hash used up to 1.5 (plain SHA-256). Still accepted at login and upgraded to h() on the next login."""
    return hashlib.sha256(_norm(code)).hexdigest()


def h(code):
    if not SECRET:
        return legacy_hash(code)
    return "v2$" + hmac.new(SECRET, _norm(code), hashlib.sha256).hexdigest()


def new_code(groups=2):
    s = "".join(secrets.choice(ALPH) for _ in range(4 * groups))
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA secure_delete=ON")  # deleted texts are overwritten in the file, not just unlinked
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    PHOTOS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    for f in TMP.iterdir():  # leftovers from an interrupted export (older than an hour)
        if f.is_file() and f.stat().st_mtime < time.time() - 3600:
            f.unlink(missing_ok=True)
    for d in (DATA, PHOTOS, TMP):
        try:
            d.chmod(0o700)
        except OSError:
            pass
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, cls TEXT NOT NULL,
          code_hash TEXT UNIQUE, admin INTEGER DEFAULT 0, created INTEGER);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, expires INTEGER);
        CREATE TABLE IF NOT EXISTS pages(student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
          text TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0, consent_photos INTEGER DEFAULT 0,
          updated INTEGER, updated_by INTEGER REFERENCES students(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS page_photos(id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
          file TEXT NOT NULL, pos INTEGER, created INTEGER, uploaded_by INTEGER REFERENCES students(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS reactions(student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
          user_id INTEGER REFERENCES students(id) ON DELETE CASCADE, emoji TEXT NOT NULL, created INTEGER,
          PRIMARY KEY(student_id, user_id, emoji));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT,
          student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, reporter_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
          reason TEXT NOT NULL, created INTEGER, resolved INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS editors(editor_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
          student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, created INTEGER, PRIMARY KEY(editor_id, student_id));
        CREATE TABLE IF NOT EXISTS access_requests(id INTEGER PRIMARY KEY AUTOINCREMENT,
          requester_id INTEGER REFERENCES students(id) ON DELETE CASCADE, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
          note TEXT NOT NULL DEFAULT '', created INTEGER, status TEXT NOT NULL DEFAULT 'open', decided INTEGER,
          decided_by INTEGER REFERENCES students(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS login_fails(key TEXT NOT NULL, ts INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS login_fails_key ON login_fails(key, ts);
        """)
        # 1.5 -> 1.6: sessions get a start time, last activity and the admin flag they were made with.
        # Old 30-day sessions are dropped, so everybody logs in once more after the update.
        cols = {r["name"] for r in c.execute("PRAGMA table_info(sessions)")}
        if "created" not in cols:
            c.execute("DELETE FROM sessions")
            for col in ("created", "seen", "admin"):
                c.execute(f"ALTER TABLE sessions ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
            for f in PHOTOS.glob("*.jpg"):  # files written before 1.6 were world-readable inside the volume
                f.chmod(0o600)
            print("*** 1.6 migration: old sessions ended, photo permissions tightened ***", flush=True)
        # v1.0 -> v1.1: the old one-message-per-author texts are dropped (v1.1 page model).
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'").fetchone():
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='photos'").fetchone():
                for p in c.execute("SELECT file FROM photos").fetchall():
                    (PHOTOS / p["file"]).unlink(missing_ok=True)
                c.execute("DROP TABLE photos")
            c.execute("DROP TABLE messages")
            print("*** v1.1 migration: old v1.0 texts and photos removed ***", flush=True)
        # The main admin is no longer created here: its code used to be printed to the container log and saved
        # in data/admin-code.txt. The operator now runs `manage.py admin-code`, which prints the code only to
        # their own terminal (see README). The same command recovers a lost admin code.
        if not c.execute("SELECT 1 FROM students WHERE cls='admin'").fetchone():
            print("*** No main admin yet. Create it with: "
                  "docker compose exec blabog python manage.py admin-code ***", flush=True)
    if ADMIN_FILE.exists():  # left over from 1.5 or earlier: keep it private until the admin has logged in
        try:
            ADMIN_FILE.chmod(0o600)
        except OSError:
            pass
        print("*** data/admin-code.txt (old setup) is deleted after the next main admin login ***", flush=True)
    if not SECRET:
        print("*** WARNING: BLABOG_SECRET is not set. Login codes are stored as plain SHA-256. "
              "Set it in .env for anything reachable from the internet (see SECURITY.md). ***", flush=True)


def create_or_reset_main_admin():
    """Used by manage.py: create the main admin or give it a new 16-character code. Ends its sessions."""
    code = new_code(4)
    with db() as c:
        r = c.execute("SELECT id FROM students WHERE cls='admin'").fetchone()
        if r:
            c.execute("UPDATE students SET code_hash=?, admin=1 WHERE id=?", (h(code), r["id"]))
            c.execute("DELETE FROM sessions WHERE student_id=?", (r["id"],))
        else:
            c.execute("INSERT INTO students(name,cls,code_hash,admin,created) VALUES(?,?,?,1,?)",
                      ("Admin", "admin", h(code), now()))
    ADMIN_FILE.unlink(missing_ok=True)
    return code


ADMIN_FILE = DATA / "admin-code.txt"
init()

# ---------- settings / edit deadline ----------
def setting(c, key, default=""):
    r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def lock_state(c):
    """Pages are read-only for non-admins when locked by hand or after the deadline."""
    manual = setting(c, "locked", "0") == "1"
    at = int(setting(c, "lock_at", "0") or 0)
    return {"locked": manual or (at > 0 and now() >= at), "manual": manual, "lock_at": at}


# ---------- auth ----------
def _tok(t):
    return hashlib.sha256(t.encode()).hexdigest()


def user(req: Request, admin=False):
    t = req.cookies.get(COOKIE)
    if not t:
        raise HTTPException(401, "Log ind først.")
    tok, t_now = _tok(t), now()
    with db() as c:
        r = c.execute("""SELECT s.*, x.created s_created, x.seen s_seen, x.admin s_admin FROM sessions x
            JOIN students s ON s.id=x.student_id WHERE x.token=?""", (tok,)).fetchone()
        if r:
            ttl, idle = (ADMIN_TTL, ADMIN_IDLE) if r["admin"] else (SESSION_TTL, SESSION_IDLE)
            # a session also ends when the person's admin rights changed after it was created
            if (t_now > r["s_created"] + ttl or t_now > r["s_seen"] + idle or bool(r["s_admin"]) != bool(r["admin"])):
                c.execute("DELETE FROM sessions WHERE token=?", (tok,))
                r = None
            elif t_now - r["s_seen"] > 300:
                c.execute("UPDATE sessions SET seen=? WHERE token=?", (t_now, tok))
    if not r:
        raise HTTPException(401, "Log ind igen.")
    if admin and not r["admin"]:
        raise HTTPException(403, "Kun for redaktionen.")
    return {k: r[k] for k in r.keys() if not k.startswith("s_")}


def client_key(req: Request):
    """Keyed hash of the client address for login throttling. IPv6 is grouped per /64 (one household or
    server usually owns a whole /64). uvicorn only takes the address from X-Forwarded-For when the request
    comes from a trusted proxy (--forwarded-allow-ips), so clients can't pick their own key."""
    ip = req.client.host if req.client else "?"
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6 and a.ipv4_mapped:
            ip = str(a.ipv4_mapped)
        elif a.version == 6:
            ip = str(ipaddress.ip_network(f"{a}/64", strict=False))
    except ValueError:
        pass
    return hmac.new(SECRET or b"blabog-login-throttle", ip.encode(), hashlib.sha256).hexdigest()[:32]


_last_alert = [0]


@app.post("/api/login")
async def login(req: Request, resp: Response):
    key, t_now = client_key(req), now()
    with db() as c:
        c.execute("DELETE FROM login_fails WHERE ts<=?", (t_now - FAIL_WINDOW,))
        if c.execute("SELECT COUNT(*) FROM login_fails WHERE key=?", (key,)).fetchone()[0] >= FAIL_LIMIT:
            raise HTTPException(429, "For mange forsøg. Vent 10 minutter.")
    try:
        body = await req.json()
        code = str(body.get("code", ""))[:64]
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    with db() as c:
        r = c.execute("SELECT id,cls,admin,code_hash FROM students WHERE code_hash IN (?,?)",
                      (h(code), legacy_hash(code))).fetchone()
        if not r:
            c.execute("INSERT INTO login_fails VALUES(?,?)", (key, t_now))
            total = c.execute("SELECT COUNT(*) FROM login_fails").fetchone()[0]
            if total >= FAIL_ALERT * FAIL_WINDOW // 3600 and t_now - _last_alert[0] > 600:
                _last_alert[0] = t_now
                print(f"*** WARNING: {total} failed logins in the last {FAIL_WINDOW // 60} minutes "
                      "(possible code guessing from many addresses) ***", flush=True)
            raise HTTPException(401, "Koden er forkert.")
        if r["code_hash"] != h(code):  # 1.5 hash -> keyed hash, no new code needed
            c.execute("UPDATE students SET code_hash=? WHERE id=?", (h(code), r["id"]))
        tok = secrets.token_urlsafe(32)
        ttl = ADMIN_TTL if r["admin"] else SESSION_TTL
        c.execute("DELETE FROM sessions WHERE expires<?", (t_now,))
        c.execute("INSERT INTO sessions(token,student_id,expires,created,seen,admin) VALUES(?,?,?,?,?,?)",
                  (_tok(tok), r["id"], t_now + ttl, t_now, t_now, 1 if r["admin"] else 0))
    if r["cls"] == "admin":
        ADMIN_FILE.unlink(missing_ok=True)  # old bootstrap file: no longer needed once the admin got in
    resp.set_cookie(COOKIE, tok, max_age=ttl, path="/", httponly=True, samesite="strict", secure=SECURE)
    return {"ok": True}


@app.post("/api/logout")
def logout(req: Request, resp: Response):
    t = req.cookies.get(COOKIE)
    if t:
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (_tok(t),))
    resp.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict", secure=SECURE)
    return {"ok": True}


@app.get("/api/me")
def me(req: Request):
    u = user(req)
    with db() as c:
        ids = [r[0] for r in c.execute("SELECT student_id FROM editors WHERE editor_id=?", (u["id"],))]
        lock = lock_state(c)
        inbox = inbox_counts(c, u)
    return {"id": u["id"], "name": u["name"], "cls": u["cls"], "admin": bool(u["admin"]), "can_edit": ids,
            "version": VERSION, "lock": lock, "inbox": inbox}


# ---------- inbox ----------
def inbox_counts(c, u):
    """Badge numbers: answers to your own requests you haven't seen yet, plus open work for admins."""
    seen = int(setting(c, f"inbox_seen_{u['id']}", "0") or 0)
    new = c.execute("SELECT COUNT(*) FROM access_requests WHERE requester_id=? AND status!='open' AND decided>?",
                    (u["id"], seen)).fetchone()[0]
    d = {"new": new, "requests": 0, "reports": 0}
    if u["admin"]:
        d["requests"] = c.execute("SELECT COUNT(*) FROM access_requests WHERE status='open'").fetchone()[0]
        d["reports"] = c.execute("SELECT COUNT(*) FROM reports WHERE resolved=0").fetchone()[0]
    d["badge"] = d["new"] + d["requests"] + d["reports"]
    return d


@app.get("/api/inbox")
def inbox(req: Request):
    u = user(req)
    with db() as c:
        seen = int(setting(c, f"inbox_seen_{u['id']}", "0") or 0)
        rows = [dict(r) for r in c.execute("""SELECT a.id,a.student_id,s.name student,s.cls,a.status,a.created,a.decided
            FROM access_requests a JOIN students s ON s.id=a.student_id WHERE a.requester_id=? ORDER BY a.id DESC LIMIT 50""",
            (u["id"],))]
        for r in rows:
            r["new"] = r["status"] != "open" and (r["decided"] or 0) > seen
        return {"requests": rows, "counts": inbox_counts(c, u)}


@app.post("/api/inbox/seen")
def inbox_seen(req: Request):
    u = user(req)
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (f"inbox_seen_{u['id']}", str(now())))
        return inbox_counts(c, u)


@app.get("/api/students")
def students(req: Request):
    user(req)
    with db() as c:
        rows = c.execute("""SELECT s.id,s.name,s.cls,LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos
            FROM students s LEFT JOIN pages p ON p.student_id=s.id WHERE s.cls!='admin'""").fetchall()
    return [dict(r) for r in rows]


# ---------- pages ----------
def can_edit(c, u, sid, ignore_lock=False):
    if u["id"] == sid:  # nobody edits their own page, admins included
        return False
    if u["admin"]:
        return True
    if not ignore_lock and lock_state(c)["locked"]:
        return False
    return bool(c.execute("SELECT 1 FROM editors WHERE editor_id=? AND student_id=?", (u["id"], sid)).fetchone())


def page_dict(c, u, sid):
    s = c.execute("SELECT id,name,cls FROM students WHERE id=? AND cls!='admin'", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "Ikke fundet.")
    p = c.execute("""SELECT p.*, b.name updated_by_name FROM pages p LEFT JOIN students b ON b.id=p.updated_by
        WHERE p.student_id=?""", (sid,)).fetchone()
    edit = can_edit(c, u, sid)
    d = {"student": dict(s), "text": p["text"] if p else "", "version": p["version"] if p else 0,
         "updated": p["updated"] if p else None,
         "photos": [r["id"] for r in c.execute("SELECT id FROM page_photos WHERE student_id=? ORDER BY pos", (sid,))],
         "can_edit": edit, "own": u["id"] == sid,
         "locked_out": (not edit) and can_edit(c, u, sid, ignore_lock=True),
         "request": None if edit else request_state(c, u, sid),
         "reactions": reaction_list(c, u, sid)}
    if edit:  # who writes on a page is only shown to its editors and the admins
        d["updated_by"] = p["updated_by_name"] if p else None
        d["editors"] = [r["name"] for r in c.execute(
            "SELECT s.name FROM editors e JOIN students s ON s.id=e.editor_id WHERE e.student_id=? ORDER BY s.name", (sid,))]
    return d


@app.get("/api/pages/{sid}")
def get_page(sid: int, req: Request):
    u = user(req)
    with db() as c:
        return page_dict(c, u, sid)


def reaction_list(c, u, sid):
    out = []
    for e in REACTIONS:
        rows = c.execute("""SELECT r.user_id, COALESCE(s.name,'?') name FROM reactions r JOIN students s ON s.id=r.user_id
            WHERE r.student_id=? AND r.emoji=? ORDER BY r.created""", (sid, e)).fetchall()
        if rows:
            out.append({"emoji": e, "count": len(rows), "mine": any(r["user_id"] == u["id"] for r in rows),
                        "names": [r["name"] for r in rows]})
    return out


@app.post("/api/pages/{sid}/react")
async def react(sid: int, req: Request):
    u = user(req)
    emoji = str((await req.json()).get("emoji", ""))
    if emoji not in REACTIONS:
        raise HTTPException(400, "Ukendt reaktion.")
    with db() as c:
        page_dict(c, u, sid)  # 404 for unknown pages
        if c.execute("DELETE FROM reactions WHERE student_id=? AND user_id=? AND emoji=?", (sid, u["id"], emoji)).rowcount == 0:
            c.execute("INSERT INTO reactions VALUES(?,?,?,?)", (sid, u["id"], emoji, now()))
        return {"reactions": reaction_list(c, u, sid), "choices": REACTIONS}


def request_state(c, u, sid):
    """Latest write-access request by this user for this page: None, 'open' or 'rejected'."""
    r = c.execute("SELECT status FROM access_requests WHERE requester_id=? AND student_id=? ORDER BY id DESC LIMIT 1",
                  (u["id"], sid)).fetchone()
    return r["status"] if r and r["status"] in ("open", "rejected") else None


@app.post("/api/pages/{sid}/request-access")
async def request_access(sid: int, req: Request):
    u = user(req)
    note = str((await req.json()).get("note", "")).strip()
    if len(note) > 300:
        raise HTTPException(400, "Højst 300 tegn.")
    with db() as c:
        page_dict(c, u, sid)  # 404 for unknown pages
        if u["id"] == sid:
            raise HTTPException(400, "Du kan ikke skrive på din egen side.")
        if can_edit(c, u, sid, ignore_lock=True):
            raise HTTPException(400, "Du må allerede skrive på denne side.")
        if lock_state(c)["locked"]:
            raise HTTPException(400, "Siderne er låst, fordi blåbogen skal trykkes.")
        if request_state(c, u, sid) == "open":
            raise HTTPException(400, "Du har allerede spurgt. Udvalget kigger på det.")
        if c.execute("SELECT COUNT(*) FROM access_requests WHERE requester_id=? AND status='open'", (u["id"],)).fetchone()[0] >= 30:
            raise HTTPException(400, "Du har mange åbne anmodninger. Vent, til udvalget har svaret.")
        c.execute("INSERT INTO access_requests(requester_id,student_id,note,created) VALUES(?,?,?,?)", (u["id"], sid, note, now()))
    return {"ok": True, "request": "open"}


@app.post("/api/pages/{sid}/report")
async def report_page(sid: int, req: Request):
    u = user(req)
    reason = str((await req.json()).get("reason", "")).strip()
    if len(reason) < 5:
        raise HTTPException(400, "Skriv kort, hvad der er galt (mindst 5 tegn).")
    if len(reason) > 500:
        raise HTTPException(400, "Højst 500 tegn.")
    with db() as c:
        page_dict(c, u, sid)
        if c.execute("SELECT 1 FROM reports WHERE student_id=? AND reporter_id=? AND resolved=0", (sid, u["id"])).fetchone():
            raise HTTPException(400, "Du har allerede meldt denne side. Udvalget kigger på det.")
        c.execute("INSERT INTO reports(student_id,reporter_id,reason,created) VALUES(?,?,?,?)", (sid, u["id"], reason, now()))
    return {"ok": True}


def save_photo(f: UploadFile) -> str:
    """Check and re-encode one uploaded photo. Runs in a worker thread (never on the event loop), and at most
    two run at the same time, so large photos can't stall the site or use up the memory."""
    src = f.file
    src.seek(0, 2)
    size = src.tell()
    src.seek(0)
    if size > MAX_BYTES:
        raise HTTPException(400, "Et billede er større end 15 MB.")
    with IMAGE_SLOTS:
        try:
            # only these decoders are allowed to look at the file at all
            im = Image.open(src, formats=["JPEG", "MPO", "PNG", "WEBP"])
            w, ht = im.size
            if w < 1 or ht < 1 or w * ht > MAX_PIXELS or max(w, ht) > MAX_DIM:
                raise HTTPException(400, "Billedet har for mange pixels (højst 50 megapixel).")
            if im.format in ("JPEG", "MPO"):  # decode JPEGs at reduced size where possible (saves memory)
                k = min(1.0, MAX_SIDE / max(w, ht))
                im.draft("RGB", (max(1, int(w * k)), max(1, int(ht * k))))
            im = ImageOps.exif_transpose(im)
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            if im.mode not in ("RGB", "L"):
                bg = Image.new("RGB", im.size, "white")
                bg.paste(im, mask=im.convert("RGBA").split()[-1])
                im = bg
            name = secrets.token_hex(16) + ".jpg"
            im.convert("RGB").save(PHOTOS / name, "JPEG", quality=88)  # re-encode drops EXIF/GPS
            return name
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(400, "Billedet kunne ikke læses. Kun JPG, PNG eller WebP.")


def drop_files(c, where, args):
    for p in c.execute(f"SELECT file FROM page_photos WHERE {where}", args).fetchall():
        (PHOTOS / p["file"]).unlink(missing_ok=True)


@app.put("/api/pages/{sid}")
async def save_page(sid: int, req: Request, text: str = Form(""), version: int = Form(...), keep: str = Form("[]"),
                    consent_photos: str = Form("0"), consent_privacy: str = Form("0"),
                    files: list[UploadFile] = File(default=[])):
    u = user(req)
    text = text.strip()
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Højst {MAX_TEXT} tegn.")
    if consent_privacy != "1":
        raise HTTPException(400, "Sæt kryds ved databeskyttelse.")
    files = [f for f in files if f.filename]
    try:
        keep_ids = [int(x) for x in json.loads(keep)]
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    with db() as c:
        page_dict(c, u, sid)  # 404 for unknown pages
        if not can_edit(c, u, sid):
            if can_edit(c, u, sid, ignore_lock=True):
                raise HTTPException(423, "Siderne er låst, fordi blåbogen skal trykkes. Skriv til udvalget, hvis noget skal rettes.")
            raise HTTPException(403, "Du har ikke ret til at skrive på denne side.")
        current = [r["id"] for r in c.execute("SELECT id FROM page_photos WHERE student_id=? ORDER BY pos", (sid,))]
    keep_ids = [i for i in keep_ids if i in current]
    if not u["admin"]:
        if set(keep_ids) != set(current):
            raise HTTPException(403, "Billeder kan kun slettes af udvalget. Skriv til udvalget, hvis et billede skal fjernes.")
        keep_ids = current  # editors can only add photos
    if len(keep_ids) + len(files) > MAX_PHOTOS:
        raise HTTPException(400, f"Højst {MAX_PHOTOS} billeder pr. side.")
    if (keep_ids or files) and consent_photos != "1":
        raise HTTPException(400, "Bekræft, at alle på billederne har sagt ja.")
    names = []
    try:
        for f in files:
            names.append(await run_in_threadpool(save_photo, f))
    except Exception:
        for n in names:
            (PHOTOS / n).unlink(missing_ok=True)
        raise
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT version FROM pages WHERE student_id=?", (sid,)).fetchone()
        if (row["version"] if row else 0) != version:
            for n in names:
                (PHOTOS / n).unlink(missing_ok=True)
            raise HTTPException(409, "Nogen har ændret siden, siden du åbnede den. Kopiér din tekst, genindlæs siden og prøv igen.")
        gone = [i for i in current if i not in keep_ids]
        if gone:
            q = ",".join("?" * len(gone))
            drop_files(c, f"id IN ({q})", gone)
            c.execute(f"DELETE FROM page_photos WHERE id IN ({q})", gone)
        for i, pid in enumerate(keep_ids):
            c.execute("UPDATE page_photos SET pos=? WHERE id=?", (i, pid))
        for i, n in enumerate(names):
            c.execute("INSERT INTO page_photos(student_id,file,pos,created,uploaded_by) VALUES(?,?,?,?,?)",
                      (sid, n, len(keep_ids) + i, now(), u["id"]))
        c.execute("""INSERT INTO pages(student_id,text,version,consent_photos,updated,updated_by) VALUES(?,?,1,?,?,?)
            ON CONFLICT(student_id) DO UPDATE SET text=excluded.text, version=pages.version+1,
            consent_photos=excluded.consent_photos, updated=excluded.updated, updated_by=excluded.updated_by""",
                  (sid, text, 1 if (keep_ids or names) else 0, now(), u["id"]))
        return page_dict(c, u, sid)


@app.get("/api/photos/{pid}")
def photo(pid: int, req: Request):
    user(req)  # every logged-in participant may see every page
    with db() as c:
        p = c.execute("SELECT file FROM page_photos WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "Ikke fundet.")
    return FileResponse(PHOTOS / p["file"], media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---------- admin ----------
@app.get("/api/admin/overview")
def overview(req: Request):
    user(req, admin=True)
    with db() as c:
        rows = c.execute("""SELECT s.id,s.name,s.cls,LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos,
            (SELECT COUNT(*) FROM editors e WHERE e.student_id=s.id) editors, p.updated
            FROM students s LEFT JOIN pages p ON p.student_id=s.id WHERE s.cls!='admin' ORDER BY s.cls,s.name""").fetchall()
        reports = [dict(r) for r in c.execute("""SELECT r.id,r.reason,r.created,s.id student_id,s.name student,s.cls,
            COALESCE(x.name,'(slettet)') reporter FROM reports r JOIN students s ON s.id=r.student_id
            LEFT JOIN students x ON x.id=r.reporter_id WHERE r.resolved=0 ORDER BY r.created DESC""")]
        requests = [dict(r) for r in c.execute("""SELECT a.id,a.note,a.created,a.student_id,s.name student,s.cls,
            a.requester_id,x.name requester,x.cls requester_cls FROM access_requests a JOIN students s ON s.id=a.student_id
            JOIN students x ON x.id=a.requester_id WHERE a.status='open' ORDER BY a.created""")]
        lock = lock_state(c)
    rows = [dict(r) for r in rows]
    return {"empty": [r for r in rows if not r["chars"] and not r["photos"]],
            "no_writers": [r for r in rows if not r["editors"]],
            "total": len(rows), "with_text": sum(1 for r in rows if r["chars"]),
            "reports": reports, "requests": requests, "lock": lock}


@app.post("/api/admin/requests/{rid}/{action}")
def decide_request(rid: int, action: str, req: Request):
    u = user(req, admin=True)
    if action not in ("approve", "reject"):
        raise HTTPException(404, "Ikke fundet.")
    with db() as c:
        r = c.execute("SELECT * FROM access_requests WHERE id=? AND status='open'", (rid,)).fetchone()
        if not r:
            raise HTTPException(404, "Anmodningen er allerede behandlet.")
        if action == "approve":
            c.execute("INSERT OR IGNORE INTO editors(editor_id,student_id,created) VALUES(?,?,?)",
                      (r["requester_id"], r["student_id"], now()))
        c.execute("UPDATE access_requests SET status=?, decided=?, decided_by=? WHERE id=?",
                  ("approved" if action == "approve" else "rejected", now(), u["id"], rid))
    return {"ok": True}


@app.post("/api/admin/reports/{rid}/resolve")
def resolve_report(rid: int, req: Request):
    user(req, admin=True)
    with db() as c:
        c.execute("UPDATE reports SET resolved=1 WHERE id=?", (rid,))
    return {"ok": True}


@app.put("/api/admin/lock")
async def set_lock(req: Request):
    user(req, admin=True)
    body = await req.json()
    try:
        at = int(body.get("lock_at") or 0)
    except Exception:
        raise HTTPException(400, "Ugyldig dato.")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('locked',?)", ("1" if body.get("locked") else "0",))
        c.execute("INSERT OR REPLACE INTO settings VALUES('lock_at',?)", (str(max(at, 0)),))
        return lock_state(c)


@app.get("/api/admin/students")
def admin_students(req: Request):
    user(req, admin=True)
    with db() as c:
        rows = [dict(r) for r in c.execute("""SELECT s.id,s.name,s.cls,s.admin,
            LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos,
            (SELECT COUNT(*) FROM editors e WHERE e.student_id=s.id) editors
            FROM students s LEFT JOIN pages p ON p.student_id=s.id ORDER BY s.cls,s.name""")]
        perms = {}
        for r in c.execute("SELECT editor_id, student_id FROM editors"):
            perms.setdefault(r[0], []).append(r[1])
    for r in rows:
        r["can_edit"] = perms.get(r["id"], [])
    return rows


@app.put("/api/admin/students/{sid}/permissions")
async def set_permissions(sid: int, req: Request):
    u = user(req, admin=True)
    body = await req.json()
    try:
        ids = {int(x) for x in body.get("can_edit", [])}
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    ids.discard(sid)  # nobody edits their own page
    with db() as c:
        if not c.execute("SELECT 1 FROM students WHERE id=? AND cls!='admin'", (sid,)).fetchone():
            raise HTTPException(404, "Ikke fundet.")
        valid = {r[0] for r in c.execute("SELECT id FROM students WHERE cls!='admin'")}
        c.execute("DELETE FROM editors WHERE editor_id=?", (sid,))
        for t in sorted(ids & valid):
            c.execute("INSERT INTO editors(editor_id,student_id,created) VALUES(?,?,?)", (sid, t, now()))
        # rights given by hand also answer open requests for those pages
        c.execute("""UPDATE access_requests SET status='approved', decided=?, decided_by=? WHERE requester_id=? AND status='open'
            AND student_id IN (SELECT student_id FROM editors WHERE editor_id=?)""", (now(), u["id"], sid, sid))
    return {"ok": True, "can_edit": sorted(ids & valid)}


@app.put("/api/admin/students/{sid}/admin")
async def set_admin(sid: int, req: Request):
    u = user(req, admin=True)
    make = bool((await req.json()).get("admin"))
    with db() as c:
        r = c.execute("SELECT cls FROM students WHERE id=?", (sid,)).fetchone()
        if not r:
            raise HTTPException(404, "Ikke fundet.")
        if r["cls"] == "admin":
            raise HTTPException(400, "Hovedadministratoren kan ikke ændres.")
        if not make and sid == u["id"]:
            raise HTTPException(400, "Du kan ikke fjerne dine egne admin-rettigheder.")
        c.execute("UPDATE students SET admin=? WHERE id=?", (1 if make else 0, sid))
        # promoted: log in again to get a (shorter) admin session; demoted: lose admin access right away
        c.execute("DELETE FROM sessions WHERE student_id=?", (sid,))
    return {"ok": True, "admin": make}


@app.post("/api/admin/logout-all")
def logout_all(req: Request):
    """Emergency button: end every session except the one of the admin who presses it."""
    u = user(req, admin=True)
    tok = _tok(req.cookies.get(COOKIE, ""))
    with db() as c:
        n = c.execute("DELETE FROM sessions WHERE token!=?", (tok,)).rowcount
    print(f"*** admin {u['id']} ended all other sessions ({n}) ***", flush=True)
    return {"ok": True, "ended": n}


@app.post("/api/admin/students")
async def add_students(req: Request):
    user(req, admin=True)
    body = await req.json()
    out, errors = [], []
    with db() as c:
        for line in str(body.get("lines", "")).splitlines():
            if not line.strip():
                continue
            parts = re.split(r"[;,\t]", line, maxsplit=1)
            name, cls = (parts[0].strip(), parts[1].strip().lower()) if len(parts) == 2 else (line.strip(), "")
            if cls in ("laerer", "lehrer", "teacher", "lærere", "laerere"):
                cls = TEACHER
            if cls not in GROUPS or not name or len(name) > 80:
                errors.append(line.strip())
                continue
            code = new_code()
            cur = c.execute("INSERT INTO students(name,cls,code_hash,created) VALUES(?,?,?,?)", (name, cls, h(code), now()))
            out.append({"id": cur.lastrowid, "name": name, "cls": cls, "code": code})
    return {"created": out, "errors": errors}


@app.post("/api/admin/students/{sid}/reset")
def reset_code(sid: int, req: Request):
    user(req, admin=True)
    code = new_code()
    with db() as c:
        r = c.execute("SELECT name,cls FROM students WHERE id=?", (sid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        c.execute("UPDATE students SET code_hash=? WHERE id=?", (h(code), sid))
        c.execute("DELETE FROM sessions WHERE student_id=?", (sid,))
    return {"name": r["name"], "cls": r["cls"], "code": code}


@app.delete("/api/admin/students/{sid}")
def delete_student(sid: int, req: Request):
    u = user(req, admin=True)
    if sid == u["id"]:
        raise HTTPException(400, "Du kan ikke slette dig selv.")
    with db() as c:
        r = c.execute("SELECT cls FROM students WHERE id=?", (sid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        drop_files(c, "student_id=?", (sid,))
        c.execute("DELETE FROM students WHERE id=?", (sid,))
        c.execute("DELETE FROM settings WHERE key=?", (f"inbox_seen_{sid}",))
    return {"ok": True}


@app.get("/api/admin/export")
def export(req: Request):
    """Print export: names, classes, texts and photos. Written to a temporary file (not built in memory),
    streamed to the admin and deleted right after."""
    user(req, admin=True)
    fd, tmp = tempfile.mkstemp(prefix="export-", suffix=".zip", dir=TMP)
    os.close(fd)
    try:
        with db() as c, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            sheet = io.StringIO()
            w = csv.writer(sheet, delimiter=";")
            w.writerow(["navn", "klasse", "tekst", "billeder", "skrevet_af", "sidst_rettet"])
            rows = c.execute("""SELECT s.id,s.name,s.cls,p.text,p.updated FROM students s JOIN pages p ON p.student_id=s.id
                WHERE s.cls!='admin' ORDER BY s.cls,s.name""").fetchall()
            for r in rows:
                safe = re.sub(r"[^\w -]", "", r["name"]).strip() or f"elev-{r['id']}"
                folder = f"{r['cls']}/{safe}-{r['id']}"
                files = []
                for i, p in enumerate(c.execute("SELECT file FROM page_photos WHERE student_id=? ORDER BY pos", (r["id"],)), 1):
                    arc = f"{folder}/billede-{i}.jpg"
                    z.write(PHOTOS / p["file"], arc, compress_type=zipfile.ZIP_STORED)  # JPEGs don't compress
                    files.append(arc)
                eds = ", ".join(x[0] for x in c.execute(
                    "SELECT s.name FROM editors e JOIN students s ON s.id=e.editor_id WHERE e.student_id=? ORDER BY s.name", (r["id"],)))
                z.writestr(f"{folder}/tekst.txt", f"{r['name']} ({r['cls']})\n\n{r['text']}\n")
                w.writerow([r["name"], r["cls"], r["text"], " ".join(files), eds,
                            time.strftime("%Y-%m-%d %H:%M", time.localtime(r["updated"])) if r["updated"] else ""])
            z.writestr("oversigt.csv", "\ufeff" + sheet.getvalue())
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise
    return FileResponse(tmp, media_type="application/zip", filename=f"blabog-export-{time.strftime('%Y%m%d')}.zip",
                        headers={"Cache-Control": "no-store"}, background=BackgroundTask(Path(tmp).unlink, missing_ok=True))


@app.post("/api/admin/wipe")
async def wipe(req: Request):
    user(req, admin=True)
    if (await req.json()).get("confirm") != "SLET ALT":
        raise HTTPException(400, 'Skriv "SLET ALT" for at bekræfte.')
    with db() as c:
        c.execute("DELETE FROM page_photos")
        c.execute("DELETE FROM pages")
        c.execute("DELETE FROM editors")
        c.execute("DELETE FROM reports")
        c.execute("DELETE FROM reactions")
        c.execute("DELETE FROM access_requests")
        c.execute("DELETE FROM settings WHERE key LIKE 'inbox_seen_%'")
        c.execute("DELETE FROM sessions WHERE student_id IN (SELECT id FROM students WHERE cls!='admin')")
        c.execute("DELETE FROM students WHERE cls!='admin'")  # promoted committee members too
    for p in PHOTOS.glob("*.jpg"):
        p.unlink()
    return {"ok": True}


# Operator and school details for the Impressum and privacy texts. Set them in .env (see .env.example);
# the repository only holds placeholders.
SITE = {
    "OPERATOR_NAME": (os.environ.get("OPERATOR_NAME") or "Max Mustermann"),
    "OPERATOR_STREET": (os.environ.get("OPERATOR_STREET") or "Musterstraße 1"),
    "OPERATOR_CITY": (os.environ.get("OPERATOR_CITY") or "12345 Musterstadt"),
    "OPERATOR_EMAIL": (os.environ.get("OPERATOR_EMAIL") or "blabog@example.org"),
    "SCHOOL_NAME": (os.environ.get("SCHOOL_NAME") or "Musterschule"),
}
_INDEX = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8").replace("\r\n", "\n")
for _k, _v in SITE.items():
    _INDEX = _INDEX.replace("{{" + _k + "}}", html.escape(_v))
# The page has one inline <script>. Instead of allowing every inline script ('unsafe-inline'), the CSP allows
# exactly this one by its SHA-256 hash, so injected markup can't run scripts.
_SCRIPTS = re.findall(r"<script>(.*?)</script>", _INDEX, re.S)
_SCRIPT_SRC = " ".join("'sha256-%s'" % base64.b64encode(hashlib.sha256(x.encode()).digest()).decode() for x in _SCRIPTS)
CSP = ("default-src 'self'; script-src 'self' " + _SCRIPT_SRC + "; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' blob: data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")
SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"content-security-policy", CSP.encode()),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
]


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def index():
    return HTMLResponse(_INDEX, headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")


# ---------- request guard: CSRF check, body size limits, security headers ----------
class _TooLarge(Exception):
    pass


PAGE_SAVE = re.compile(r"^/api/pages/\d+$")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def same_origin(hd: Headers):
    """Requests that change something must come from our own page: the browser says so in Sec-Fetch-Site and
    Origin, and our page adds X-Blabog: 1, which another site can't add without a CORS preflight we never allow.
    This is on top of the SameSite=Strict cookie."""
    if hd.get("x-blabog") != "1":
        return False
    if hd.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = hd.get("origin")
    if origin is not None and urlsplit(origin).netloc.lower() != hd.get("host", "").lower():
        return False
    return True


class Guard:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        path, method, hd = scope["path"], scope["method"], Headers(scope=scope)
        api = path.startswith("/api/")
        started = False

        async def send_headers(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
                headers = [(k, v) for k, v in msg.get("headers", []) if k.lower() not in dict(SECURITY_HEADERS)]
                headers += SECURITY_HEADERS
                if api and not any(k.lower() == b"cache-control" for k, _ in headers):
                    headers.append((b"cache-control", b"no-store"))  # private data stays out of caches
                msg = {**msg, "headers": headers}
            await send(msg)

        async def reply(status, detail):
            body = json.dumps({"detail": detail}).encode()
            await send_headers({"type": "http.response.start", "status": status,
                                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        if api and method not in SAFE_METHODS and not same_origin(hd):
            return await reply(403, "Anmodningen blev afvist. Genindlæs siden og prøv igen.")
        limit = MAX_UPLOAD_BODY if method == "PUT" and PAGE_SAVE.match(path) else MAX_JSON_BODY
        too_big = "Det er for meget på én gang. Gem med færre eller mindre billeder ad gangen."
        cl = hd.get("content-length")
        if cl is not None and (not cl.isdigit() or int(cl) > limit):
            return await reply(413, too_big)
        seen = 0

        async def limited_receive():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _TooLarge()
            return msg

        try:
            await self.inner(scope, limited_receive, send_headers)
        except _TooLarge:
            if not started:
                await reply(413, too_big)


app = Guard(app)

