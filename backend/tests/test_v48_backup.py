"""v4.8 — The nightly backup: one sealed file that only the backup password opens, complete or refused, sent outside the server, tried again when that
fails, brought back into an empty database record for record, and nobody but a super admin near it."""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from email import message_from_string
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import backup_file as bf  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
STUB = f"{BASE_URL}/stub"
S3 = f"http://127.0.0.1:{(urlsplit(BASE_URL).port or 80) + 1002}"           # the pretend online storage next to the test server
MONGO = os.environ.get("TEST_MONGO_URL", "")
PW = "Dotindot@2026"
BPW = "k7mp-x2rd-9hqt-w4fn"
TAG = uuid.uuid4().hex[:6]
real = pytest.mark.skipif(not MONGO, reason="needs a MongoDB of its own (TEST_MONGO_URL)")


def _login(email, pw=PW):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:500]}"
    return r.json()


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


# ───────────────────────────── the file itself ─────────────────────────────
class Fake:
    """Enough of a database for make(): collections of raw records."""

    def __init__(self, data):
        from bson import encode
        self.data = {k: [encode(d) for d in v] for k, v in data.items()}

    def list_collection_names(self):
        return [*self.data, "system.views"]

    def __getitem__(self, name):
        rows = self.data[name]

        class C:
            def with_options(self, **_):
                return self

            def find(self, *_a, **_k):
                return iter([type("Raw", (), {"raw": r})() for r in rows])
        return C()


@pytest.fixture(scope="module")
def sealed(tmp_path_factory):
    d = tmp_path_factory.mktemp("bk")
    up = d / "up"
    (up / "a").mkdir(parents=True)
    (up / "a" / "ரசீது 1.pdf").write_bytes(os.urandom(2_500_000))
    (up / "b.txt").write_text("hello")
    (up / "backups").mkdir()
    (up / "backups" / "old.dotbak").write_text("never in itself")
    os.symlink("/etc/passwd", up / "link")
    lock = bf.new_lock(BPW)
    data = {"clients": [{"_id": i, "id": str(i), "name": f"நண்பர் {i}", "at": datetime(2026, 12, 25), "n": 2 ** 40, "f": 1.5} for i in range(700)], "empty": [], "backup_runs": [{"_id": 1}]}
    p = d / "x.dotbak"
    made = bf.make(str(p), lock, Fake(data), "2026-12-25T01:30:00+05:30", {"app": "dotindot", "version": "abc"}, {"CRED_ENCRYPTION_KEY": "the-key"},
                   {"uploads": str(up), "private": str(d / "none")}, skip=(str(up / "backups"),), leave_out=("backup_runs",))
    return {"path": p, "lock": lock, "made": made, "up": up}


def test_a_backup_holds_everything_and_opens_with_the_password(sealed):
    raw = sealed["path"].read_bytes()
    assert b"clients" not in raw and b"the-key" not in raw and "நண்பர்".encode() not in raw and BPW.encode() not in raw     # nothing readable in it
    assert oct(sealed["path"].stat().st_mode)[-3:] == "600"
    got, files = {}, {}
    back = bf.read(io.BytesIO(raw), password=BPW, on_records=lambda n, data, c: got.setdefault(n, []).append(data), on_file=lambda root, rel, data, when: files.__setitem__(f"{root}/{rel}", data))
    assert back["docs"] == {"clients": 700, "empty": 0} and back["secret"] == {"CRED_ENCRYPTION_KEY": "the-key"} and back["about"]["version"] == "abc"
    assert back["files"]["uploads"] == {"count": 2, "bytes": 2_500_005} and set(files) == {"uploads/a/ரசீது 1.pdf", "uploads/b.txt"}                      # no link, not itself
    assert files["uploads/a/ரசீது 1.pdf"] == (sealed["up"] / "a" / "ரசீது 1.pdf").read_bytes()
    from bson import decode_all
    rows = decode_all(b"".join(got["clients"]))
    assert len(rows) == 700 and rows[5]["name"] == "நண்பர் 5" and rows[5]["n"] == 2 ** 40 and rows[5]["at"] == datetime(2026, 12, 25)
    assert bf.read(io.BytesIO(raw), key=sealed["made"]["key"])["docs"]["clients"] == 700                                                              # how the server checks it


@pytest.mark.parametrize("typed", ["K7MP X2RD 9HQT W4FN", "k7mpx2rd9hqtw4fn", " k7mp – x2rd-9hqt  w4fn "])
def test_the_password_opens_it_however_its_typed(sealed, typed):
    assert bf.read(open(sealed["path"], "rb"), password=typed)["docs"]["clients"] == 700


def test_another_password_doesnt(sealed):
    for typed in ("k7mp-x2rd-9hqt-w4fm", "", "Dotindot@2026"):
        with pytest.raises(bf.WrongPassword):
            bf.read(open(sealed["path"], "rb"), password=typed)
    assert bf.tidy("Two  Words ") == "Two Words" and bf.tidy("Two Words") != bf.tidy("two words")
    assert all(bf.MADE.fullmatch(bf.tidy(bf.made_password())) for _ in range(50))
    assert "public" in sealed["lock"] and BPW not in json.dumps(sealed["lock"]) and "k7mpx2rd9hqtw4fn" not in json.dumps(sealed["lock"])


def test_a_damaged_or_cut_file_is_noticed(sealed):
    raw = sealed["path"].read_bytes()
    size = 4 + int.from_bytes(raw[8:12], "big") + 8
    block = int.from_bytes(raw[size:size + 4], "big") + 4
    first, second = raw[size:size + block], raw[size + block:size + 2 * block]
    bad = {"cut": raw[:-100], "half": raw[:len(raw) // 2], "one byte": raw[:1_500_000] + bytes([raw[1_500_000] ^ 1]) + raw[1_500_001:], "more": raw + b"x", "swapped": raw[:size] + second + first + raw[size + 2 * block:],
           "without the first part": raw[:size] + raw[size + block:], "another head": raw[:60] + bytes([raw[60] ^ 1]) + raw[61:], "not one": b"PK" + raw[2:], "empty": b""}
    for name, data in bad.items():
        with pytest.raises((bf.Damaged, bf.WrongPassword)):
            bf.read(io.BytesIO(data), password=BPW)
        assert name


def test_names_that_climb_out_are_refused():
    assert bf.safe_name("uploads/a/b.pdf") and not any(bf.safe_name(x) for x in ("uploads/../../etc/passwd", "/etc/passwd", "a//b", "a/./b", "a\\b", ""))


def test_signature_like_amazons_own_example():
    """The list request from Amazon's Signature Version 4 examples."""
    import s3_store as s
    cfg = {"region": "us-east-1", "key_id": "AKIAIOSFODNN7EXAMPLE", "secret": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"}
    got = s.sign("GET", "examplebucket.s3.amazonaws.com", "/", {"max-keys": "2", "prefix": "J"}, s.NOTHING, cfg, datetime(2013, 5, 24, tzinfo=timezone.utc))
    assert got["Authorization"].endswith("Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")


@pytest.mark.parametrize("args, want", [
    (("r2", "https://abc123.r2.cloudflarestorage.com/dot-backups", "", ""), ("https://abc123.r2.cloudflarestorage.com", "auto", "dot-backups")),
    (("b2", "s3.eu-central-003.backblazeb2.com", "", "dot"), ("https://s3.eu-central-003.backblazeb2.com", "eu-central-003", "dot")),
    (("s3", "", "ap-south-1", "dot"), ("https://s3.ap-south-1.amazonaws.com", "ap-south-1", "dot")),
    (("other", "dot.fra1.digitaloceanspaces.com", "", "dot"), ("https://fra1.digitaloceanspaces.com", "fra1", "dot")),
])
def test_addresses_the_way_people_copy_them(args, want):
    import s3_store as s
    got = s.tidy(*args)
    assert (got["endpoint"], got["region"], got["bucket"]) == want


# ───────────────────────────── the page ─────────────────────────────
def _page(h):
    return _ok(requests.get(f"{API}/backups", headers=h))


def _save(h, code=200, **body):
    return _ok(requests.put(f"{API}/backups/settings", headers=h, json=body), code)


STORE = {"on": True, "provider": "other", "endpoint": S3, "region": "us-east-1", "bucket": "dot-backups", "key_id": "KEYGOOD", "secret": "SECRETGOOD"}


def _run(h):
    rid = _ok(requests.post(f"{API}/backups/run", headers=h))["id"]
    for _ in range(120):
        time.sleep(0.25)
        p = _page(h)
        r = next(x for x in p["runs"] if x["id"] == rid)
        if r["status"] != "running" and not p["running"]:
            return p, r
    raise AssertionError("the backup didn't finish")


def _next_minute():
    """Two backups a minute apart have two names; the app refuses a second one within the same minute."""
    time.sleep(61 - time.time() % 60)


def _email_on(sa, on=True):
    _ok(requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": on, "host": "127.0.0.1", "port": 8025, "security": "none", "from_name": "Dotindot Creative", "from_email": "accounts@dotindot.in"}))


def test_only_super_admins(sa):
    for who in ("employee@dotindot.in", "finance@dotindot.in", "sales@dotindot.in"):
        h = _login(who)
        for m, p in (("GET", "/backups"), ("POST", "/backups/run"), ("PUT", "/backups/settings"), ("POST", "/backups/password"), ("GET", "/backups/x/file"), ("POST", "/backups/x/check")):
            assert requests.request(m, f"{API}{p}", headers=h, json={}).status_code == 403, (who, m, p)
        assert not any(i["kind"] == "backup" for i in _ok(requests.get(f"{API}/notifications", headers=h))["items"])
    assert requests.get(f"{API}/backups").status_code in (401, 403)


def test_a_connected_ai_cant_come_near():
    for k, v in {"MONGO_URL": "mongodb://127.0.0.1:1", "DB_NAME": "unused", "JWT_SECRET": "test-only", "CRED_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"1" * 32).decode()}.items():
        os.environ.setdefault(k, v)
    from ai_connector import AREAS, refusal
    full = {"access": "full", "manage_access": True, "read_secrets": True}
    assert AREAS["backups"] is None and all(refusal(p, m, full) for m, p in (("GET", "/api/backups"), ("GET", "/api/backups/x/file"), ("POST", "/api/backups/run"), ("PUT", "/api/backups/settings")))


def test_setting_it_up(sa):
    p = _page(sa)
    if not p["password"]["set"]:
        assert p["level"] == "off" and any(i["kind"] == "backup" for i in _ok(requests.get(f"{API}/notifications", headers=sa))["items"])
        assert "password" in _ok(requests.post(f"{API}/backups/run", headers=sa), 400)["detail"]
    post = lambda **b: requests.post(f"{API}/backups/password", headers=sa, json=b)      # noqa: E731
    assert post(password=BPW, login_password="wrong").status_code == 403
    assert "12" in _ok(post(password="short", login_password=PW), 400)["detail"]
    assert post(password="aaaaaaaaaaaaaaaa", login_password=PW).status_code == 400
    assert "sign in" in _ok(post(password=PW, login_password=PW), 400)["detail"]
    p = _ok(post(password=BPW, login_password=PW))
    assert p["password"]["set"] and p["password"]["key_id"] and BPW not in json.dumps(p) and "salt" not in json.dumps(p)
    # online storage is tried out before it's saved, and says what's wrong in words
    for change, words in (({"bucket": "nope"}, "no bucket called “nope”"), ({"key_id": "KEYNOBODY"}, "doesn't know this key ID"), ({"secret": "SECRETBAD"}, "doesn't belong to this key ID"),
                          ({"region": "eu-1"}, "another region: us-east-1"), ({"key_id": "KEYREAD", "secret": "SECRETREAD"}, "may not write"), ({"endpoint": "http://example.com"}, "should look like"),
                          ({"endpoint": ""}, "Add the address"), ({"bucket": ""}, "bucket's name"), ({"endpoint": "http://127.0.0.1:9"}, "couldn't be reached")):
        assert words in _save(sa, 400, store={**STORE, **change})["detail"], change
    assert not _page(sa)["store"]["on"]
    _email_on(sa, False)
    assert "Messages & payments" in _save(sa, 400, email={"on": True, "to": "owner@gmail.example"})["detail"]
    _email_on(sa)
    assert _save(sa, 400, email={"on": True, "to": "nobody"})["detail"]
    p = _save(sa, store=STORE, email={"on": True, "to": "owner@gmail.example"})
    assert p["store"]["on"] and p["store"]["can"] == {"write": True, "read": True, "delete": True} and p["store"]["secret_hint"] == "…GOOD" and "SECRETGOOD" not in json.dumps(p) and "secret_enc" not in json.dumps(p)
    assert requests.get(f"{S3}/_objects").json()["dot-backups"] == {}                                       # the try-out cleaned up after itself
    assert p["next_at"].endswith("T01:30:00+05:30")
    assert not any(i["kind"] == "backup" for i in _ok(requests.get(f"{API}/notifications", headers=sa))["items"])


def _mail():
    return [m for m in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if "owner@gmail.example" in str(m["to"])]


def test_a_backup_gets_out_and_opens(sa):
    p, r = _run(sa)
    assert r["status"] == "ok" and p["level"] == "good" and r["checked"] and r["here"] and r["inside"]["clients"] > 0 and r["inside"]["records"] > 100, r
    assert r["out"]["store"]["ok"] and r["out"]["email"]["ok"] and r["out"]["email"]["to"] == "owner@gmail.example"
    assert re.fullmatch(r"dotindot-backup-\d{4}-\d{2}-\d{2}-\d{4}\.dotbak", r["name"])
    # the same file in all three places
    f = requests.get(f"{API}/backups/{r['id']}/file", headers=sa)
    assert f.status_code == 200 and r["name"] in f.headers["content-disposition"] and len(f.content) == r["size"]
    there = requests.get(f"{S3}/_objects").json()["dot-backups"][f"dotindot/{r['name']}"]
    assert there["sha256"] == hashlib.sha256(f.content).hexdigest()
    m = message_from_string(_mail()[-1]["data"])
    part = next(x for x in m.walk() if x.get_filename())
    assert part.get_filename() == r["name"] and part.get_payload(decode=True) == f.content
    text = next(x for x in m.walk() if x.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert "clients" in text and BPW not in text and "Only your backup password opens the file" in text
    back = bf.read(io.BytesIO(f.content), password=BPW)
    assert back["docs"]["clients"] == r["inside"]["clients"] and back["docs"]["users"] == r["inside"]["people"] and "backup_runs" not in back["docs"] and back["secret"]["CRED_ENCRYPTION_KEY"]
    # opening it from the page: here and the copy in the storage
    ask = lambda rid=r["id"], **b: requests.post(f"{API}/backups/{rid}/check", headers=sa, json=b)      # noqa: E731
    assert _ok(ask(password=BPW.upper().replace("-", " ")))["inside"]["clients"] == r["inside"]["clients"]
    assert _ok(ask(password=BPW, where="store"))["has_key"] is True
    assert "isn't the password" in _ok(ask(password="something else 1"), 400)["detail"]
    assert ask(rid="nope", password=BPW).status_code == 404
    assert not [x for x in Path("/tmp/rig-backups").glob("look-*")]
    # twice within a minute is refused, not made twice
    assert requests.post(f"{API}/backups/run", headers=sa).status_code == 409


def test_a_place_that_fails_is_said_and_the_other_still_gets_it(sa):
    _next_minute()
    _save(sa, store={**STORE, "key_id": "KEYWRITE", "secret": "SECRETWRITE"})
    p = _page(sa)
    assert p["store"]["can"] == {"write": True, "read": False, "delete": False}                              # a key that can only write is fine, and safer
    requests.post(f"{S3}/_down/1")
    p, r = _run(sa)
    assert r["status"] == "partly" and "storage said no (503" in r["out"]["store"]["error"] and r["out"]["email"]["ok"] and p["level"] == "warn", r
    assert "may not read" in _ok(requests.post(f"{API}/backups/{r['id']}/check", headers=sa, json={"password": BPW, "where": "store"}), 400)["detail"]


def test_too_many_guesses(sa):
    """Whoever sits at an open screen can't try passwords for ever."""
    r = _page(sa)["runs"][0]
    codes = [requests.post(f"{API}/backups/{r['id']}/check", headers=sa, json={"password": f"wrong password {i}"}).status_code for i in range(8)]
    assert codes[-1] == 429 and 400 in codes


# ───────────────────────────── which copies stay ─────────────────────────────
@real
def test_nights_and_old_copies():
    out = _script("""
        from datetime import datetime, timedelta, timezone, date
        import backup as b
        t = lambda s: datetime.fromisoformat(s)
        assert b.night_of(t("2026-12-24T20:00:00+00:00")) == "2026-12-25" and b.night_of(t("2026-12-24T19:59:00+00:00")) == "2026-12-24"
        assert b.next_time(t("2026-12-24T20:00:00+00:00")) == "2026-12-26T01:30:00+05:30" and b.next_time(t("2026-12-24T19:00:00+00:00")) == "2026-12-25T01:30:00+05:30"
        today = date(2026, 12, 25)
        names = [f"dotindot/dotindot-backup-{(today - timedelta(days=n)).isoformat()}-0130.dotbak" for n in range(0, 500)] + ["dotindot/other.txt"]
        gone = b.old_ones(names, today)
        left = [n for n in names if n not in gone]
        assert "dotindot/other.txt" in left and len([n for n in left if n.endswith("dotbak")]) == 36 + 12, len(left)
        assert "dotindot/dotindot-backup-2026-11-01-0130.dotbak" in left and "dotindot/dotindot-backup-2026-11-02-0130.dotbak" in gone and "dotindot/dotindot-backup-2025-11-02-0130.dotbak" in gone
        old = [f"dotindot/dotindot-backup-2025-0{m}-01-0130.dotbak" for m in range(1, 6)]
        assert b.old_ones(old, today) == []            # the last few stay whatever their age
        print("fine")
    """)
    assert out.strip().endswith("fine")


@real
def test_the_page_opens_while_the_first_one_is_on_its_way():
    """The email is out and the upload still goes on: that moment of the very first backup gave an error instead of the page."""
    out = _script("""
        import asyncio
        import backup as b
        from database import db
        async def main():
            cfg = {**await b.settings(), "lock": {"key_id": "x", "public": "y"}, "email": {"on": True, "to": "owner@gmail.example"}}
            assert b.ready(cfg) and (await b.standing(cfg))["level"] == "warn"
            now = b._now().isoformat()
            await db.backup_runs.insert_one({"id": "one", "at": now, "status": "running", "step": "sending", "out": {"email": {"ok": True, "at": now, "to": "owner@gmail.example"}}})
            d = await b.standing(cfg)
            assert d["level"] == "warn" and d["last"] is None and d["out"] is None, d
            await db.backup_runs.update_one({"id": "one"}, {"$set": {"status": "ok"}})
            d = await b.standing(cfg)
            assert d["level"] == "good" and d["last"]["id"] == d["out"]["id"] == "one", d
            await db.client.drop_database(db.name)
        asyncio.run(main())
        print("fine")
    """)
    assert out.strip().endswith("fine")


# ───────────────────────────── every night, and bringing one back ─────────────────────────────
def _script(code, db="", **env):
    db = db or f"t48bk_{uuid.uuid4().hex[:8]}"
    e = {**os.environ, "MONGO_URL": MONGO, "DB_NAME": db, "JWT_SECRET": "x", "CRED_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"1" * 32).decode(), "DOT_RIG": "1", "BACKUP_DIR": f"/tmp/{db}-b",
         "UPLOAD_DIR": f"/tmp/{db}-u", "PRIVATE_FILES_DIR": f"/tmp/{db}-p", "WEBSITE_MEDIA_DIR": f"/tmp/{db}-m", **env}
    r = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=HERE, env=e, capture_output=True, text=True, timeout=180)
    for x in "bupm":
        shutil.rmtree(f"/tmp/{db}-{x}", ignore_errors=True)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-3000:]
    return r.stdout


NIGHTS = """
import asyncio, os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests
import backup, backup_file as bf
from auth import encrypt_secret
from database import db, client
S3 = "{s3}"
start = datetime(2026, 12, 24, 20, 0, 5, tzinfo=timezone.utc)      # 01:30 in India on the 25th
at = {{"now": start}}
backup._now = lambda: at["now"]

async def main():
    try:
        assert (await backup.nightly()) == {{"skipped": "not set up"}}
        await db.users.insert_one({{"id": "sa", "name": "Owner", "role": "super_admin", "is_active": True}})
        await db.clients.insert_many([{{"id": str(i), "name": "C"}} for i in range(3)])
        Path(os.environ["UPLOAD_DIR"]).mkdir(exist_ok=True); (Path(os.environ["UPLOAD_DIR"]) / "r.pdf").write_bytes(b"receipt")
        store = {{"on": True, "provider": "other", "endpoint": S3, "region": "us-east-1", "bucket": "small", "key_id": "KEYGOOD", "secret_enc": encrypt_secret("SECRETGOOD"), "prefix": os.environ["DB_NAME"] + "/"}}
        await db.settings.insert_one({{"id": "backups", "lock": bf.new_lock("k7mp-x2rd-9hqt-w4fn"), "store": store}})
        assert (await backup.standing())["level"] == "warn"
        # the storage is down three times: made once, sent again an hour later, then someone is told
        requests.post(S3 + "/_down/3")
        for n in range(3):
            at["now"] = start + timedelta(hours=n)
            assert (await backup.nightly()) == {{"status": "partly", "try": n + 1}}, n
            assert await db.inbox.count_documents({{}}) == (1 if n == 2 else 0)
        assert await db.backup_runs.count_documents({{}}) == 1 and (await db.backup_runs.find_one({{}}))["tries"] == 3
        note = await db.inbox.find_one({{}})
        assert "didn't get out" in note["title"] and note["link"] == "/settings/backups" and "503" in note["body"] and note["urgent"], note
        at["now"] = start + timedelta(hours=3)
        assert (await backup.nightly()) == {{"skipped": "tried"}} and (await backup.standing())["level"] == "bad"
        # the next nights go well, are made once each, and only the newest seven stay on the server
        for d in range(1, 10):
            at["now"] = start + timedelta(days=d)
            assert (await backup.nightly()) == {{"status": "ok", "try": 1}}, d
            at["now"] += timedelta(hours=1)
            assert (await backup.nightly()) == {{"skipped": "done"}}
        assert (await backup.standing())["level"] == "good"
        here = sorted(p.name for p in backup.folder().iterdir())
        assert len(here) == 7 and here[-1] == "dotindot-backup-2027-01-03-0130.dotbak", here
        assert await db.backup_runs.count_documents({{"here": True}}) == 7
        there = [k for k in requests.get(S3 + "/_objects").json()["small"] if k.startswith(store["prefix"])]
        assert len(there) == 9
        # weeks later only the first of the month and the last five weeks are left there
        at["now"] = start + timedelta(days=60)
        await backup.nightly()
        there = sorted(k[-23:-12] for k in requests.get(S3 + "/_objects").json()["small"] if k.startswith(store["prefix"]))
        assert len(there) == 10, there           # never down to the last few
        # a server that was off for two days shows red, and makes up for it whatever the time
        at["now"] = start + timedelta(days=63, hours=9)
        assert (await backup.standing())["level"] == "bad"
        assert (await backup.nightly())["status"] == "ok"
        # a backup cut off by a restart is marked, and doesn't count as tonight's
        at["now"] = start + timedelta(days=64)
        await backup._open_run("night", "")
        await backup.tidy_up()
        assert (await db.backup_runs.find_one({{"status": "failed"}}))["error"] == "The server restarted while it was being made"
        assert (await backup.nightly()) == {{"status": "ok", "try": 2}}
        # no room on the disk: said, not half made
        import shutil
        real, shutil.disk_usage = shutil.disk_usage, lambda p: type("U", (), {{"free": 10}})()
        at["now"] = start + timedelta(days=65)
        r = await backup.nightly()
        shutil.disk_usage = real
        assert r["status"] == "failed" and "disk is almost full" in (await db.backup_runs.find_one({{}}, sort=[("at", -1)]))["error"]
        print("fine")
    finally:
        await client.drop_database(os.environ["DB_NAME"])

asyncio.run(main())
"""


@real
def test_every_night():
    assert _script(NIGHTS.format(s3=S3)).strip().endswith("fine")


@real
def test_a_big_one_goes_by_email_without_the_files():
    assert _script("""
        import asyncio, os
        from datetime import datetime
        from pathlib import Path
        import backup, backup_file as bf, messaging
        from database import db, client
        sent = []
        async def fake(to, subject, title, html, text, **k):
            sent.append((to, subject, text, k["attachments"]))
            return {"status": "sent"}
        messaging.send_email = fake
        backup.EMAIL_MOST = 100_000
        async def main():
            try:
                await db.clients.insert_many([{"id": str(i), "name": "C"} for i in range(3)])
                up = Path(os.environ["UPLOAD_DIR"]); up.mkdir(exist_ok=True); (up / "photo.jpg").write_bytes(os.urandom(300_000))
                await db.settings.insert_one({"id": "backups", "lock": bf.new_lock("a password of mine"), "email": {"on": True, "to": "me@x.in"}})
                run = await backup._work(await backup._open_run("hand", "Me"))
                assert run["status"] == "ok" and run["out"]["email"]["light"] and run["size"] > 300_000, run
                name, data, _ = sent[0][3][0]
                assert name.endswith("-data.dotbak") and len(data) < 100_000 and "left out" in sent[0][2]
                import io
                back = bf.read(io.BytesIO(data), password="a password of mine")
                assert back["docs"]["clients"] == 3 and back["files"] == {}
                assert [p.name for p in backup.folder().iterdir()] == [run["name"]]          # the small one was only for the email
                backup.EMAIL_MOST = 10
                backup._now = lambda real=backup._now: real().replace(minute=(real().minute + 5) % 60)
                run = await backup._work(await backup._open_run("hand", "Me"))
                assert run["status"] == "partly" and "too big for an email. Add online storage." in run["error"]
                print("fine")
            finally:
                await client.drop_database(os.environ["DB_NAME"])
        asyncio.run(main())
    """).strip().endswith("fine")


@real
def test_bringing_it_back(sa, tmp_path):
    """The whole way: the file from the app, into a new database, record for record; and never over data that's there."""
    import pymongo
    runs = [r for r in _page(sa)["runs"] if r["here"]]
    f = tmp_path / runs[0]["name"]
    f.write_bytes(requests.get(f"{API}/backups/{runs[0]['id']}/file", headers=sa).content)
    name = f"t48back_{uuid.uuid4().hex[:8]}"
    env = {**os.environ, "BACKUP_PASSWORD": BPW, "UPLOAD_DIR": str(tmp_path / "u"), "PRIVATE_FILES_DIR": str(tmp_path / "p"), "WEBSITE_MEDIA_DIR": str(tmp_path / "m"), "DOTINDOT_ENV": str(tmp_path / ".env")}
    for k in ("MONGO_URL", "DB_NAME", "CRED_ENCRYPTION_KEY"):
        env.pop(k, None)
    (tmp_path / ".env").write_text(f"MONGO_URL={MONGO}\nDB_NAME={name}\nCRED_ENCRYPTION_KEY=another\nJWT_SECRET=keep-me\n")

    def go(*args, stdin="", **more):
        return subprocess.run([sys.executable, "restore_backup.py", str(f), *args], cwd=HERE, env={**env, **more}, capture_output=True, text=True, timeout=120, input=stdin)
    mc = pymongo.MongoClient(MONGO)
    try:
        r = go("--check")
        assert r.returncode == 0 and "Nothing was changed." in r.stdout and "clients:" in r.stdout and name not in mc.list_database_names(), r.stdout + r.stderr
        r = go("--check", BACKUP_PASSWORD="not this one 12")
        assert r.returncode == 1 and "isn't the password" in r.stdout
        r = go(stdin="y\n")
        assert r.returncode == 0 and "are back in" in r.stdout, r.stdout + r.stderr
        back = bf.read(open(f, "rb"), password=BPW)
        d = mc[name]
        assert {n: d[n].count_documents({}) for n in back["docs"]} == back["docs"] and set(d.list_collection_names()) == set(back["docs"])
        assert sorted(x["id"] for x in d.clients.find({}, {"id": 1}))[:5] and d.users.find_one({"email": "admin@dotindot.in"})["password_hash"].startswith("$2")
        envs = (tmp_path / ".env").read_text()
        assert f"CRED_ENCRYPTION_KEY={back['secret']['CRED_ENCRYPTION_KEY']}" in envs and "another" not in envs and "JWT_SECRET=keep-me" in envs and list(tmp_path.glob(".env.before-restore-*"))
        # data is there now: left alone unless told, and then only with the database's name
        d.clients.insert_one({"id": "new-one"})
        r = go()
        assert r.returncode == 1 and "already has data" in r.stdout and d.clients.find_one({"id": "new-one"})
        r = go("--replace", stdin="no\n")
        assert r.returncode == 1 and d.clients.find_one({"id": "new-one"})
        r = go("--replace", stdin=f"{name}\n")
        assert r.returncode == 0 and not d.clients.find_one({"id": "new-one"}) and d.clients.count_documents({}) == back["docs"]["clients"], r.stdout + r.stderr
        # a damaged file changes nothing
        f.write_bytes(f.read_bytes()[:-50])
        d.clients.insert_one({"id": "still-here"})
        r = go("--replace", "--yes")
        assert r.returncode == 1 and "missing" in r.stdout and d.clients.find_one({"id": "still-here"})
    finally:
        mc.drop_database(name)


def test_switching_it_off(sa):
    p = _save(sa, store={"on": False, "provider": "other"}, email={"on": False, "to": ""})
    assert p["level"] == "off" and p["next_at"] is None and p["store"]["secret_set"]
    _email_on(sa, False)
