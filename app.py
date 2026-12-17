"""Blåbog: every participant has one shared page (text + photos).

Everyone logged in can read every page. Only editors the admin assigns may change a page,
nobody can edit their own page.

Storage: SQLite database + photo folder in DATA_DIR (mounted volume).
Login: one personal code per student, created by an admin.
"""
import csv, hashlib, hmac, html, io, ipaddress, json, os, re, secrets, sqlite3, threading, time, uuid, warnings, zipfile
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, UploadFile as StarletteUploadFile

VERSION = "1.7"
REACTIONS = ["❤️", "😂", "🥹", "👏", "🔥", "🎓", "🙌"]
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PHOTOS = DATA / "photos"
DB = DATA / "blabog.db"
CLASSES = ["24a", "24s", "24x", "24dem"]
TEACHER = "lærer"
GROUPS = CLASSES + [TEACHER]
MAX_TEXT, MAX_PHOTOS, MAX_BYTES, MAX_SIDE = 6000, 12, 15_000_000, 2400
MAX_PAGE_BODY = 200_000_000  # PUT /api/pages/{id}: text + 12 photos of 15 MB (same limit as in deploy/Caddyfile)
MAX_BODY = 65_536            # every other request (small JSON)
SESSION_DAYS = 30
COOKIE = "blabog_session"
SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
ALPH = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

Image.MAX_IMAGE_PIXELS = 60_000_000
# Pillow only warns between MAX_IMAGE_PIXELS and twice that; make it an error so a 60-120 MP image is refused
# before it is decoded (it would need hundreds of MB of memory).
warnings.simplefilter("error", Image.DecompressionBombWarning)
IMAGE_SLOTS = threading.BoundedSemaphore(2)  # at most two photos are decoded at the same time
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def now():
    return int(time.time())


# BLABOG_SECRET: login codes are stored as HMAC-SHA256 with this key. It lives in .env, not in data/, so a
# leaked database or backup alone can't be used to guess the codes offline.
SECRET = os.environ.get("BLABOG_SECRET", "").strip()
if len(SECRET) < 32:
    print("*** BLABOG_SECRET is missing or shorter than 32 characters. Blåbog will not start without it. ***\n"
          "*** Generate one with:  openssl rand -hex 32   and put it in .env as BLABOG_SECRET=...   ***\n"
          "*** Keep a copy in your password manager: without it, existing login codes stop working.    ***",
          flush=True)
    raise SystemExit(1)


def _norm(code):
    return re.sub(r"[^A-Z0-9]", "", code.upper()).encode()


def h(code):
    return hmac.new(SECRET.encode(), _norm(code), hashlib.sha256).hexdigest()


def legacy_h(code):
    """Unsalted SHA-256 used up to 1.5. Only used to recognise old codes at login (see login())."""
    return hashlib.sha256(_norm(code)).hexdigest()


def new_uid():
    """Random public id (UUID v4) for people and photos. Links and the API only use these, never the row numbers,
    so nobody can guess other pages or photos by counting (/api/pages/1, /2, ...)."""
    return str(uuid.uuid4())


def new_code(groups=2):
    s = "".join(secrets.choice(ALPH) for _ in range(4 * groups))
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    PHOTOS.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, cls TEXT NOT NULL,
          code_hash TEXT UNIQUE, admin INTEGER DEFAULT 0, created INTEGER, uid TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, expires INTEGER);
        CREATE TABLE IF NOT EXISTS pages(student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
          text TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0, consent_photos INTEGER DEFAULT 0,
          updated INTEGER, updated_by INTEGER REFERENCES students(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS page_photos(id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE,
          file TEXT NOT NULL, pos INTEGER, created INTEGER, uploaded_by INTEGER REFERENCES students(id) ON DELETE SET NULL, uid TEXT);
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
        CREATE TABLE IF NOT EXISTS page_history(id INTEGER PRIMARY KEY AUTOINCREMENT,
          student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, version INTEGER, text TEXT NOT NULL,
          updated INTEGER, updated_by INTEGER REFERENCES students(id) ON DELETE SET NULL);
        CREATE INDEX IF NOT EXISTS page_history_page ON page_history(student_id, id);
        """)
        # v1.0 -> v1.1: the old one-message-per-author texts are dropped (v1.1 page model).
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'").fetchone():
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='photos'").fetchone():
                for p in c.execute("SELECT file FROM photos").fetchall():
                    (PHOTOS / p["file"]).unlink(missing_ok=True)
                c.execute("DROP TABLE photos")
            c.execute("DROP TABLE messages")
            print("*** v1.1 migration: old v1.0 texts and photos removed ***", flush=True)
        # 1.6 -> 1.7: random public ids. The integer ids stay as internal keys (all references use them), every
        # person and photo gets a UUID next to it. Existing rows are filled in here, so links change once but
        # logins, pages, photos and rights stay as they are.
        for t in ("students", "page_photos"):
            if "uid" not in [r["name"] for r in c.execute(f"PRAGMA table_info({t})")]:
                c.execute(f"ALTER TABLE {t} ADD COLUMN uid TEXT")
            missing = c.execute(f"SELECT id FROM {t} WHERE uid IS NULL OR uid=''").fetchall()
            for r in missing:
                c.execute(f"UPDATE {t} SET uid=? WHERE id=?", (new_uid(), r["id"]))
            if missing:
                print(f"*** 1.7 migration: random ids for {len(missing)} rows in {t} ***", flush=True)
            c.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {t}_uid ON {t}(uid)")
            # safety net for rows added by hand (sqlite3 shell, scripts): they get a random UUID v4 as well
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {t}_uid_fill AFTER INSERT ON {t} WHEN NEW.uid IS NULL OR NEW.uid=''
                BEGIN UPDATE {t} SET uid = lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' ||
                  substr(hex(randomblob(2)), 2) || '-' || substr('89ab', 1 + (abs(random()) % 4), 1) ||
                  substr(hex(randomblob(2)), 2) || '-' || hex(randomblob(6))) WHERE id = NEW.id; END""")
        if not c.execute("SELECT 1 FROM students WHERE admin=1").fetchone():
            code = new_code()
            c.execute("INSERT INTO students(name,cls,code_hash,admin,created,uid) VALUES(?,?,?,1,?,?)",
                      ("Admin", "admin", h(code), now(), new_uid()))
            ADMIN_FILE.write_text(code + "\n")
            ADMIN_FILE.chmod(0o600)
            print(f"*** First admin login code: {code} (also saved in data/admin-code.txt) ***\n"
                  "*** After the first login: Redaktion -> 'Ny admin-kode', so this code stops working. "
                  "data/admin-code.txt is deleted at that first login. ***", flush=True)


ADMIN_FILE = DATA / "admin-code.txt"
init()
if ADMIN_FILE.exists():  # from an older install: keep it private until the main admin has logged in
    try:
        ADMIN_FILE.chmod(0o600)
    except OSError:
        pass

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
# Failed logins, kept in memory only: client address -> timestamps of wrong codes. The privacy policy promises
# addresses are kept at most 10 minutes, so every login call drops everything older than FAIL_WINDOW.
FAILS = {}
FAIL_WINDOW, FAIL_LIMIT = 600, 10  # per address: 10 wrong codes per 10 minutes
FAIL_GLOBAL = 300                  # all addresses together: 300 wrong codes per 10 minutes, then 429 for everyone
FAIL_MAX_IPS = 10_000              # memory bound; the addresses with the oldest last attempt are dropped first


def prune_fails():
    cut = now() - FAIL_WINDOW
    for ip in list(FAILS):
        ts = [t for t in FAILS[ip] if t > cut]
        if ts:
            FAILS[ip] = ts
        else:
            del FAILS[ip]
    if len(FAILS) > FAIL_MAX_IPS:
        for ip in sorted(FAILS, key=lambda k: FAILS[k][-1])[:len(FAILS) - FAIL_MAX_IPS]:
            del FAILS[ip]


def client_key(req: Request):
    """Address for the login limit. IPv6 counts per /64 network, because one client usually controls a whole /64
    and could otherwise rotate addresses. uvicorn only takes the address from X-Forwarded-For when the request
    comes from a trusted proxy (--forwarded-allow-ips), so a client cannot dodge the limit with its own header."""
    ip = req.client.host if req.client else "?"
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6:
            ip = str(a.ipv4_mapped) if a.ipv4_mapped else str(ipaddress.ip_network(f"{a}/64", strict=False))
    except ValueError:
        pass
    return ip


def user(req: Request, admin=False):
    t = req.cookies.get(COOKIE)
    if not t:
        raise HTTPException(401, "Log ind først.")
    with db() as c:
        r = c.execute("SELECT s.* FROM sessions x JOIN students s ON s.id=x.student_id WHERE x.token=? AND x.expires>?",
                      (hashlib.sha256(t.encode()).hexdigest(), now())).fetchone()
    if not r:
        raise HTTPException(401, "Log ind igen.")
    if admin and not r["admin"]:
        raise HTTPException(403, "Kun for redaktionen.")
    return dict(r)


@app.post("/api/login")
async def login(req: Request, resp: Response):
    ip = client_key(req)
    prune_fails()
    f = FAILS.get(ip, [])
    if len(f) >= FAIL_LIMIT or sum(len(x) for x in FAILS.values()) >= FAIL_GLOBAL:
        raise HTTPException(429, "For mange forsøg. Vent 10 minutter.")
    body = await req.json()
    with db() as c:
        code = str(body.get("code", ""))[:64]
        r = c.execute("SELECT id,cls FROM students WHERE code_hash=?", (h(code),)).fetchone()
        if not r:
            # code from 1.5 or earlier: accept it once and store the keyed hash instead (no lockout, no manual migration)
            r = c.execute("SELECT id,cls FROM students WHERE code_hash=?", (legacy_h(code),)).fetchone()
            if r:
                c.execute("UPDATE students SET code_hash=? WHERE id=?", (h(code), r["id"]))
        if not r:
            FAILS[ip] = f + [now()]
            prune_fails()  # keeps the dict within FAIL_MAX_IPS
            raise HTTPException(401, "Koden er forkert.")
        tok = secrets.token_urlsafe(32)
        c.execute("DELETE FROM sessions WHERE expires<?", (now(),))
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(tok.encode()).hexdigest(), r["id"], now() + SESSION_DAYS * 86400))
    if r["cls"] == "admin":  # the main admin got in: the plaintext first-admin code isn't needed any more
        ADMIN_FILE.unlink(missing_ok=True)
    resp.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict", secure=SECURE)
    return {"ok": True}


@app.post("/api/logout")
def logout(req: Request, resp: Response):
    t = req.cookies.get(COOKIE)
    if t:
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (hashlib.sha256(t.encode()).hexdigest(),))
    resp.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(req: Request):
    u = user(req)
    with db() as c:
        ids = [r[0] for r in c.execute("SELECT s.uid FROM editors e JOIN students s ON s.id=e.student_id WHERE e.editor_id=?",
                                       (u["id"],))]
        lock = lock_state(c)
        inbox = inbox_counts(c, u)
    return {"id": u["uid"], "name": u["name"], "cls": u["cls"], "admin": bool(u["admin"]), "can_edit": ids,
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
        rows = [dict(r) for r in c.execute("""SELECT a.id,s.uid student_id,s.name student,s.cls,a.status,a.created,a.decided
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
        rows = c.execute("""SELECT s.uid id,s.name,s.cls,LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos
            FROM students s LEFT JOIN pages p ON p.student_id=s.id WHERE s.cls!='admin'""").fetchall()
    return [dict(r) for r in rows]


# ---------- pages ----------
def sid_of(c, uid, admins=False):
    """Internal row id for a public id from a URL or request body. 404 if there is no such person
    (the main admin has no page, so it is only found where admins=True)."""
    r = c.execute("SELECT id FROM students WHERE uid=?" + ("" if admins else " AND cls!='admin'"), (str(uid),)).fetchone()
    if not r:
        raise HTTPException(404, "Ikke fundet.")
    return r["id"]


def can_edit(c, u, sid, ignore_lock=False):
    if u["id"] == sid:  # nobody edits their own page, admins included
        return False
    if u["admin"]:
        return True
    if not ignore_lock and lock_state(c)["locked"]:
        return False
    return bool(c.execute("SELECT 1 FROM editors WHERE editor_id=? AND student_id=?", (u["id"], sid)).fetchone())


def page_dict(c, u, sid):
    s = c.execute("SELECT uid id,name,cls FROM students WHERE id=? AND cls!='admin'", (sid,)).fetchone()
    if not s:
        raise HTTPException(404, "Ikke fundet.")
    p = c.execute("""SELECT p.*, b.name updated_by_name FROM pages p LEFT JOIN students b ON b.id=p.updated_by
        WHERE p.student_id=?""", (sid,)).fetchone()
    edit = can_edit(c, u, sid)
    d = {"student": dict(s), "text": p["text"] if p else "", "version": p["version"] if p else 0,
         "updated": p["updated"] if p else None,
         "photos": [r["uid"] for r in c.execute("SELECT uid FROM page_photos WHERE student_id=? ORDER BY pos", (sid,))],
         "can_edit": edit, "own": u["id"] == sid,
         "locked_out": (not edit) and can_edit(c, u, sid, ignore_lock=True),
         "request": None if edit else request_state(c, u, sid),
         "reactions": reaction_list(c, u, sid)}
    if edit:  # who writes on a page is only shown to its editors and the admins
        d["updated_by"] = p["updated_by_name"] if p else None
        d["editors"] = [r["name"] for r in c.execute(
            "SELECT s.name FROM editors e JOIN students s ON s.id=e.editor_id WHERE e.student_id=? ORDER BY s.name", (sid,))]
    return d


@app.get("/api/pages/{uid}")
def get_page(uid: str, req: Request):
    u = user(req)
    with db() as c:
        return page_dict(c, u, sid_of(c, uid))


def reaction_list(c, u, sid):
    out = []
    for e in REACTIONS:
        rows = c.execute("""SELECT r.user_id, COALESCE(s.name,'?') name FROM reactions r JOIN students s ON s.id=r.user_id
            WHERE r.student_id=? AND r.emoji=? ORDER BY r.created""", (sid, e)).fetchall()
        if rows:
            out.append({"emoji": e, "count": len(rows), "mine": any(r["user_id"] == u["id"] for r in rows),
                        "names": [r["name"] for r in rows]})
    return out


@app.post("/api/pages/{uid}/react")
async def react(uid: str, req: Request):
    u = user(req)
    emoji = str((await req.json()).get("emoji", ""))
    if emoji not in REACTIONS:
        raise HTTPException(400, "Ukendt reaktion.")
    with db() as c:
        sid = sid_of(c, uid)  # 404 for unknown pages
        if c.execute("DELETE FROM reactions WHERE student_id=? AND user_id=? AND emoji=?", (sid, u["id"], emoji)).rowcount == 0:
            c.execute("INSERT INTO reactions VALUES(?,?,?,?)", (sid, u["id"], emoji, now()))
        return {"reactions": reaction_list(c, u, sid), "choices": REACTIONS}


def request_state(c, u, sid):
    """Latest write-access request by this user for this page: None, 'open' or 'rejected'."""
    r = c.execute("SELECT status FROM access_requests WHERE requester_id=? AND student_id=? ORDER BY id DESC LIMIT 1",
                  (u["id"], sid)).fetchone()
    return r["status"] if r and r["status"] in ("open", "rejected") else None


@app.post("/api/pages/{uid}/request-access")
async def request_access(uid: str, req: Request):
    u = user(req)
    note = str((await req.json()).get("note", "")).strip()
    if len(note) > 300:
        raise HTTPException(400, "Højst 300 tegn.")
    with db() as c:
        sid = sid_of(c, uid)  # 404 for unknown pages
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


@app.post("/api/pages/{uid}/report")
async def report_page(uid: str, req: Request):
    u = user(req)
    reason = str((await req.json()).get("reason", "")).strip()
    if len(reason) < 5:
        raise HTTPException(400, "Skriv kort, hvad der er galt (mindst 5 tegn).")
    if len(reason) > 500:
        raise HTTPException(400, "Højst 500 tegn.")
    with db() as c:
        sid = sid_of(c, uid)
        if c.execute("SELECT 1 FROM reports WHERE student_id=? AND reporter_id=? AND resolved=0", (sid, u["id"])).fetchone():
            raise HTTPException(400, "Du har allerede meldt denne side. Udvalget kigger på det.")
        c.execute("INSERT INTO reports(student_id,reporter_id,reason,created) VALUES(?,?,?,?)", (sid, u["id"], reason, now()))
    return {"ok": True}


def save_photo(data: bytes) -> str:
    """Runs in a worker thread (see save_page), so decoding doesn't block the event loop."""
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "Et billede er større end 15 MB.")
    with IMAGE_SLOTS:
        return _save_photo(data)


def _save_photo(data: bytes) -> str:
    try:
        # formats=: only these parsers ever see the file (no PSD, TIFF, ... parsers on user input)
        im = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "MPO"])
        if im.width * im.height > Image.MAX_IMAGE_PIXELS:  # explicit, so it doesn't depend on warning filters
            raise HTTPException(400, "Billedet kunne ikke læses.")
        if im.format not in ("JPEG", "PNG", "WEBP", "MPO"):  # second line of defence
            raise HTTPException(400, "Kun JPG, PNG eller WebP.")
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
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(400, "Billedet kunne ikke læses.")
    except Exception:
        raise HTTPException(400, "Billedet kunne ikke læses.")


def drop_files(c, where, args):
    for p in c.execute(f"SELECT file FROM page_photos WHERE {where}", args).fetchall():
        (PHOTOS / p["file"]).unlink(missing_ok=True)


@app.put("/api/pages/{uid}")
async def save_page(uid: str, req: Request):
    # Login and write permission are checked BEFORE the multipart body is read, so nobody without a login
    # (or without the right to write here) can make the server receive and spool a large upload.
    u = user(req)
    with db() as c:
        sid = sid_of(c, uid)  # 404 for unknown pages
        if not can_edit(c, u, sid):
            if can_edit(c, u, sid, ignore_lock=True):
                raise HTTPException(423, "Siderne er låst, fordi blåbogen skal trykkes. Skriv til udvalget, hvis noget skal rettes.")
            raise HTTPException(403, "Du har ikke ret til at skrive på denne side.")
    try:
        form = await req.form(max_files=50, max_fields=50)  # the 12-photo rule below gives the Danish message
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    try:
        try:
            version = int(form.get("version"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Ugyldige data.")
        files = [f for f in form.getlist("files") if isinstance(f, StarletteUploadFile)]
        return await _save_page(sid, u, str(form.get("text", "")), version, str(form.get("keep", "[]")),
                                str(form.get("consent_photos", "0")), str(form.get("consent_privacy", "0")), files)
    finally:
        await form.close()


async def _save_page(sid, u, text, version, keep, consent_photos, consent_privacy, files):
    text = text.strip()
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Højst {MAX_TEXT} tegn.")
    if consent_privacy != "1":
        raise HTTPException(400, "Sæt kryds ved databeskyttelse.")
    files = [f for f in files if f.filename]
    try:
        keep_uids = [str(x) for x in json.loads(keep)]  # photos to keep, by their public id, in the new order
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    with db() as c:
        if not can_edit(c, u, sid):  # checked again: the lock or the rights may have changed during the upload
            if can_edit(c, u, sid, ignore_lock=True):
                raise HTTPException(423, "Siderne er låst, fordi blåbogen skal trykkes. Skriv til udvalget, hvis noget skal rettes.")
            raise HTTPException(403, "Du har ikke ret til at skrive på denne side.")
        rows = c.execute("SELECT id,uid FROM page_photos WHERE student_id=? ORDER BY pos", (sid,)).fetchall()
    current = [r["id"] for r in rows]
    by_uid = {r["uid"]: r["id"] for r in rows}
    keep_ids = list(dict.fromkeys(by_uid[x] for x in keep_uids if x in by_uid))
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
            names.append(await run_in_threadpool(save_photo, await f.read()))
    except HTTPException:
        for n in names:  # don't leave files of a failed save behind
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
            c.execute("INSERT INTO page_photos(student_id,file,pos,created,uploaded_by,uid) VALUES(?,?,?,?,?,?)",
                      (sid, n, len(keep_ids) + i, now(), u["id"], new_uid()))
        keep_history(c, sid)
        c.execute("""INSERT INTO pages(student_id,text,version,consent_photos,updated,updated_by) VALUES(?,?,1,?,?,?)
            ON CONFLICT(student_id) DO UPDATE SET text=excluded.text, version=pages.version+1,
            consent_photos=excluded.consent_photos, updated=excluded.updated, updated_by=excluded.updated_by""",
                  (sid, text, 1 if (keep_ids or names) else 0, now(), u["id"]))
        return page_dict(c, u, sid)


HISTORY_KEEP = 20


def keep_history(c, sid):
    """Before a page text is overwritten, keep the previous version (last HISTORY_KEEP per page), so the committee
    can undo a wiped or vandalised text. Only admins can see it; it goes with the page, the person and 'Slet alt'."""
    r = c.execute("SELECT version,text,updated,updated_by FROM pages WHERE student_id=?", (sid,)).fetchone()
    if not r:
        return
    c.execute("INSERT INTO page_history(student_id,version,text,updated,updated_by) VALUES(?,?,?,?,?)",
              (sid, r["version"], r["text"], r["updated"], r["updated_by"]))
    c.execute("""DELETE FROM page_history WHERE student_id=? AND id NOT IN
        (SELECT id FROM page_history WHERE student_id=? ORDER BY id DESC LIMIT ?)""", (sid, sid, HISTORY_KEEP))


@app.get("/api/admin/pages/{uid}/history")
def page_history(uid: str, req: Request):
    user(req, admin=True)
    with db() as c:
        sid = sid_of(c, uid)
        return [dict(r) for r in c.execute("""SELECT h.id,h.version,h.text,h.updated,COALESCE(b.name,'') updated_by
            FROM page_history h LEFT JOIN students b ON b.id=h.updated_by WHERE h.student_id=? ORDER BY h.id DESC""", (sid,))]


@app.post("/api/admin/pages/{uid}/history/{hid}/restore")
def restore_history(uid: str, hid: int, req: Request):
    u = user(req, admin=True)
    with db() as c:
        sid = sid_of(c, uid)  # 404 for unknown pages
        if not can_edit(c, u, sid):
            raise HTTPException(403, "Du har ikke ret til at skrive på denne side.")
        h_ = c.execute("SELECT text FROM page_history WHERE id=? AND student_id=?", (hid, sid)).fetchone()
        if not h_:
            raise HTTPException(404, "Ikke fundet.")
        c.execute("BEGIN IMMEDIATE")
        keep_history(c, sid)  # the text being replaced can be restored again, too
        c.execute("UPDATE pages SET text=?, version=version+1, updated=?, updated_by=? WHERE student_id=?",
                  (h_["text"], now(), u["id"], sid))
        return page_dict(c, u, sid)


@app.get("/api/photos/{uid}")
def photo(uid: str, req: Request):
    user(req)  # every logged-in participant may see every page
    with db() as c:
        p = c.execute("SELECT file FROM page_photos WHERE uid=?", (uid,)).fetchone()
    if not p:
        raise HTTPException(404, "Ikke fundet.")
    return FileResponse(PHOTOS / p["file"], media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---------- admin ----------
@app.get("/api/admin/overview")
def overview(req: Request):
    user(req, admin=True)
    with db() as c:
        rows = c.execute("""SELECT s.uid id,s.name,s.cls,LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos,
            (SELECT COUNT(*) FROM editors e WHERE e.student_id=s.id) editors, p.updated
            FROM students s LEFT JOIN pages p ON p.student_id=s.id WHERE s.cls!='admin' ORDER BY s.cls,s.name""").fetchall()
        reports = [dict(r) for r in c.execute("""SELECT r.id,r.reason,r.created,s.uid student_id,s.name student,s.cls,
            COALESCE(x.name,'(slettet)') reporter FROM reports r JOIN students s ON s.id=r.student_id
            LEFT JOIN students x ON x.id=r.reporter_id WHERE r.resolved=0 ORDER BY r.created DESC""")]
        requests = [dict(r) for r in c.execute("""SELECT a.id,a.note,a.created,s.uid student_id,s.name student,s.cls,
            x.uid requester_id,x.name requester,x.cls requester_cls FROM access_requests a JOIN students s ON s.id=a.student_id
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
        rows = [dict(r) for r in c.execute("""SELECT s.id,s.uid,s.name,s.cls,s.admin,
            LENGTH(COALESCE(p.text,'')) chars,
            (SELECT COUNT(*) FROM page_photos f WHERE f.student_id=s.id) photos,
            (SELECT COUNT(*) FROM editors e WHERE e.student_id=s.id) editors
            FROM students s LEFT JOIN pages p ON p.student_id=s.id ORDER BY s.cls,s.name""")]
        perms = {}
        for r in c.execute("SELECT e.editor_id, s.uid FROM editors e JOIN students s ON s.id=e.student_id"):
            perms.setdefault(r[0], []).append(r[1])
    for r in rows:
        r["can_edit"] = perms.get(r["id"], [])
        r["id"] = r.pop("uid")  # only the public id leaves the server
    return rows


@app.put("/api/admin/students/{uid}/permissions")
async def set_permissions(uid: str, req: Request):
    u = user(req, admin=True)
    body = await req.json()
    try:
        uids = {str(x) for x in body.get("can_edit", [])}
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    uids.discard(uid)  # nobody edits their own page
    with db() as c:
        sid = sid_of(c, uid)
        valid = {r["uid"]: r["id"] for r in c.execute("SELECT id,uid FROM students WHERE cls!='admin'")}
        c.execute("DELETE FROM editors WHERE editor_id=?", (sid,))
        for t in sorted(valid[x] for x in uids if x in valid):
            c.execute("INSERT INTO editors(editor_id,student_id,created) VALUES(?,?,?)", (sid, t, now()))
        # rights given by hand also answer open requests for those pages
        c.execute("""UPDATE access_requests SET status='approved', decided=?, decided_by=? WHERE requester_id=? AND status='open'
            AND student_id IN (SELECT student_id FROM editors WHERE editor_id=?)""", (now(), u["id"], sid, sid))
    return {"ok": True, "can_edit": sorted(uids & valid.keys())}


@app.put("/api/admin/students/{uid}/admin")
async def set_admin(uid: str, req: Request):
    u = user(req, admin=True)
    make = bool((await req.json()).get("admin"))
    with db() as c:
        r = c.execute("SELECT id,cls FROM students WHERE uid=?", (uid,)).fetchone()
        if not r:
            raise HTTPException(404, "Ikke fundet.")
        if r["cls"] == "admin":
            raise HTTPException(400, "Hovedadministratoren kan ikke ændres.")
        if not make and r["id"] == u["id"]:
            raise HTTPException(400, "Du kan ikke fjerne dine egne admin-rettigheder.")
        c.execute("UPDATE students SET admin=? WHERE id=?", (1 if make else 0, r["id"]))
    return {"ok": True, "admin": make}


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
            uid = new_uid()
            c.execute("INSERT INTO students(name,cls,code_hash,created,uid) VALUES(?,?,?,?,?)", (name, cls, h(code), now(), uid))
            out.append({"id": uid, "name": name, "cls": cls, "code": code})
    return {"created": out, "errors": errors}


@app.post("/api/admin/students/{uid}/reset")
def reset_code(uid: str, req: Request):
    user(req, admin=True)
    code = new_code()
    with db() as c:
        r = c.execute("SELECT id,name,cls FROM students WHERE uid=?", (uid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        c.execute("UPDATE students SET code_hash=? WHERE id=?", (h(code), r["id"]))
        c.execute("DELETE FROM sessions WHERE student_id=?", (r["id"],))
    return {"name": r["name"], "cls": r["cls"], "code": code}


@app.post("/api/admin/own-code")
def new_admin_code(req: Request):
    """'Ny admin-kode': the main admin gives itself a new 12-character code, shown once. The old code (the one
    printed in the log at the first start) stops working, and the main admin's other sessions end."""
    u = user(req, admin=True)
    if u["cls"] != "admin":
        raise HTTPException(403, "Kun hovedadministratoren kan gøre det.")
    code = new_code(3)
    t = hashlib.sha256(req.cookies.get(COOKIE, "").encode()).hexdigest()
    with db() as c:
        c.execute("UPDATE students SET code_hash=? WHERE id=?", (h(code), u["id"]))
        c.execute("DELETE FROM sessions WHERE student_id=? AND token!=?", (u["id"], t))
    ADMIN_FILE.unlink(missing_ok=True)
    return {"name": u["name"], "cls": u["cls"], "code": code}


@app.delete("/api/admin/students/{uid}")
def delete_student(uid: str, req: Request):
    u = user(req, admin=True)
    with db() as c:
        r = c.execute("SELECT id,cls FROM students WHERE uid=?", (uid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        sid = r["id"]
        if sid == u["id"]:
            raise HTTPException(400, "Du kan ikke slette dig selv.")
        drop_files(c, "student_id=?", (sid,))
        c.execute("DELETE FROM students WHERE id=?", (sid,))
        c.execute("DELETE FROM settings WHERE key=?", (f"inbox_seen_{sid}",))
    return {"ok": True}


@app.get("/api/admin/export")
def export(req: Request):
    user(req, admin=True)
    buf = io.BytesIO()
    with db() as c, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        sheet = io.StringIO()
        w = csv.writer(sheet, delimiter=";")
        w.writerow(["navn", "klasse", "tekst", "billeder", "skrevet_af", "sidst_rettet"])
        rows = c.execute("""SELECT s.id,s.uid,s.name,s.cls,p.text,p.updated FROM students s JOIN pages p ON p.student_id=s.id
            WHERE s.cls!='admin' ORDER BY s.cls,s.name""").fetchall()
        for r in rows:
            safe = re.sub(r"[^\w -]", "", r["name"]).strip() or "elev"
            folder = f"{r['cls']}/{safe}-{r['uid'][:8]}"
            files = []
            for i, p in enumerate(c.execute("SELECT file FROM page_photos WHERE student_id=? ORDER BY pos", (r["id"],)), 1):
                arc = f"{folder}/billede-{i}.jpg"
                z.write(PHOTOS / p["file"], arc)
                files.append(arc)
            eds = ", ".join(x[0] for x in c.execute(
                "SELECT s.name FROM editors e JOIN students s ON s.id=e.editor_id WHERE e.student_id=? ORDER BY s.name", (r["id"],)))
            z.writestr(f"{folder}/tekst.txt", f"{r['name']} ({r['cls']})\n\n{r['text']}\n")
            w.writerow([r["name"], r["cls"], r["text"], " ".join(files), eds,
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(r["updated"])) if r["updated"] else ""])
        z.writestr("oversigt.csv", "\ufeff" + sheet.getvalue())
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="blabog-export-{time.strftime("%Y%m%d")}.zip"'})


@app.post("/api/admin/wipe")
async def wipe(req: Request):
    user(req, admin=True)
    if (await req.json()).get("confirm") != "SLET ALT":
        raise HTTPException(400, 'Skriv "SLET ALT" for at bekræfte.')
    with db() as c:
        c.execute("DELETE FROM page_photos")
        c.execute("DELETE FROM page_history")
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


class BodyLimit:
    """Request body limit, also for setups without Caddy (Caddy enforces the same limits in front).
    Pure ASGI middleware, so it sees the body stream before FastAPI parses anything.

    Requests with a Content-Length over the limit get 413 right away. Requests without one (chunked
    transfer) are not refused outright, because that would be easy to get wrong for legitimate clients;
    instead their bytes are counted while streaming and reading stops with 413 as soon as the limit is
    passed. Either way the app never reads more than the limit."""
    MSG = "Det er for meget data på én gang. Gem med færre eller mindre billeder ad gangen."
    PAGE = re.compile(r"^/api/pages/[^/]+$")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = MAX_PAGE_BODY if scope["method"] == "PUT" and self.PAGE.match(scope["path"]) else MAX_BODY
        cl = Headers(scope=scope).get("content-length")
        if cl is not None and (not cl.isdigit() or int(cl) > limit):
            return await self.reply(send)
        seen = 0

        async def counted():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise HTTPException(413, self.MSG)  # turned into a 413 response by FastAPI
            return msg

        await self.app(scope, counted, send)

    async def reply(self, send):
        body = json.dumps({"detail": self.MSG}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


app.add_middleware(BodyLimit)


@app.middleware("http")
async def headers(req: Request, call_next):
    r = await call_next(req)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'"
    return r


# Operator and school details for the Impressum and privacy texts. Set them in .env (see .env.example);
# the repository only holds placeholders.
SITE = {
    "OPERATOR_NAME": (os.environ.get("OPERATOR_NAME") or "Max Mustermann"),
    "OPERATOR_STREET": (os.environ.get("OPERATOR_STREET") or "Musterstraße 1"),
    "OPERATOR_CITY": (os.environ.get("OPERATOR_CITY") or "12345 Musterstadt"),
    "OPERATOR_EMAIL": (os.environ.get("OPERATOR_EMAIL") or "blabog@example.org"),
    "SCHOOL_NAME": (os.environ.get("SCHOOL_NAME") or "Musterschule"),
}
_INDEX = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
for _k, _v in SITE.items():
    _INDEX = _INDEX.replace("{{" + _k + "}}", html.escape(_v))
# The same values for the legal texts built in static/app.js, as a JSON block that is never executed
# (so the CSP needs no 'unsafe-inline'). <, > and & are escaped so the values can't end the <script> element.
_SITE_JSON = json.dumps(SITE).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
_INDEX = _INDEX.replace("{{SITE_JSON}}", _SITE_JSON)


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def index():
    return HTMLResponse(_INDEX, headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
