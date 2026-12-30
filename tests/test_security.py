"""Security tests for 1.6/1.7: legacy code migration, upload checks, body limit, login limits.
Run:  pip install -r requirements-dev.txt && pytest -q tests"""
import asyncio, hashlib, io, os, subprocess, sys, tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="blabog-test-")
os.environ["BLABOG_SECRET"] = "3f9c2a7be1d04c58a6f2e9b7c3d1a0f48e5b6c7d9a1f2e3b4c5d6e7f8a9b0c1d"
os.environ["RATE_READ_PER_MIN"] = os.environ["RATE_WRITE_PER_MIN"] = "100000"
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
    if c.get("/api/me").json()["key_setup"]:  # first login: make the code key, get the new admin code
        r = c.post("/api/admin/key/rotate", json={})
        assert r.status_code == 200
        code = r.json()["code"]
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
    c = TestClient(blabog.app)
    # an address without a wrong code still gets an answer (nobody can lock the whole class out by flooding) ...
    assert c.post("/api/login", json={"code": "XXXX-XXXX"}).status_code == 401
    # ... but once it has failed during the flood, it is stopped too
    assert c.post("/api/login", json={"code": "XXXX-XXXX"}).status_code == 429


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


# ---------- 1.8: code key, first-login key change, weak secrets ----------
def test_weak_secret_refuses_start():
    for weak in ("a" * 64, "changeme-changeme-changeme-changeme-123"):
        env = dict(os.environ, BLABOG_SECRET=weak, DATA_DIR=tempfile.mkdtemp(prefix="blabog-weak-"))
        p = subprocess.run([sys.executable, "-c", "import app"], cwd=ROOT, env=env, capture_output=True, text=True)
        assert p.returncode != 0 and "openssl rand -hex 32" in p.stdout, weak


def test_fresh_install_forces_key_change():
    """First admin login: Dashboard is closed (428) until the main admin makes a new key; the code from the log and
    data/admin-code.txt stop working; the key file is private; a second start keeps the key."""
    d = tempfile.mkdtemp(prefix="blabog-fresh-")
    script = (
        "import app, json, os, stat; from fastapi.testclient import TestClient\n"
        "first=open(os.path.join(os.environ['DATA_DIR'],'admin-code.txt')).read().strip()\n"
        "c=TestClient(app.app); assert c.post('/api/login',json={'code':first}).status_code==200\n"
        "me=c.get('/api/me').json(); blocked=c.get('/api/admin/students').status_code\n"
        "st0=c.get('/api/admin/key').json()\n"
        "r=c.post('/api/admin/key/rotate',json={}); new=r.json()['code']\n"
        "after=c.get('/api/admin/students').status_code\n"
        "old_ok=TestClient(app.app).post('/api/login',json={'code':first}).status_code\n"
        "new_ok=TestClient(app.app).post('/api/login',json={'code':new}).status_code\n"
        "mode=stat.S_IMODE(os.stat(app.KEY_FILE).st_mode)\n"
        "print(json.dumps({'setup':me['key_setup'],'blocked':blocked,'st0':st0,'rot':r.status_code,'after':after,"
        "'old_ok':old_ok,'new_ok':new_ok,'mode':mode,'len':len(new.replace('-','')),'key':r.json()['key'],"
        "'file':os.path.exists(os.path.join(os.environ['DATA_DIR'],'admin-code.txt')),'new':new}))\n")
    env = dict(os.environ, DATA_DIR=d)
    out = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr + out.stdout
    import json
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert r["setup"] is True and r["blocked"] == 428 and r["st0"]["setup_needed"] is True
    assert r["rot"] == 200 and r["after"] == 200 and r["key"]["ver"] == 1 and not r["key"]["setup_needed"]
    assert r["old_ok"] == 401 and r["new_ok"] == 200 and r["len"] == 16 and r["mode"] == 0o600 and not r["file"]
    assert r["key"]["fingerprint"] != r["st0"]["fingerprint"]
    again = ("import app; from fastapi.testclient import TestClient\n"
             f"c=TestClient(app.app); assert c.post('/api/login',json={{'code':'{r['new']}'}}).status_code==200\n"
             "assert c.get('/api/me').json()['key_setup'] is False; print(app.KEYS['ver'])\n")
    out2 = subprocess.run([sys.executable, "-c", again], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out2.returncode == 0 and out2.stdout.strip().splitlines()[-1] == "1", out2.stderr + out2.stdout


def test_key_rotation_keeps_codes_and_forget_old_ends_them(admin):
    made = admin.post("/api/admin/students", json={"lines": "Rot One;24a\nRot Two;24s"}).json()["created"]
    one, two = made
    r = admin.post("/api/admin/key/rotate", json={"force": True})
    assert r.status_code == 200
    admin.code = r.json()["code"]
    st = admin.get("/api/admin/key").json()
    assert st["on_old"] >= 2 and st["old_ver"] == st["ver"] - 1
    # "Rot One" logs in with the unchanged code and is moved to the new key
    assert TestClient(blabog.app).post("/api/login", json={"code": one["code"]}).status_code == 200
    with blabog.db() as c:
        kv = c.execute("SELECT key_ver, code_hash FROM students WHERE uid=?", (one["id"],)).fetchone()
    assert kv[0] == blabog.KEYS["ver"] and kv[1] == blabog.h(one["code"])
    # a second change while "Rot Two" is still on the old key needs force
    assert admin.post("/api/admin/key/rotate", json={}).status_code == 409
    # dropping the old key: "Rot Two" can't log in any more until the committee gives a new code
    assert admin.post("/api/admin/key/forget-old").json()["old_ver"] is None
    assert TestClient(blabog.app).post("/api/login", json={"code": two["code"]}).status_code == 401
    new = admin.post(f"/api/admin/students/{two['id']}/reset").json()["code"]
    assert TestClient(blabog.app).post("/api/login", json={"code": new}).status_code == 200


def test_only_main_admin_changes_key(admin):
    p = admin.post("/api/admin/students", json={"lines": "Committee Member;24x"}).json()["created"][0]
    admin.put(f"/api/admin/students/{p['id']}/admin", json={"admin": True})
    c = TestClient(blabog.app)
    assert c.post("/api/login", json={"code": p["code"]}).status_code == 200
    assert c.post("/api/admin/key/rotate", json={}).status_code == 403
    assert c.post("/api/admin/key/forget-old").status_code == 403
    assert TestClient(blabog.app).post("/api/admin/key/rotate", json={}).status_code == 401


# ---------- 1.8: request limits, robots ----------
def test_rate_limit_per_address(monkeypatch):
    monkeypatch.setattr(blabog.RateLimit, "WRITE", 3)
    c = TestClient(blabog.app, client=("203.0.113.7", 5000))
    codes = [c.post("/api/logout").status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429
    assert TestClient(blabog.app, client=("203.0.113.8", 5000)).post("/api/logout").status_code == 200  # others unaffected


def test_not_indexed_and_bad_json():
    c = TestClient(blabog.app)
    r = c.get("/robots.txt")
    assert r.status_code == 200 and "Disallow: /" in r.text
    assert "noindex" in c.get("/").headers["x-robots-tag"]
    assert "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]
    assert c.post("/api/login", content=b"[1,2]", headers={"content-type": "application/json"}).status_code == 400
    assert c.post("/api/login", content=b"{nope", headers={"content-type": "application/json"}).status_code == 400


# ---------- 1.9: "under construction" page before the launch date ----------
def test_launch_gate_and_preview_link():
    script = (
        "import app; from fastapi.testclient import TestClient\n"
        "c=TestClient(app.app)\n"
        "r=c.get('/'); assert r.status_code==200 and 'under opbygning' in r.text and 'Max Mustermann' in r.text, r.text[:200]\n"
        "assert 'i starten af januar 2027' in r.text and '1. januar' not in r.text.lower()\n"
        "assert '{{' not in r.text and 'noindex' in r.headers['x-robots-tag']\n"
        "assert c.get('/app.js').text.count('under opbygning')==1\n"
        "assert c.post('/api/login',json={'code':'X'}).status_code==503\n"
        "assert c.get('/fonts/x.woff2').status_code==404 and c.get('/robots.txt').status_code==200\n"
        "assert c.get('/favicon.ico').status_code==200 and c.get('/icons/favicon.svg').status_code==200 and '/icons/favicon.svg' in c.get('/').text\n"
        "assert c.get('/vorschau/wrong-key-wrong-key-wrong').status_code==404\n"
        "r=c.get('/vorschau/preview-key-0123456789abcdef', follow_redirects=False); assert r.status_code==303\n"
        "assert 'HttpOnly' in r.headers['set-cookie']\n"
        "r=c.get('/'); assert 'under opbygning' not in r.text and 'app.js' in r.text\n"
        "assert c.post('/api/login',json={'code':'X'}).status_code==401\n"
        "print('ok')\n")
    env = dict(os.environ, DATA_DIR=tempfile.mkdtemp(prefix="blabog-gate-"), LAUNCH_AT="2099-01-01T00:00:00+01:00",
               PREVIEW_KEY="preview-key-0123456789abcdef")
    out = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
    # after the launch time the gate is gone without a restart of anything else
    env["LAUNCH_AT"] = "2020-01-01T00:00:00+01:00"
    past = "import app; from fastapi.testclient import TestClient\nr=TestClient(app.app).get('/'); print('under opbygning' in r.text)\n"
    out = subprocess.run([sys.executable, "-c", past], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.stdout.strip().endswith("False"), out.stderr + out.stdout


# ---------- 1.10: four parts per page ----------
def put_page(client, uid, **over):
    data = {"text": "Lidt", "version": str(version_of(uid)), "keep": "[]", "consent_photos": "0", "consent_privacy": "1"}
    return client.put(f"/api/pages/{uid}", data={**data, **over})


@pytest.fixture()
def fresh(admin):
    return admin.post("/api/admin/students", json={"lines": "Fire Dele;24a"}).json()["created"][0]["id"]


FULL = {"blunder": " Ups ", "ten_years": "Rig.", "quotes": '[{"q":"Hej","w":"I bussen"},{"q":" ","w":""},{"q":"Nå","w":""}]'}


def test_parts_are_saved_and_exported(admin, fresh):
    r = put_page(admin, fresh, **FULL)
    assert r.status_code == 200, r.text
    d = admin.get(f"/api/pages/{fresh}").json()
    assert (d["text"], d["blunder"], d["ten_years"]) == ("Lidt", "Ups", "Rig.")
    assert d["quotes"] == [{"q": "Hej", "w": "I bussen"}, {"q": "Nå", "w": ""}]
    me = next(s for s in admin.get("/api/students").json() if s["id"] == fresh)
    assert me["chars"] == len("LidtUpsRig.HejNå")
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(admin.get("/api/admin/export").content))
    txt = z.read(next(n for n in z.namelist() if fresh[:8] in n and n.endswith("tekst.txt"))).decode()
    assert "»Hej« (I bussen)" in txt and "OM TI ÅR\nRig." in txt


def test_save_from_an_old_tab_keeps_the_new_parts(admin, fresh):
    put_page(admin, fresh, **FULL)
    d = put_page(admin, fresh, text="Ny").json()
    assert d["text"] == "Ny" and d["blunder"] == "Ups" and len(d["quotes"]) == 2


@pytest.mark.parametrize("bad", [{"blunder": "x" * 401}, {"ten_years": "x" * 201}, {"quotes": "nej"}, {"quotes": "[1]"},
                                 {"quotes": '[{"q":"","w":"I bussen"}]'}, {"quotes": '[{"q":"%s"}]' % ("x" * 201)},
                                 {"quotes": "[" + ",".join(['{"q":"a"}'] * 21) + "]"}])
def test_part_limits(admin, fresh, bad):
    assert put_page(admin, fresh, **bad).status_code == 400


def test_restore_brings_all_parts_back_but_old_versions_keep_new_ones(admin, fresh):
    put_page(admin, fresh, **FULL)
    put_page(admin, fresh, text="", blunder="", ten_years="", quotes="[]")
    hist = admin.get(f"/api/admin/pages/{fresh}/history").json()
    assert hist[0]["quotes"][0]["q"] == "Hej"
    d = admin.post(f"/api/admin/pages/{fresh}/history/{hist[0]['id']}/restore").json()
    assert d["blunder"] == "Ups" and len(d["quotes"]) == 2
    with blabog.db() as c:  # a version saved by 1.9 has NULL in the new columns
        sid = blabog.sid_of(c, fresh)
        hid = c.execute("INSERT INTO page_history(student_id,version,text) VALUES(?,0,'Gammel')", (sid,)).lastrowid
    d = admin.post(f"/api/admin/pages/{fresh}/history/{hid}/restore").json()
    assert d["text"] == "Gammel" and d["blunder"] == "Ups" and len(d["quotes"]) == 2


def test_parts_need_write_permission(admin, fresh):
    o = admin.post("/api/admin/students", json={"lines": "Uden Lov;24s"}).json()["created"][0]
    c = TestClient(blabog.app)
    c.post("/api/login", json={"code": o["code"]})
    assert put_page(c, fresh, **FULL).status_code == 403


def test_privacy_policy_comes_from_the_server_folder(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app as a
    monkeypatch.setattr(a, "LEGAL_DIR", tmp_path)
    monkeypatch.setitem(a.SITE, "OPERATOR_NAME", "A <b>")
    c = TestClient(a.app)
    assert c.get("/legal/datenskydd").status_code == 404
    (tmp_path / "datenskydd.html").write_text("<h2>Test</h2>{{OPERATOR_NAME}}", encoding="utf-8")
    assert c.get("/legal/datenskydd").text == "<h2>Test</h2>A &lt;b&gt;"
    assert c.get("/legal/databeskyttelse").status_code == 404
    assert c.get("/legal/secret").status_code == 404


def test_only_the_main_admin_manages_admins(admin):
    a, b, s = admin.post("/api/admin/students", json={"lines": "Admin To;24a\nAdmin Tre;24s\nElev Fire;24x"}).json()["created"]
    url = lambda p, end="": f"/api/admin/students/{p['id']}{end}"
    for p in (a, b):
        assert admin.put(url(p, "/admin"), json={"admin": True}).status_code == 200
    c = TestClient(blabog.app)
    assert c.post("/api/login", json={"code": a["code"]}).status_code == 200
    assert c.put(url(s, "/admin"), json={"admin": True}).status_code == 403
    assert c.put(url(b, "/admin"), json={"admin": False}).status_code == 403
    assert c.put(url(a, "/admin"), json={"admin": False}).status_code == 403
    assert c.post(url(b, "/reset")).status_code == 403
    assert c.delete(url(b)).status_code == 403
    is_admin = {x["id"]: bool(x["admin"]) for x in c.get("/api/admin/students").json()}
    assert is_admin[a["id"]] and is_admin[b["id"]] and not is_admin[s["id"]]
    # everything else still works for a promoted admin, a new code for itself included
    assert c.put(url(s, "/permissions"), json={"can_edit": [b["id"]]}).status_code == 200
    assert c.post(url(s, "/reset")).status_code == 200
    assert c.delete(url(s)).status_code == 200
    assert c.post(url(a, "/reset")).status_code == 200
    # the main admin can take the rights away and delete an admin
    assert admin.put(url(b, "/admin"), json={"admin": False}).status_code == 200
    assert admin.delete(url(a)).status_code == 200
