"""v4.8 — The welcome form: a client fills in one private link, what they give lands in the right place, passwords go straight into the password manager and
never come back out, nothing of ours leaks to them, and nobody of another location gets near it."""
import base64
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
for _k, _v in {"MONGO_URL": "mongodb://127.0.0.1:1", "DB_NAME": "unused", "JWT_SECRET": "test-only", "CRED_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"1" * 32).decode()}.items():
    os.environ.setdefault(_k, _v)

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
STUB = f"{BASE_URL}/stub"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
GST = "33AAPFU0939F1Z2"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 300


def _login(email, pw=PW):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:600]}"
    return r.json()


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


def _client(sa, name="Kavin Mills", **kw):
    return _ok(requests.post(f"{API}/clients", headers=sa, json={"name": f"{name} {TAG} {uuid.uuid4().hex[:3]}", "notes": "SECRET-NOTE pays late", **kw}))


def _send(sa, c, code=200, **kw):
    return _ok(requests.post(f"{API}/welcome-forms", headers=sa, json={"client_id": c["id"], "name": "INTERNAL business audit", "parts": ["business", "people", "billing", "brand", "accounts", "questions"],
                                                                       "accounts": ["instagram", "domain", "other"], "questions": [{"text": "Which pages do you need?", "text_ta": "என்ன பக்கங்கள்?"}], **kw}), code)


def _get(sa, fid):
    return _ok(requests.get(f"{API}/welcome-forms/{fid}", headers=sa))


def _link(d):
    return f"{API}/share{d['form']['path']}"


def _part(link, part, values, code=200):
    return _ok(requests.put(f"{link}/{part}", json={"values": values}), code)


def _record(sa, c):
    return _ok(requests.get(f"{API}/clients/{c['id']}", headers=sa))


# ───────────────────────────── reading what they typed ─────────────────────────────
@pytest.mark.parametrize("g, good", [("27AAPFU0939F1ZV", True), ("29AAGCB7383J1Z4", True), (GST, True), ("27AAPFU0939F1ZX", False), ("27AAPFU0939F1Z", False), ("99AAPFU0939F1ZV", False), ("", False), ("27aapfu0939f1zv", False)])
def test_a_slip_in_a_gstin_is_noticed(g, good):
    from welcome import gstin_ok
    assert gstin_ok(g) is good


def test_wrong_entries_by_field():
    from welcome import read_part
    q = [{"id": "n1", "type": "number"}, {"id": "d1", "type": "date"}, {"id": "y1", "type": "yesno"}, {"id": "c1", "type": "choice", "options": ["A", "B"]}, {"id": "l1", "type": "long"}]
    f = {"questions": q, "accounts": ["instagram"]}
    assert read_part(f, "business", {"name": " "})[1] == {"name": "need"}
    assert read_part(f, "people", {"main": {"name": "Kavin", "phone": "123", "email": "x@y"}, "second": {"email": "a@b.in"}})[1] == {"main.phone": "phone", "main.email": "email", "second.name": "need"}
    assert read_part(f, "billing", {"registered": "yes", "gstin": ""})[1] == {"gstin": "need"} and read_part(f, "billing", {"registered": "yes", "gstin": "27AAPFU0939F1ZX", "pin": "638"})[1] == {"gstin": "gstin", "pin": "pin"}
    got, bad = read_part(f, "billing", {"registered": "yes", "gstin": " 27 aapfu-0939f1zv ", "state_code": "33", "pin": "638 001", "evil": "x"})
    assert not bad and got["gstin"] == "27AAPFU0939F1ZV" and got["state_code"] == "27" and got["pin"] == "638001" and "evil" not in got
    assert read_part(f, "billing", {"registered": "no", "gstin": "27AAPFU0939F1ZV"})[0]["gstin"] == ""
    got, bad = read_part(f, "questions", {"n1": "₹ 1,25,000", "d1": "2027-01-15", "y1": "maybe", "c1": "C", "l1": "a\r\nb", "zz": "x"})
    assert not bad and got == {"n1": "125000", "d1": "2027-01-15", "l1": "a\nb"}
    assert read_part(f, "questions", {"n1": "many", "d1": "2027-02-31"})[1] == {"n1": "number", "d1": "date"}
    assert read_part(f, "business", {"name": "X Y", "website": "kavinmills.in"})[0]["website"] == "https://kavinmills.in"


def test_a_pasted_list_becomes_questions():
    from welcome import read_questions
    q = read_questions(["1. What do you sell?", "", {"text": "Pick one", "type": "choice", "options": ["A", "A", ""]}, {"id": "keepme1", "text": "Old", "type": "yesno"}, {"text": "Two", "type": "choice", "options": ["A", "B"], "options_ta": ["அ"]}, 7])
    assert [x["type"] for x in q] == ["long", "short", "yesno", "choice"] and q[2]["id"] == "keepme1" and q[3]["options_ta"] == [] and len({x["id"] for x in q}) == 4
    assert len(read_questions([f"Question {i}" for i in range(500)])) == 120


def test_the_ready_made_questions_are_whole():
    from welcome_questions import ACCOUNTS, SETS
    for key, (name, rows) in SETS.items():
        for q in rows:
            assert q["text"] and re.search(r"[\u0b80-\u0bff]", q["text_ta"]) and q["type"] in ("short", "long", "number", "choice") and len(q["options"]) == len(q["options_ta"]) and (q["type"] == "choice") == bool(q["options"]), (key, q)
    assert all(re.search(r"[\u0b80-\u0bff]", v[1]) for v in ACCOUNTS.values())


# ───────────────────────────── the whole way ─────────────────────────────
def test_from_the_link_to_the_client_record(sa):
    c = _client(sa, contacts=[{"name": "Kavin R", "phone": "", "email": "kavin@old.in", "role": "Main contact"}], city="")
    d = _send(sa, c, message="As we discussed.", lang="ta")
    assert d["form"]["status"] == "sent" and not d["ask"]["sent"] and d["ask"]["wa_link"].startswith("https://wa.me/") and "%E0%AE" in d["ask"]["wa_link"]          # the message is in Tamil
    assert "open form already" in _send(sa, c, 409)["detail"]
    link, fid = _link(d), d["form"]["id"]
    p = _ok(requests.get(link))
    text = json.dumps(p, ensure_ascii=False)
    assert p["client"] == c["name"] and p["parts"] == ["business", "people", "billing", "brand", "accounts", "questions"] and p["message"] == "As we discussed." and p["lang"] == "ta" and p["start"]["people"]["main"]["email"] == "kavin@old.in"
    for ours in ("INTERNAL", "SECRET-NOTE", "Arjun", "created_by", "branch", fid, c["id"], "asked_at"):
        assert ours not in text, ours
    assert _get(sa, fid)["status"] == "sent"                                     # looking at it doesn't count as opened…
    _ok(requests.post(f"{link}/open"))
    assert _get(sa, fid)["status"] == "opened"                                   # …the client's page says so itself
    # one part after the other; wrong entries come back by field and save nothing
    assert _part(link, "people", {"main": {"name": "Kavin R", "phone": "12"}}, 400)["problems"] == {"main.phone": "phone"} and "people" not in _get(sa, fid)["answers"]
    _part(link, "business", {"name": c["name"].upper(), "about": "Cotton yarn", "city": "Erode", "state_code": "33"})
    _part(link, "people", {"main": {"name": "Kavin R", "role": "Owner", "phone": "98430 12345", "email": "kavin@new.in"}, "second": {"name": "Meena", "role": "Accounts", "phone": "9843099999"}})
    r = _part(link, "billing", {"registered": "yes", "gstin": GST.lower(), "legal_name": "Kavin Mills LLP", "address": "12 Main Road", "city": "Erode", "pin": "638001", "email": "bills@kavin.in"})
    assert r["status"] == "started" and r["answers"]["billing"]["gstin"] == GST and r["done_parts"] == ["business", "people", "billing"]
    prog = _get(sa, fid)["progress"]
    assert prog["done"] == 3 and prog["parts"] == 6 and prog["next"] == "Your brand" and prog["questions"] == 1
    _part(link, "brand", {"colours": "Orange", "likes": "zoho.com"})
    qid = p["questions"][0]["id"]
    _part(link, "questions", {qid: "Home, About, Products"})
    _ok(requests.post(f"{link}/done", json={"name": "Kavin R"}))
    # empty fields of the client are filled in, what differs is only shown
    got, one = _record(sa, c), _get(sa, fid)
    assert got["name"] == c["name"] and got["city"] == "Erode" and got["state"] == "Tamil Nadu"
    assert got["contacts"][0]["phone"] == "98430 12345" and got["contacts"][0]["email"] == "kavin@old.in" and got["contacts"][0]["role"] in ("Main contact", "Owner") and got["contacts"][1]["name"] == "Meena"
    assert got["billing"]["gstin"] == GST and got["billing"]["company"] == "Kavin Mills LLP" and got["billing"]["address"] == "12 Main Road, 638001" and got["billing"]["state_code"] == "33"
    state = {r["key"]: r["state"] for r in one["compare"]}
    assert one["status"] == "done" and one["done_by"] == "Kavin R" and state["contact.email"] == "differs" and state["name"] == "same" and state["billing.gstin"] == "same" and state["second"] == "same", state
    assert one["answers"]["questions"][qid] == "Home, About, Products" and one["name"] == "INTERNAL business audit"
    bell = [i for i in _ok(requests.get(f"{API}/notifications", headers=sa))["items"] if f"/clients/welcome/{fid}" == i["link"]]
    assert bell and "filled in the welcome form" in bell[0]["title"] and "Email differs from ours" in bell[0]["sub"], bell
    # somebody decides about the difference
    r = _ok(requests.post(f"{API}/welcome-forms/{fid}/use", headers=sa, json={"use": ["contact.email"]}))
    assert _record(sa, c)["contacts"][0]["email"] == "kavin@new.in" and next(x for x in r["compare"] if x["key"] == "contact.email")["state"] == "same"
    # they can still correct something; it's only shown, because the field isn't empty any more
    _part(link, "people", {"main": {"name": "Kavin R", "phone": "9000000001", "email": "kavin@new.in"}})
    _ok(requests.post(f"{link}/done", json={}))
    r = _get(sa, fid)
    assert next(x for x in r["compare"] if x["key"] == "contact.phone")["state"] == "differs" and _record(sa, c)["contacts"][0]["phone"] == "98430 12345"
    r = _ok(requests.post(f"{API}/welcome-forms/{fid}/use", headers=sa, json={"keep": ["contact.phone"]}))
    assert next(x for x in r["compare"] if x["key"] == "contact.phone")["state"] == "kept"
    # closed: the link shows nothing any more
    _ok(requests.post(f"{API}/welcome-forms/{fid}/close", headers=sa))
    gone = _ok(requests.get(link))
    assert gone["status"] == "closed" and set(gone) == {"status", "company"} and _part(link, "brand", {}, 410)
    assert requests.get(f"{API}/share/welcome/nothing-like-this-token").status_code == 404
    assert [f["id"] for f in _ok(requests.get(f"{API}/welcome-forms", headers=sa, params={"client_id": c["id"]}))["forms"]] == [fid]


def test_passwords_go_in_and_never_come_out(sa):
    c = _client(sa, "Login Shop")
    d = _send(sa, c)
    link, fid, secret = _link(d), d["form"]["id"], f"insta-pass-{TAG}"
    r = _part(link, "accounts", {"instagram": {"have": "yes", "username": "@kavinmills", "password": secret, "note": "Ask before posting"}, "domain": {"have": "no"}, "other": {"have": "later"}, "twitter": {"have": "yes", "password": "x"}})
    assert r["answers"]["accounts"]["instagram"] == {"have": "yes", "link": "", "username": "@kavinmills", "note": "Ask before posting", "saved": True} and "twitter" not in r["answers"]["accounts"]
    for where in (r, _ok(requests.get(link)), _get(sa, fid), _ok(requests.get(f"{API}/welcome-forms", headers=sa)), _ok(requests.get(f"{API}/passwords", headers=sa, params={"client": c["id"]}))):
        assert secret not in json.dumps(where) and "password_encrypted" not in json.dumps(where)
    e = _ok(requests.get(f"{API}/passwords", headers=sa, params={"client": c["id"]}))
    assert len(e) == 1 and e[0]["name"] == f"{c['name']}: Instagram" and e[0]["username"] == "@kavinmills" and e[0]["has_password"] and e[0]["login_url"] == "https://www.instagram.com" and e[0]["change_status"] == "unknown"
    assert _ok(requests.post(f"{API}/passwords/{e[0]['id']}/reveal", headers=sa, json={"login_password": PW}))["password"] == secret
    # saving the part again without typing the password keeps it; a new one replaces it; taking the login back removes it
    r = _part(link, "accounts", {"instagram": {"have": "yes", "username": "@kavin.mills", "password": ""}})
    assert r["answers"]["accounts"]["instagram"]["saved"]
    e2 = _ok(requests.get(f"{API}/passwords", headers=sa, params={"client": c["id"]}))
    assert len(e2) == 1 and e2[0]["id"] == e[0]["id"] and e2[0]["username"] == "@kavin.mills"
    assert _ok(requests.post(f"{API}/passwords/{e[0]['id']}/reveal", headers=sa, json={"login_password": PW}))["password"] == secret
    _part(link, "accounts", {"instagram": {"have": "yes", "username": "@kavin.mills", "password": "another one"}})
    assert _ok(requests.post(f"{API}/passwords/{e[0]['id']}/reveal", headers=sa, json={"login_password": PW}))["password"] == "another one"
    assert _get(sa, fid)["progress"]["logins"] == 1
    r = _part(link, "accounts", {"instagram": {"have": "no"}})
    assert not r["answers"]["accounts"]["instagram"]["saved"] and _ok(requests.get(f"{API}/passwords", headers=sa, params={"client": c["id"]})) == []


def test_files(sa):
    c = _client(sa, "Brand House")
    d = _send(sa, c)
    link, fid = _link(d), d["form"]["id"]

    def up(name, data, kind="file", code=200):
        return _ok(requests.post(f"{link}/files", files={"file": (name, data)}, data={"kind": kind}), code)
    a = up("லோகோ final.png", PNG, "logo")
    svg = up("mark.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
    assert up("virus.exe", b"MZ" + b"0" * 100, code=400)["detail"] == "type" and up("fake.png", b"MZ" + b"0" * 100, code=400)["detail"] == "broken" and up("empty.pdf", b"", code=400)["detail"] == "broken"
    assert up("big.pdf", b"%PDF" + b"0" * (15 << 20), code=400)["detail"] == "size"
    one = _get(sa, fid)
    assert [f["name"] for f in one["files"]] == ["லோகோ final.png", "mark.svg"] and [f["picture"] for f in one["files"]] == [True, False] and "path" not in json.dumps(one["files"])
    r = requests.get(f"{API}/welcome-forms/{fid}/files/{a['id']}", headers=sa)
    assert r.content == PNG and r.headers["content-type"] == "image/png" and r.headers["content-disposition"].startswith("attachment")
    r = requests.get(f"{API}/welcome-forms/{fid}/files/{svg['id']}", headers=sa)
    assert r.headers["content-type"] == "application/octet-stream" and r.headers["x-content-type-options"] == "nosniff"                    # a drawing with a script never runs as a page
    assert requests.get(f"{API}/welcome-forms/{fid}/files/{a['id']}").status_code == 401
    for i in range(13):
        up(f"p{i}.png", PNG)
    assert up("one-more.png", PNG, code=400)["detail"] == "many"
    assert requests.delete(f"{link}/files/{a['id']}").status_code == 200 and requests.get(f"{API}/welcome-forms/{fid}/files/{a['id']}", headers=sa).status_code == 404


def test_changing_the_questions_keeps_the_answers(sa):
    c = _client(sa, "Question Co")
    d = _send(sa, c, parts=["questions"], accounts=[], questions=[{"text": f"Question {i}?"} for i in range(1, 4)])
    link, fid = _link(d), d["form"]["id"]
    q = _ok(requests.get(link))["questions"]
    _part(link, "questions", {q[0]["id"]: "One", q[1]["id"]: "Two"})
    one = _get(sa, fid)
    assert one["progress"]["answered"] == 2 and one["progress"]["questions"] == 3 and one["progress"]["next"] == ""
    assert _ok(requests.put(f"{link}/questions", json={"values": {q[0]["id"]: "One", q[1]["id"]: "Two"}, "more": True}))["done_parts"] == ["questions"]
    r = _ok(requests.put(f"{API}/welcome-forms/{fid}", headers=sa, json={"name": "X", "parts": ["questions"], "questions": [one["questions"][1], {"text": "A new one?"}]}))
    assert r["progress"]["next"] == "Our questions" and r["progress"]["answered"] == 1 and r["answers"]["questions"][q[1]["id"]] == "Two"
    assert "at least one part" in _ok(requests.put(f"{API}/welcome-forms/{fid}", headers=sa, json={"parts": ["questions"], "questions": []}), 400)["detail"]
    assert _part(link, "business", {"name": "X"}, 404)["detail"]                                             # a part this form doesn't have
    assert _ok(requests.put(f"{link}/questions", json={"values": {q[1]["id"]: "Two, really"}, "more": True}))["done_parts"] == [] and _get(sa, fid)["progress"]["next"] == "Our questions"      # one page of many
    c2 = _client(sa, "Empty Co")
    link2 = _link(_send(sa, c2))
    assert "at least one part" in _ok(requests.post(f"{link2}/done", json={}), 400)["detail"]


def test_sending_by_email_and_what_the_message_says(sa):
    _ok(requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": True, "host": "127.0.0.1", "port": 8025, "security": "none", "from_name": "Dotindot Creative", "from_email": "accounts@dotindot.in"}))
    to = f"owner-{TAG}@kavin.example"
    c = _client(sa, "Mail Mills", contacts=[{"name": "Selvi K", "phone": "9843011111", "email": to}])
    d = _send(sa, c, channels=["email", "whatsapp"], message="Call me if anything is unclear.")
    assert d["ask"]["sent"] and d["ask"]["to"] == [to]
    from email import message_from_string
    m = message_from_string([x for x in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if to in str(x["to"])][-1]["data"])
    body = next(x for x in m.walk() if x.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert "Hello Selvi," in body and f"/app{d['form']['path']}" in body and "Call me if anything is unclear." in body and "INTERNAL" not in body
    assert _ok(requests.post(f"{API}/welcome-forms/{d['form']['id']}/send", headers=sa, json={"channels": ["email"]}))["sent"]
    _ok(requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": False, "host": "127.0.0.1", "port": 8025, "security": "none", "from_name": "Dotindot Creative", "from_email": "accounts@dotindot.in"}))


def test_remembering_the_set_up(sa):
    s = _ok(requests.get(f"{API}/welcome-forms/setup", headers=sa))
    assert s["start"]["parts"] and {x["key"] for x in s["sets"]} >= {"website", "shop", "software", "social", "ads"} and s["translate"] in (True, False)
    c = _client(sa, "Remember Co")
    _send(sa, c, parts=["business", "questions"], accounts=[], message="Hi again", remember=True)
    s = _ok(requests.get(f"{API}/welcome-forms/setup", headers=sa))["start"]
    assert s["parts"] == ["business", "questions"] and s["message"] == "Hi again" and s["questions"][0]["text"] == "Which pages do you need?"
    if not _ok(requests.get(f"{API}/welcome-forms/setup", headers=sa))["translate"]:
        assert "No AI provider" in _ok(requests.post(f"{API}/welcome-forms/translate", headers=sa, json={"texts": ["What do you sell?"]}), 400)["detail"]


# ───────────────────────────── who may ─────────────────────────────
def test_who_may(sa):
    c = _client(sa, "Private Co")
    d = _send(sa, c)
    fid = d["form"]["id"]
    emp = _login("employee@dotindot.in")
    for m, p in (("GET", "/welcome-forms"), ("GET", f"/welcome-forms/{fid}"), ("POST", "/welcome-forms"), ("POST", f"/welcome-forms/{fid}/close")):
        assert requests.request(m, f"{API}{p}", headers=emp, json={"client_id": c["id"]}).status_code == 403, p
    fin = _login("finance@dotindot.in")                                                   # finance sees clients but doesn't change them
    assert requests.get(f"{API}/welcome-forms/{fid}", headers=fin).status_code == 200 and requests.post(f"{API}/welcome-forms/{fid}/close", headers=fin, json={}).status_code == 403
    # somebody of another location neither sees nor opens it
    places = _ok(requests.get(f"{API}/locations/branch-options", headers=sa))
    here, there = places[0]["id"], places[1]["id"]
    c1 = _client(sa, "Placed Co", branch_id=here)
    f1 = _send(sa, c1)["form"]["id"]
    mail = f"pm-{TAG}@dotindot.test"
    u = _ok(requests.post(f"{API}/users", headers=sa, json={"name": "Other Place", "email": mail, "password": "Strong@Pass2026", "role": "pm"}))
    _ok(requests.put(f"{API}/access/users/{u['id']}/branches", headers=sa, json={"assignments": [{"branch_id": there, "branch_role": "manager"}]}))
    pm = _login(mail, "Strong@Pass2026")
    assert f1 not in [x["id"] for x in _ok(requests.get(f"{API}/welcome-forms", headers=pm))["forms"]]
    for m, p, b in (("GET", f"/welcome-forms/{f1}", None), ("POST", f"/welcome-forms/{f1}/close", {}), ("POST", "/welcome-forms", {"client_id": c1["id"], "parts": ["business"]})):
        assert requests.request(m, f"{API}{p}", headers=pm, json=b).status_code == 403, p
    requests.delete(f"{API}/users/{u['id']}", headers=sa)


def test_not_for_a_connected_ai():
    from ai_connector import area_of, refusal
    full = {"access": "full", "manage_access": True, "read_secrets": True}
    assert area_of("/api/welcome-forms") == "clients" and refusal("/api/welcome-forms", "GET", full) is None
    assert all(refusal(p, "POST", full) for p in ("/api/welcome-forms", "/api/welcome-forms/x/send", "/api/welcome-forms/x/use"))
    assert refusal("/api/share/welcome/tok/business", "PUT", {"access": "read"})


def test_old_links_end_by_themselves():
    from routes_welcome import _over
    ago = lambda d: (datetime.now(timezone.utc) - timedelta(days=d)).isoformat()      # noqa: E731
    assert not _over({"status": "done", "done_at": ago(13), "created_at": ago(40)}) and _over({"status": "done", "done_at": ago(15), "created_at": ago(40)})
    assert not _over({"status": "started", "created_at": ago(170)}) and _over({"status": "sent", "created_at": ago(181)}) and not _over({"status": "started", "created_at": ago(400), "reopened_at": ago(2)}) and _over({"status": "closed", "created_at": ago(1)})


def test_deleting_the_client_takes_the_form_and_keeps_the_logins(sa):
    c = _client(sa, "Goodbye Co")
    d = _send(sa, c)
    link = _link(d)
    _part(link, "accounts", {"domain": {"have": "yes", "username": "godaddy", "password": "x1"}})
    pid = _ok(requests.get(f"{API}/passwords", headers=sa, params={"client": c["id"]}))[0]["id"]
    _ok(requests.delete(f"{API}/clients/{c['id']}", headers=sa))
    assert requests.get(link).status_code == 404 and requests.get(f"{API}/welcome-forms/{d['form']['id']}", headers=sa).status_code == 404
    assert pid in [e["id"] for e in _ok(requests.get(f"{API}/passwords", headers=sa))]
