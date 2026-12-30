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

VERSION = "1.14"
REACTIONS = ["❤️", "😂", "🥹", "👏", "🔥", "🎓", "🙌"]
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PHOTOS = DATA / "photos"
DB = DATA / "blabog.db"
CLASSES = ["24a", "24s", "24x", "24dem"]
TEACHER = "lærer"
GROUPS = CLASSES + [TEACHER]
MAX_TEXT, MAX_PHOTOS, MAX_BYTES, MAX_SIDE = 6000, 12, 15_000_000, 2400
# The parts of a page besides "Lidt om" (pages.text): two short texts and a list of quotes.
MAX_BLUNDER, MAX_TEN_YEARS, MAX_QUOTES, MAX_QUOTE, MAX_QUOTE_WHERE = 400, 200, 20, 200, 60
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


# BLABOG_SECRET: login codes are stored as HMAC-SHA256. It lives in .env, not in data/, so a leaked database or
# backup alone can't be used to guess the codes offline. From 1.8 the HMAC key is derived from BLABOG_SECRET AND a
# random code key in data/code-key.json that the main admin replaces at the first login ("Ny nøgle", see below).
SECRET = os.environ.get("BLABOG_SECRET", "").strip()
WEAK_SECRETS = {"changeme", "change-me", "secret", "password", "blabog", "example", "test"}


def secret_problem(s):
    """Why a BLABOG_SECRET is not good enough, or '' if it is. Generate one with: openssl rand -hex 32"""
    if len(s) < 32:
        return "is missing or shorter than 32 characters"
    if len(set(s)) < 10 or any(w in s.lower() for w in WEAK_SECRETS):
        return "looks made up by hand (too few different characters, or a placeholder word)"
    return ""


if secret_problem(SECRET) and os.environ.get("BLABOG_ALLOW_WEAK_SECRET") != "1":
    print(f"*** BLABOG_SECRET {secret_problem(SECRET)}. Blåbog will not start with it. ***\n"
          "*** Generate one with:  openssl rand -hex 32   (or run deploy/make-env.sh) and put it in .env.  ***\n"
          "*** Keep a copy in your password manager: without it, existing login codes stop working.        ***",
          flush=True)
    raise SystemExit(1)


def _norm(code):
    return re.sub(r"[^A-Z0-9]", "", code.upper()).encode()


# ---------- code key ----------
# data/code-key.json holds a random 256-bit key (secrets.token_bytes, the OS's cryptographic random generator) and a
# version number. The key that hashes login codes is HMAC(BLABOG_SECRET, code key), so it needs BOTH the .env file and
# this file. Version 0 = no code key yet (only BLABOG_SECRET, like 1.6/1.7): every install and every upgrade starts
# there, and the admin pages stay closed until the main admin has made a fresh key ("Ny nøgle").
# After a change the previous key is kept as "old": codes hashed with it still work and are moved to the new key at
# that person's next login. "Glem gammel nøgle" drops it (and the unkeyed SHA-256 of 1.5 codes) for good.
KEY_FILE = DATA / "code-key.json"


def _load_keys():
    try:
        d = json.loads(KEY_FILE.read_text())
        return {"ver": int(d["ver"]), "key": d.get("key"), "created": d.get("created"), "old": d.get("old")}
    except FileNotFoundError:
        return {"ver": 0, "key": None, "created": None, "old": None}


def _save_keys(k):
    tmp = KEY_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(k, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, KEY_FILE)  # atomic: a crash leaves the old or the new file, never half of one


DATA.mkdir(parents=True, exist_ok=True)
KEYS = _load_keys()


def _hmac_key(ver, key_hex):
    if ver == 0:
        return SECRET.encode()
    return hmac.new(SECRET.encode(), b"blabog-code-key:" + bytes.fromhex(key_hex), hashlib.sha256).digest()


def _h(code, ver, key_hex):
    return hmac.new(_hmac_key(ver, key_hex), _norm(code), hashlib.sha256).hexdigest()


def h(code):
    """Stored form of a login code under the current key."""
    return _h(code, KEYS["ver"], KEYS["key"])


def key_fingerprint(k=None):
    k = k or KEYS
    return hashlib.sha256(b"fp:" + _hmac_key(k["ver"], k["key"])).hexdigest()[:12]


def code_candidates(code):
    """(stored hash, key version) pairs a code may be stored under: current key, old key, 1.5's unkeyed SHA-256.
    The unkeyed one only while version 0 is current or still the old key."""
    out = [(h(code), KEYS["ver"])]
    old = KEYS.get("old")
    if old:
        out.append((_h(code, old["ver"], old.get("key")), old["ver"]))
    if KEYS["ver"] == 0 or (old and old["ver"] == 0):
        out.append((legacy_h(code), 0))
    return out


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
        # 1.8: which code key each login code is stored under (0 = BLABOG_SECRET only, as in 1.6/1.7)
        if "key_ver" not in [r["name"] for r in c.execute("PRAGMA table_info(students)")]:
            c.execute("ALTER TABLE students ADD COLUMN key_ver INTEGER NOT NULL DEFAULT 0")
        # 1.10: a page has four parts. The old text stays as "Lidt om". In page_history NULL means "saved before 1.10",
        # so restoring such a version leaves the newer parts alone.
        for t, kind in (("pages", "TEXT NOT NULL DEFAULT ''"), ("page_history", "TEXT")):
            have = [r["name"] for r in c.execute(f"PRAGMA table_info({t})")]
            for col in ("blunder", "ten_years", "quotes"):
                if col not in have:
                    c.execute(f"ALTER TABLE {t} ADD COLUMN {col} {kind}")
        if not c.execute("SELECT 1 FROM students WHERE admin=1").fetchone():
            code = new_code()
            c.execute("INSERT INTO students(name,cls,code_hash,admin,created,uid,key_ver) VALUES(?,?,?,1,?,?,?)",
                      ("Admin", "admin", h(code), now(), new_uid(), KEYS["ver"]))
            ADMIN_FILE.write_text(code + "\n")
            ADMIN_FILE.chmod(0o600)
            print(f"*** First admin login code: {code} (also saved in data/admin-code.txt) ***\n"
                  "*** At the first login Blåbog asks for a new code key and gives you a new admin code; this one stops "
                  "working then. data/admin-code.txt is deleted at that first login. ***", flush=True)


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
    return ip_key(req.client.host if req.client else "?")


def ip_key(ip):
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6:
            ip = str(a.ipv4_mapped) if a.ipv4_mapped else str(ipaddress.ip_network(f"{a}/64", strict=False))
    except ValueError:
        pass
    return ip


def user(req: Request, admin=False, key_setup_ok=False):
    t = req.cookies.get(COOKIE)
    if not t:
        raise HTTPException(401, "Log ind først.")
    with db() as c:
        r = c.execute("SELECT s.* FROM sessions x JOIN students s ON s.id=x.student_id WHERE x.token=? AND x.expires>?",
                      (hashlib.sha256(t.encode()).hexdigest(), now())).fetchone()
    if not r:
        raise HTTPException(401, "Log ind igen.")
    if admin and not r["admin"]:
        raise HTTPException(403, "Kun for administratorer.")
    if admin and KEYS["ver"] == 0 and not key_setup_ok:
        # fresh install or upgrade: nothing in the Dashboard works until the main admin has made a new code key
        raise HTTPException(428, "Hovedadministratoren skal først lave en ny nøgle (vises ved næste login).")
    return dict(r)


def main_admin_only(u, detail="Kun hovedadministratoren kan gøre det."):
    if u["cls"] != "admin":
        raise HTTPException(403, detail)


ADMIN_ACCOUNT = "Kun hovedadministratoren kan ændre en anden admins konto."


async def json_body(req: Request):
    """Request body as a JSON object; 400 (not 500) for anything else."""
    try:
        b = await req.json()
    except HTTPException:  # e.g. 413 from BodyLimit while the body was read
        raise
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    if not isinstance(b, dict):
        raise HTTPException(400, "Ugyldige data.")
    return b


@app.post("/api/login")
async def login(req: Request, resp: Response):
    ip = client_key(req)
    prune_fails()
    f = FAILS.get(ip, [])
    # Global limit: once 300 wrong codes came in within 10 minutes, every address that has failed in that time is
    # stopped. Addresses without a wrong code still get in, so nobody can lock the whole class out by flooding.
    if len(f) >= FAIL_LIMIT or (f and sum(len(x) for x in FAILS.values()) >= FAIL_GLOBAL):
        raise HTTPException(429, "For mange forsøg. Vent 10 minutter.")
    body = await json_body(req)
    with db() as c:
        code = str(body.get("code", ""))[:64]
        cands = code_candidates(code)
        r = c.execute(f"SELECT id,cls,code_hash FROM students WHERE code_hash IN ({','.join('?' * len(cands))})",
                      [x for x, _ in cands]).fetchone()
        if r and r["code_hash"] != cands[0][0]:
            # stored under the old key (or 1.5's unkeyed hash): move it to the current key, nobody needs a new code
            c.execute("UPDATE students SET code_hash=?, key_ver=? WHERE id=?", (cands[0][0], KEYS["ver"], r["id"]))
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
            "version": VERSION, "lock": lock, "inbox": inbox,
            "key_setup": bool(u["admin"]) and KEYS["ver"] == 0}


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


# characters on a page over all four parts (p = pages, may be NULL from a LEFT JOIN)
CHARS = """(LENGTH(COALESCE(p.text,'')) + LENGTH(COALESCE(p.blunder,'')) + LENGTH(COALESCE(p.ten_years,'')) +
    COALESCE((SELECT SUM(LENGTH(json_extract(j.value,'$.q'))) FROM json_each(NULLIF(p.quotes,'')) j),0))"""


@app.get("/api/students")
def students(req: Request):
    user(req)
    with db() as c:
        rows = c.execute(f"""SELECT s.uid id,s.name,s.cls,{CHARS} chars,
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
    d = {"student": dict(s), "text": p["text"] if p else "",
         "blunder": p["blunder"] if p else "", "ten_years": p["ten_years"] if p else "",
         "quotes": json.loads(p["quotes"] or "[]") if p else [],
         "version": p["version"] if p else 0,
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
    emoji = str((await json_body(req)).get("emoji", ""))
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
    note = str((await json_body(req)).get("note", "")).strip()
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
            raise HTTPException(400, "Du har spurgt om mange sider. Vent, til udvalget har svaret.")
        c.execute("INSERT INTO access_requests(requester_id,student_id,note,created) VALUES(?,?,?,?)", (u["id"], sid, note, now()))
    return {"ok": True, "request": "open"}


@app.post("/api/pages/{uid}/report")
async def report_page(uid: str, req: Request):
    u = user(req)
    reason = str((await json_body(req)).get("reason", "")).strip()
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
        # A part that is not sent (a tab still open from before 1.10) stays as it is.
        parts = {k: str(form[k]) for k in ("blunder", "ten_years", "quotes") if k in form}
        return await _save_page(sid, u, str(form.get("text", "")), parts, version, str(form.get("keep", "[]")),
                                str(form.get("consent_photos", "0")), str(form.get("consent_privacy", "0")), files)
    finally:
        await form.close()


def clean_quotes(raw):
    """Quotes from the form: JSON list of {"q": quote, "w": where/when}. Empty rows are dropped. Returns JSON or ''."""
    try:
        rows = [(str(x.get("q") or "").strip(), str(x.get("w") or "").strip()) for x in json.loads(raw)]
    except Exception:
        raise HTTPException(400, "Ugyldige data.")
    if any(w and not q for q, w in rows):
        raise HTTPException(400, "Et citat mangler selve teksten.")
    rows = [r for r in rows if r[0]]
    if len(rows) > MAX_QUOTES:
        raise HTTPException(400, f"Højst {MAX_QUOTES} citater pr. side.")
    if any(len(q) > MAX_QUOTE or len(w) > MAX_QUOTE_WHERE for q, w in rows):
        raise HTTPException(400, f"Et citat må højst være {MAX_QUOTE} tegn og stedet højst {MAX_QUOTE_WHERE} tegn.")
    return json.dumps([{"q": q, "w": w} for q, w in rows], ensure_ascii=False) if rows else ""


async def _save_page(sid, u, text, parts, version, keep, consent_photos, consent_privacy, files):
    text = text.strip()
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Højst {MAX_TEXT} tegn.")
    parts = {k: clean_quotes(v) if k == "quotes" else v.strip() for k, v in parts.items()}
    if len(parts.get("blunder", "")) > MAX_BLUNDER:
        raise HTTPException(400, f"Pinlig situation / Største bommert: højst {MAX_BLUNDER} tegn.")
    if len(parts.get("ten_years", "")) > MAX_TEN_YEARS:
        raise HTTPException(400, f"Om ti år: højst {MAX_TEN_YEARS} tegn.")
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
        for col, v in parts.items():  # only the three fixed column names from save_page
            c.execute(f"UPDATE pages SET {col}=? WHERE student_id=?", (v, sid))
        return page_dict(c, u, sid)


HISTORY_KEEP = 20


def keep_history(c, sid):
    """Before a page text is overwritten, keep the previous version (last HISTORY_KEEP per page), so the committee
    can undo a wiped or vandalised text. Only admins can see it; it goes with the page, the person and 'Slet alt'."""
    r = c.execute("SELECT * FROM pages WHERE student_id=?", (sid,)).fetchone()
    if not r:
        return
    c.execute("""INSERT INTO page_history(student_id,version,text,blunder,ten_years,quotes,updated,updated_by)
        VALUES(?,?,?,?,?,?,?,?)""", (sid, r["version"], r["text"], r["blunder"], r["ten_years"], r["quotes"],
                                     r["updated"], r["updated_by"]))
    c.execute("""DELETE FROM page_history WHERE student_id=? AND id NOT IN
        (SELECT id FROM page_history WHERE student_id=? ORDER BY id DESC LIMIT ?)""", (sid, sid, HISTORY_KEEP))


@app.get("/api/admin/pages/{uid}/history")
def page_history(uid: str, req: Request):
    user(req, admin=True)
    with db() as c:
        sid = sid_of(c, uid)
        rows = [dict(r) for r in c.execute("""SELECT h.id,h.version,h.text,h.blunder,h.ten_years,h.quotes,h.updated,
            COALESCE(b.name,'') updated_by FROM page_history h LEFT JOIN students b ON b.id=h.updated_by
            WHERE h.student_id=? ORDER BY h.id DESC""", (sid,))]
    for r in rows:
        r["quotes"] = json.loads(r["quotes"] or "[]")
    return rows


@app.post("/api/admin/pages/{uid}/history/{hid}/restore")
def restore_history(uid: str, hid: int, req: Request):
    u = user(req, admin=True)
    with db() as c:
        sid = sid_of(c, uid)  # 404 for unknown pages
        if not can_edit(c, u, sid):
            raise HTTPException(403, "Du har ikke ret til at skrive på denne side.")
        h_ = c.execute("SELECT * FROM page_history WHERE id=? AND student_id=?", (hid, sid)).fetchone()
        if not h_:
            raise HTTPException(404, "Ikke fundet.")
        c.execute("BEGIN IMMEDIATE")
        keep_history(c, sid)  # the text being replaced can be restored again, too
        c.execute("""UPDATE pages SET text=?, blunder=COALESCE(?,blunder), ten_years=COALESCE(?,ten_years),
            quotes=COALESCE(?,quotes), version=version+1, updated=?, updated_by=? WHERE student_id=?""",
                  (h_["text"], h_["blunder"], h_["ten_years"], h_["quotes"], now(), u["id"], sid))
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
        rows = c.execute(f"""SELECT s.uid id,s.name,s.cls,{CHARS} chars,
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
    body = await json_body(req)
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
        rows = [dict(r) for r in c.execute(f"""SELECT s.id,s.uid,s.name,s.cls,s.admin,
            {CHARS} chars,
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
    body = await json_body(req)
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
    """Only the main admin gives and takes away admin rights; promoted admins can't."""
    main_admin_only(user(req, admin=True), "Kun hovedadministratoren kan give og fjerne admin-rettigheder.")
    make = bool((await json_body(req)).get("admin"))
    with db() as c:
        r = c.execute("SELECT id,cls FROM students WHERE uid=?", (uid,)).fetchone()
        if not r:
            raise HTTPException(404, "Ikke fundet.")
        if r["cls"] == "admin":
            raise HTTPException(400, "Hovedadministratoren kan ikke ændres.")
        c.execute("UPDATE students SET admin=? WHERE id=?", (1 if make else 0, r["id"]))
    return {"ok": True, "admin": make}


@app.post("/api/admin/students")
async def add_students(req: Request):
    user(req, admin=True)
    body = await json_body(req)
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
            c.execute("INSERT INTO students(name,cls,code_hash,created,uid,key_ver) VALUES(?,?,?,?,?,?)",
                      (name, cls, h(code), now(), uid, KEYS["ver"]))
            out.append({"id": uid, "name": name, "cls": cls, "code": code})
    return {"created": out, "errors": errors}


@app.post("/api/admin/students/{uid}/reset")
def reset_code(uid: str, req: Request):
    u = user(req, admin=True)
    code = new_code()
    with db() as c:
        r = c.execute("SELECT id,name,cls,admin FROM students WHERE uid=?", (uid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        if r["admin"] and r["id"] != u["id"]:  # a new code would hand that admin account to whoever holds the code
            main_admin_only(u, ADMIN_ACCOUNT)
        c.execute("UPDATE students SET code_hash=?, key_ver=? WHERE id=?", (h(code), KEYS["ver"], r["id"]))
        c.execute("DELETE FROM sessions WHERE student_id=?", (r["id"],))
    return {"name": r["name"], "cls": r["cls"], "code": code}


@app.post("/api/admin/own-code")
def new_admin_code(req: Request):
    """'Ny admin-kode': the main admin gives itself a new 12-character code, shown once. The old code (the one
    printed in the log at the first start) stops working, and the main admin's other sessions end."""
    u = user(req, admin=True)
    main_admin_only(u)
    code = new_code(3)
    t = hashlib.sha256(req.cookies.get(COOKIE, "").encode()).hexdigest()
    with db() as c:
        c.execute("UPDATE students SET code_hash=?, key_ver=? WHERE id=?", (h(code), KEYS["ver"], u["id"]))
        c.execute("DELETE FROM sessions WHERE student_id=? AND token!=?", (u["id"], t))
    ADMIN_FILE.unlink(missing_ok=True)
    return {"name": u["name"], "cls": u["cls"], "code": code}


# ---------- code key: status, change, forget the old one ----------
def key_status(c):
    old = KEYS.get("old")
    on_old = c.execute("SELECT COUNT(*) FROM students WHERE key_ver!=?", (KEYS["ver"],)).fetchone()[0]
    return {"ver": KEYS["ver"], "fingerprint": key_fingerprint(), "created": KEYS.get("created"),
            "old_ver": old["ver"] if old else None, "on_old": on_old,
            "setup_needed": KEYS["ver"] == 0}


@app.get("/api/admin/key")
def get_key_status(req: Request):
    user(req, admin=True, key_setup_ok=True)
    with db() as c:
        return key_status(c)


@app.post("/api/admin/key/rotate")
async def rotate_key(req: Request):
    """'Ny nøgle': a fresh random code key (256 bits from secrets.token_bytes). The main admin gets a new code at the
    same time (the first-admin code from the log stops working), and its other sessions end. Everybody else keeps
    their code: it is moved to the new key at their next login. Only one old key is kept, so if people are still on
    the previous old key, the call needs {"force": true} and their codes stop working (the Dashboard can give new ones)."""
    u = user(req, admin=True, key_setup_ok=True)
    main_admin_only(u)
    body = await json_body(req)
    global KEYS
    with db() as c:
        old = KEYS.get("old")
        stranded = c.execute("SELECT COUNT(*) FROM students WHERE key_ver=? AND id!=?",
                             (old["ver"], u["id"])).fetchone()[0] if old else 0
        if stranded and not body.get("force"):
            raise HTTPException(409, f"{stranded} deltagere har stadig den forrige gamle nøgle. Deres koder holder op "
                                     "med at virke, hvis du laver en ny nøgle nu.")
        new = {"ver": KEYS["ver"] + 1, "key": secrets.token_bytes(32).hex(), "created": now(),
               "old": {"ver": KEYS["ver"], "key": KEYS["key"]}}
        _save_keys(new)  # first the file: if anything below fails, every code still works via the old key
        KEYS = new
        code = new_code(4)
        t = hashlib.sha256(req.cookies.get(COOKIE, "").encode()).hexdigest()
        c.execute("UPDATE students SET code_hash=?, key_ver=? WHERE id=?", (h(code), KEYS["ver"], u["id"]))
        c.execute("DELETE FROM sessions WHERE student_id=? AND token!=?", (u["id"], t))
        status = key_status(c)
    ADMIN_FILE.unlink(missing_ok=True)
    print(f"*** Code key changed to version {KEYS['ver']} (fingerprint {key_fingerprint()}) ***", flush=True)
    return {"name": u["name"], "cls": u["cls"], "code": code, "key": status}


@app.post("/api/admin/key/forget-old")
def forget_old_key(req: Request):
    """Drop the old code key for good. Codes still stored under it (and 1.5's unkeyed hashes) stop working."""
    u = user(req, admin=True)
    main_admin_only(u)
    global KEYS
    if KEYS.get("old"):
        KEYS = {**KEYS, "old": None}
        _save_keys(KEYS)
    with db() as c:
        return key_status(c)


def reset_main_admin():
    """For a terminal on the server when the main admin code is lost:
    docker compose -f docker-compose.prod.yml exec blabog python -c "import app; print(app.reset_main_admin())" """
    code = new_code(4)
    with db() as c:
        c.execute("UPDATE students SET code_hash=?, key_ver=? WHERE cls='admin'", (h(code), KEYS["ver"]))
        c.execute("DELETE FROM sessions WHERE student_id IN (SELECT id FROM students WHERE cls='admin')")
    return code


@app.delete("/api/admin/students/{uid}")
def delete_student(uid: str, req: Request):
    u = user(req, admin=True)
    with db() as c:
        r = c.execute("SELECT id,cls,admin FROM students WHERE uid=?", (uid,)).fetchone()
        if not r or r["cls"] == "admin":
            raise HTTPException(404, "Ikke fundet.")
        sid = r["id"]
        if sid == u["id"]:
            raise HTTPException(400, "Du kan ikke slette dig selv.")
        if r["admin"]:
            main_admin_only(u, ADMIN_ACCOUNT)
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
        w.writerow(["navn", "klasse", "lidt_om", "pinlig_situation_stoerste_bommert", "om_ti_aar", "citater", "billeder", "skrevet_af", "sidst_rettet"])
        rows = c.execute("""SELECT s.id,s.uid,s.name,s.cls,p.text,p.blunder,p.ten_years,p.quotes,p.updated FROM students s JOIN pages p ON p.student_id=s.id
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
            quotes = [f"»{q['q']}«" + (f" ({q['w']})" if q["w"] else "") for q in json.loads(r["quotes"] or "[]")]
            parts = [("Lidt om", r["text"]), ("Pinlig situation / Største bommert", r["blunder"]),
                     ("Om ti år", r["ten_years"]), ("Citater", "\n".join(quotes))]
            z.writestr(f"{folder}/tekst.txt", f"{r['name']} ({r['cls']})\n" +
                       "".join(f"\n{t.upper()}\n{v}\n" for t, v in parts if v))
            w.writerow([r["name"], r["cls"], r["text"], r["blunder"], r["ten_years"], "\n".join(quotes), " ".join(files), eds,
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(r["updated"])) if r["updated"] else ""])
        z.writestr("oversigt.csv", "\ufeff" + sheet.getvalue())
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="blabog-export-{time.strftime("%Y%m%d")}.zip"'})


@app.post("/api/admin/wipe")
async def wipe(req: Request):
    user(req, admin=True)
    if (await json_body(req)).get("confirm") != "SLET ALT":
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


class RateLimit:
    """Requests per client address and minute, in memory (pure ASGI, runs before anything is parsed). A normal visit
    needs a few dozen requests a minute; a script hammering the site gets 429 instead of tying up the server.
    Caddy sets the real client address (see client_key); IPv6 counts per /64."""
    WINDOW = 60
    READ = int(os.environ.get("RATE_READ_PER_MIN", "300"))   # GET/HEAD, incl. photos and static files
    WRITE = int(os.environ.get("RATE_WRITE_PER_MIN", "60"))  # POST/PUT/DELETE
    MAX_KEYS = 20_000
    MSG = json.dumps({"detail": "For mange forespørgsler på kort tid. Vent et minut, og prøv igen."}).encode()

    def __init__(self, app):
        self.app = app
        self.hits = {}  # (address, "r"/"w") -> [window start, count]
        self.swept = now()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        kind = "r" if scope["method"] in ("GET", "HEAD") else "w"
        ip = scope.get("client")[0] if scope.get("client") else "?"
        key = (ip_key(ip), kind)
        t = now()
        if t - self.swept >= self.WINDOW:  # drop finished windows, so no address stays in memory for long (max ~2 min)
            self.hits = {k: v for k, v in self.hits.items() if t - v[0] < self.WINDOW}
            self.swept = t
        w = self.hits.get(key)
        if not w or t - w[0] >= self.WINDOW:
            if len(self.hits) >= self.MAX_KEYS:
                self.hits = {k: v for k, v in self.hits.items() if t - v[0] < self.WINDOW}
                if len(self.hits) >= self.MAX_KEYS:  # still full: this many addresses at once, start over
                    self.hits.clear()
            w = self.hits[key] = [t, 0]
        w[1] += 1
        if w[1] > (self.READ if kind == "r" else self.WRITE):
            await send({"type": "http.response.start", "status": 429,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(self.MSG)).encode()),
                                    (b"retry-after", str(max(1, self.WINDOW - (t - w[0]))).encode())]})
            return await send({"type": "http.response.body", "body": self.MSG})
        return await self.app(scope, receive, send)


class LaunchGate:
    """Before the official start (LAUNCH_AT in .env, e.g. 2027-01-01T00:00:00+01:00) everyone sees the
    "under construction" page (soon.html) and the API answers 503. The operator opens
    /vorschau/<PREVIEW_KEY> once: that sets a preview cookie (HttpOnly, 30 days) and the real site works for that
    browser. Without LAUNCH_AT nothing is gated; after LAUNCH_AT the gate switches itself off."""
    OPEN = ("/fonts/", "/icons/", "/favicon.ico", "/robots.txt")

    def __init__(self, app):
        self.app = app
        self.at = 0
        raw = os.environ.get("LAUNCH_AT", "").strip()
        if raw:
            from datetime import datetime
            self.at = int(datetime.fromisoformat(raw).timestamp())
        self.key = os.environ.get("PREVIEW_KEY", "").strip()
        if self.key and len(self.key) < 24:
            print("*** PREVIEW_KEY is shorter than 24 characters: preview link switched off ***", flush=True)
            self.key = ""
        self.token = hmac.new(self.key.encode(), b"blabog-preview", hashlib.sha256).hexdigest() if self.key else None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.at or now() >= self.at:
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path.startswith(self.OPEN):
            return await self.app(scope, receive, send)
        if self.token and path.startswith("/vorschau/"):
            if hmac.compare_digest(path[len("/vorschau/"):].encode(), self.key.encode()):
                cookie = f"blabog_preview={self.token}; Path=/; Max-Age={30 * 86400}; HttpOnly; SameSite=Lax" + ("; Secure" if SECURE else "")
                return await self.reply(send, 303, b"", [(b"location", b"/"), (b"set-cookie", cookie.encode())])
            return await self.reply(send, 404, b"", [])
        if self.token:
            got = Headers(scope=scope).get("cookie", "")
            for part in got.split(";"):
                k, _, v = part.strip().partition("=")
                if k == "blabog_preview" and hmac.compare_digest(v.encode(), self.token.encode()):
                    return await self.app(scope, receive, send)
        if path.startswith("/api/"):
            return await self.reply(send, 503, json.dumps({"detail": "Blåbog åbner i starten af januar 2027."}).encode(),
                                    [(b"content-type", b"application/json")])
        return await self.reply(send, 200, soon_html().encode(), [(b"content-type", b"text/html; charset=utf-8"),
                                                                  (b"cache-control", b"no-store")])

    async def reply(self, send, status, body, headers):
        await send({"type": "http.response.start", "status": status,
                    "headers": headers + [(b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def soon_html():
    t = (Path(__file__).parent / "soon.html").read_text(encoding="utf-8")
    for k, v in SITE.items():
        t = t.replace("{{" + k + "}}", html.escape(v))
    return t


app.add_middleware(BodyLimit)
app.add_middleware(LaunchGate)
app.add_middleware(RateLimit)  # added last = runs first


@app.middleware("http")
async def headers(req: Request, call_next):
    r = await call_next(req)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    r.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"  # a private yearbook: keep it out of search engines
    r.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                                              "script-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
                                              "frame-ancestors 'none'")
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


# The privacy policy is kept in legal/ next to the compose file (mounted read-only): datenskydd.html (German) and databeskyttelse.html (Danish), HTML with the {{OPERATOR_...}} placeholders.
LEGAL_DIR = Path(os.environ.get("LEGAL_DIR", "/legal"))
LEGAL_FILES = ("datenskydd", "databeskyttelse")
for _k in LEGAL_FILES:
    if not (LEGAL_DIR / f"{_k}.html").is_file():
        print(f"*** {LEGAL_DIR / (_k + '.html')} is missing: the site has no privacy policy in this language ***", flush=True)


@app.get("/legal/{name}", include_in_schema=False)
def legal_text(name: str):
    if name not in LEGAL_FILES or not (LEGAL_DIR / f"{name}.html").is_file():
        raise HTTPException(404, "Ikke fundet.")
    t = (LEGAL_DIR / f"{name}.html").read_text(encoding="utf-8")
    for k, v in SITE.items():
        t = t.replace("{{" + k + "}}", html.escape(v))
    return HTMLResponse(t, headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
