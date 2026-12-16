"""Security tests for 1.6: legacy code migration, upload checks, body limit, login limits.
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
        assert c.execute("SELECT code_hash FROM students WHERE id=?", (r["id"],)).fetchone()[0] == blabog.h(r["code"])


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


def version_of(sid):
    with blabog.db() as c:
        r = c.execute("SELECT version FROM pages WHERE student_id=?", (sid,)).fetchone()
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
