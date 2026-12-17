"""Security tests for 1.6/1.7: legacy code migration, upload checks, body limit, login limits.
Run:  pip install -r requirements-dev.txt && pytest -q tests"""
import asyncio, hashlib, io, os, subprocess, sys, tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="blabog-test-")
os.environ["BLABOG_SECRET"] = "a" * 64
sys.path.insert(0, str(ROOT))

import app as blabog  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402


def admin_code():
    return (Path(os.environ["DATA_DIR"]) / "admin-code.txt").read_text().strip()


@pytest.fixture(autouse=True)
def clean_fails():
    blabog.FAILS.clear()
    yield
    blabog.FAILS.clear()


@pytest.fixture(scope="module")
def admin():
    c = TestClient(blabog.app)
    code = admin_code()
    assert c.post("/api/login", json={"code": code}).status_code == 200
    c.code = code
    return c


@pytest.fixture(scope="module")
def page(admin):
    r = admin.post("/api/admin/students", json={"lines": "Test Person;24a"})
    return r.json()["created"][0]


# ---------- 2: legacy login codes ----------
def test_legacy_code_logs_in_and_is_rehashed():
    code = "ABCD-EFGH"
    legacy = hashlib.sha256(b"ABCDEFGH").hexdigest()  # how 1.5 stored codes
    with blabog.db() as c:
        sid = c.execute("INSERT INTO students(name,cls,code_hash,created) VALUES('Old Code','24s',?,0)", (legacy,)).lastrowid
    r = TestClient(blabog.app).post("/api/login", json={"code": code})
    assert r.status_code == 200
    with blabog.db() as c:
        stored = c.execute("SELECT code_hash FROM students WHERE id=?", (sid,)).fetchone()[0]
    assert stored == blabog.h(code) != legacy
    assert TestClient(blabog.app).post("/api/login", json={"code": "abcd efgh"}).status_code == 200  # still normalised


def test_new_codes_use_hmac(admin):
    r = admin.post("/api/admin/students", json={"lines": "Hmac Test;24x"}).json()["created"][0]
    with blabog.db() as c:
        assert c.execute("SELECT code_hash FROM students WHERE uid=?", (r["id"],)).fetchone()[0] == blabog.h(r["code"])


def test_admin_code_file_deleted_after_first_admin_login(admin):
    assert not (Path(os.environ["DATA_DIR"]) / "admin-code.txt").exists()


def test_missing_secret_refuses_start():
    env = {k: v for k, v in os.environ.items() if k != "BLABOG_SECRET"}
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="blabog-nosecret-")
    p = subprocess.run([sys.executable, "-c", "import app"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "openssl rand -hex 32" in p.stdout


# ---------- 4: uploads ----------
def img(fmt, size=(64, 48), mode="RGB"):
    b = io.BytesIO()
    Image.new(mode, size, "red" if mode == "RGB" else 0).save(b, fmt)
    return b.getvalue()


def save(client, sid, files, version):
    data = {"text": "hej", "version": str(version), "keep": "[]", "consent_photos": "1", "consent_privacy": "1"}
    return client.put(f"/api/pages/{sid}", data=data, files=[("files", f) for f in files])


def version_of(uid):
    with blabog.db() as c:
        r = c.execute("SELECT p.version FROM pages p JOIN students s ON s.id=p.student_id WHERE s.uid=?", (uid,)).fetchone()
    return r[0] if r else 0


@pytest.mark.parametrize("name,fmt,mime", [("a.jpg", "JPEG", "image/jpeg"), ("a.png", "PNG", "image/png"), ("a.webp", "WEBP", "image/webp")])
def test_valid_images_are_accepted(admin, page, name, fmt, mime):
    r = save(admin, page["id"], [(name, img(fmt), mime)], version_of(page["id"]))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("name,data", [
    ("evil.psd", b"8BPS\x00\x01" + b"\x00" * 200),
    ("a.tif", img("TIFF")),
    ("huge.png", img("PNG", (10000, 10000), "1")),  # 100 MP: over MAX_IMAGE_PIXELS, under Pillow's hard limit
    ("note.txt", b"just text, not an image"),
])
def test_bad_images_get_danish_error(admin, page, name, data):
    r = save(admin, page["id"], [(name, data, "image/png")], version_of(page["id"]))
    assert r.status_code == 400
    assert r.json()["detail"] in ("Billedet kunne ikke læses.", "Kun JPG, PNG eller WebP.")


def test_upload_without_login_is_refused_before_parsing(page):
    r = TestClient(blabog.app).put(f"/api/pages/{page['id']}", data={"version": "0"}, files=[("files", ("a.jpg", img("JPEG"), "image/jpeg"))])
    assert r.status_code == 401


def asgi_call(method, path, headers, body_chunks):
    """Call the ASGI app directly, so a 300 MB Content-Length can be declared without sending 300 MB."""
    sent, out = list(body_chunks), {}

    async def receive():
        if sent:
            return {"type": "http.request", "body": sent.pop(0), "more_body": bool(sent)}
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "", "scheme": "http",
             "headers": [(k.encode(), v.encode()) for k, v in headers], "client": ("1.2.3.4", 1), "server": ("t", 80)}
    asyncio.run(blabog.app(scope, receive, send))
    return out["status"]


def test_300mb_body_gets_413_without_login(page):
    assert asgi_call("PUT", f"/api/pages/{page['id']}", [("content-length", "300000000")], [b"x"]) == 413
    assert asgi_call("POST", "/api/login", [("content-length", "100000")], [b"x"]) == 413


def test_chunked_body_over_limit_gets_413():
    chunks = [b"{" + b" " * 70_000]  # no Content-Length, over the 64 KB limit for /api/login
    assert asgi_call("POST", "/api/login", [("content-type", "application/json")], chunks) == 413


# ---------- 5: login limits ----------
def test_ten_wrong_codes_then_429():
    c = TestClient(blabog.app)
    for _ in range(10):
        assert c.post("/api/login", json={"code": "XXXX-XXXX"}).status_code == 401
    assert c.post("/api/login", json={"code": "XXXX-XXXX"}).status_code == 429


def test_fails_are_pruned_after_ten_minutes(monkeypatch):
    c = TestClient(blabog.app)
    for _ in range(3):
        c.post("/api/login", json={"code": "XXXX-XXXX"})
    blabog.FAILS["2001:db8::/64"] = [blabog.now()]  # another address that never comes back
    assert blabog.FAILS
    t = blabog.now() + 601
    monkeypatch.setattr(blabog, "now", lambda: t)
    blabog.prune_fails()
    assert blabog.FAILS == {}


def test_fail_store_is_bounded(monkeypatch):
    monkeypatch.setattr(blabog, "FAIL_MAX_IPS", 100)
    for i in range(150):
        blabog.FAILS[f"10.0.{i // 256}.{i % 256}"] = [blabog.now() - 150 + i]
    blabog.prune_fails()
    assert len(blabog.FAILS) == 100 and "10.0.0.149" in blabog.FAILS and "10.0.0.0" not in blabog.FAILS


def test_global_limit(monkeypatch):
    monkeypatch.setattr(blabog, "FAIL_GLOBAL", 20)
    for i in range(20):
        blabog.FAILS[f"10.1.0.{i}"] = [blabog.now()]
    assert TestClient(blabog.app).post("/api/login", json={"code": "XXXX-XXXX"}).status_code == 429


def test_ipv6_counts_per_64():
    class R:  # minimal stand-in for a Request
        def __init__(self, ip):
            self.client = type("C", (), {"host": ip})()
    assert blabog.client_key(R("2001:db8:1:2::1")) == blabog.client_key(R("2001:db8:1:2:ffff::9"))
    assert blabog.client_key(R("2001:db8:1:3::1")) != blabog.client_key(R("2001:db8:1:2::1"))


# ---------- 1.7: random public ids ----------
UUID_RE = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


def test_api_uses_random_ids_only(admin, page):
    import re
    assert re.match(UUID_RE, page["id"])
    for s in admin.get("/api/students").json():
        assert re.match(UUID_RE, s["id"])
    for s in admin.get("/api/admin/students").json():
        assert re.match(UUID_RE, s["id"])
        assert all(re.match(UUID_RE, x) for x in s["can_edit"])
    assert re.match(UUID_RE, admin.get("/api/me").json()["id"])
    p = admin.get(f"/api/pages/{page['id']}").json()
    assert p["student"]["id"] == page["id"]
    assert all(re.match(UUID_RE, x) for x in p["photos"])


def test_numeric_ids_are_not_accepted(admin, page):
    with blabog.db() as c:
        sid = c.execute("SELECT id FROM students WHERE uid=?", (page["id"],)).fetchone()[0]
    assert admin.get(f"/api/pages/{sid}").status_code == 404
    with blabog.db() as c:
        pid = c.execute("SELECT id FROM page_photos LIMIT 1").fetchone()
    if pid:
        assert admin.get(f"/api/photos/{pid[0]}").status_code == 404


def test_photos_keep_and_order_by_uid(admin, page):
    save(admin, page["id"], [("a.jpg", img("JPEG"), "image/jpeg"), ("b.jpg", img("JPEG"), "image/jpeg")], version_of(page["id"]))
    p = admin.get(f"/api/pages/{page['id']}").json()
    assert len(p["photos"]) >= 2
    assert admin.get(f"/api/photos/{p['photos'][0]}").status_code == 200
    keep = list(reversed(p["photos"][:2]))
    data = {"text": "hej", "version": str(p["version"]), "keep": __import__("json").dumps(keep),
            "consent_photos": "1", "consent_privacy": "1"}
    r = admin.put(f"/api/pages/{page['id']}", data=data)
    assert r.status_code == 200, r.text
    assert r.json()["photos"] == keep


def test_permissions_by_uid(admin, page):
    other = admin.post("/api/admin/students", json={"lines": "Writer Person;24s"}).json()["created"][0]
    r = admin.put(f"/api/admin/students/{other['id']}/permissions", json={"can_edit": [page["id"], other["id"], "nope"]})
    assert r.status_code == 200 and r.json()["can_edit"] == [page["id"]]
    w = TestClient(blabog.app)
    assert w.post("/api/login", json={"code": other["code"]}).status_code == 200
    assert w.get("/api/me").json()["can_edit"] == [page["id"]]
    assert w.get(f"/api/pages/{page['id']}").json()["can_edit"] is True


def test_migration_from_1_6_database(tmp_path):
    """A 1.6 database (integer ids only) gets UUIDs on start; old codes, pages, photos and rights keep working."""
    import sqlite3
    d = tmp_path / "data"
    (d / "photos").mkdir(parents=True)
    db = sqlite3.connect(d / "blabog.db")
    db.executescript("""
      CREATE TABLE students(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, cls TEXT NOT NULL,
        code_hash TEXT UNIQUE, admin INTEGER DEFAULT 0, created INTEGER);
      CREATE TABLE pages(student_id INTEGER PRIMARY KEY, text TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0,
        consent_photos INTEGER DEFAULT 0, updated INTEGER, updated_by INTEGER);
      CREATE TABLE page_photos(id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER, file TEXT NOT NULL, pos INTEGER,
        created INTEGER, uploaded_by INTEGER);
      CREATE TABLE editors(editor_id INTEGER, student_id INTEGER, created INTEGER, PRIMARY KEY(editor_id, student_id));
    """)
    secret = os.environ["BLABOG_SECRET"]
    import hmac
    hk = lambda code: hmac.new(secret.encode(), code.encode(), hashlib.sha256).hexdigest()
    db.execute("INSERT INTO students VALUES(1,'Admin','admin',?,1,0)", (hk("ADMNADMNADMN"),))
    db.execute("INSERT INTO students VALUES(2,'Anna','24a',?,0,0)", (hk("ANNAANNA"),))
    db.execute("INSERT INTO students VALUES(3,'Bo','24s',?,0,0)", (hashlib.sha256(b"BOBOBOBO").hexdigest(),))  # 1.5 code
    db.execute("INSERT INTO pages VALUES(2,'Hej Anna',3,1,0,3)")
    db.execute("INSERT INTO page_photos VALUES(1,2,'x.jpg',0,0,3)")
    db.execute("INSERT INTO editors VALUES(3,2,0)")
    db.commit(); db.close()
    Image.new("RGB", (4, 4)).save(d / "photos" / "x.jpg")
    script = (
        "import app, json; from fastapi.testclient import TestClient\n"
        "c=TestClient(app.app); assert c.post('/api/login',json={'code':'BOBO-BOBO'}).status_code==200\n"
        "me=c.get('/api/me').json(); st=c.get('/api/students').json()\n"
        "anna=[s for s in st if s['name']=='Anna'][0]; p=c.get('/api/pages/'+anna['id']).json()\n"
        "ph=c.get('/api/photos/'+p['photos'][0]).status_code\n"
        "a=TestClient(app.app); assert a.post('/api/login',json={'code':'ANNA-ANNA'}).status_code==200\n"
        "print(json.dumps({'me':me,'anna':anna,'page':p,'photo':ph}))\n")
    env = dict(os.environ, DATA_DIR=str(d))
    run = lambda: subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
    out = run()
    assert out.returncode == 0, out.stderr + out.stdout
    import json, re
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "1.7 migration" in out.stdout
    assert re.match(UUID_RE, res["me"]["id"]) and res["me"]["can_edit"] == [res["anna"]["id"]]
    assert res["page"]["text"] == "Hej Anna" and res["page"]["can_edit"] is True and res["photo"] == 200
    # a second start keeps the same ids (links stay valid after a restart)
    out2 = run()
    assert out2.returncode == 0 and "1.7 migration" not in out2.stdout
    assert json.loads(out2.stdout.strip().splitlines()[-1])["anna"]["id"] == res["anna"]["id"]
