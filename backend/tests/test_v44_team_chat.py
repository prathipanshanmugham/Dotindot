"""v4.4 — Team chat: direct and group messages, channels, @mentions, unread counts, long-poll updates, meeting links, privacy."""
import base64
import json
import os
import sys
import threading
import time
import uuid

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "x")
os.environ.setdefault("JWT_SECRET", "x")
if "CRED_ENCRYPTION_KEY" not in os.environ:
    from cryptography.fernet import Fernet
    os.environ["CRED_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
STUB = f"{BASE_URL}/stub"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PW}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def team(sa):
    made = []

    def mk(key, role="employee"):
        email = f"t44.{key}.{TAG}@example.com"
        name = f"T44 {key.title()} {TAG}"
        r = requests.post(f"{API}/users", headers=sa, json={"name": name, "email": email, "password": PW, "role": role})
        assert r.status_code == 200, r.text
        made.append(r.json()["id"])
        return {"id": r.json()["id"], "name": name, "h": _login(email)}

    t = {"ann": mk("ann"), "ben": mk("ben", "sales"), "cat": mk("cat")}
    yield t
    for uid in made:
        requests.delete(f"{API}/users/{uid}", headers=sa)


def boot(p):
    r = requests.get(f"{API}/team-chat/bootstrap", headers=p["h"])
    assert r.status_code == 200, r.text
    return r.json()


def updates(p, after, wait=0, **kw):
    r = requests.get(f"{API}/team-chat/updates", headers=p["h"], params={"after": after, "wait": wait, **kw}, timeout=40)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def dm(team):
    ann, ben = team["ann"], team["ben"]
    r = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "direct", "member_ids": [ben["id"]]})
    assert r.status_code == 200, r.text
    return r.json()


def test_everyone_is_in_general_and_sees_the_team(team):
    d = boot(team["ann"])
    names = {p["name"] for p in d["people"]}
    assert {team["ben"]["name"], team["cat"]["name"]} <= names
    general = [c for c in d["conversations"] if c.get("everyone")]
    assert len(general) == 1 and general[0]["name"] == "general" and general[0]["member"]


def test_direct_message_unread_mention_and_read(team, dm):
    ann, ben = team["ann"], team["ben"]
    again = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "direct", "member_ids": [ben["id"], ann["id"]]}).json()
    assert again["id"] == dm["id"]                                       # one conversation per set of people
    before = boot(ben)["cursor"]
    sent = requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"],
                         json={"text": f"Hi @{ben['name']}, can you call the client?", "mentions": [ben["id"], "not-a-member"]})
    assert sent.status_code == 200, sent.text
    m = sent.json()
    assert m["mentions"] == [ben["id"]] and m["author_id"] == ann["id"] and m["seq"] > before
    u = requests.get(f"{API}/team-chat/unread", headers=ben["h"]).json()
    assert u["unread"] >= 1 and u["mentions"] >= 1
    news = updates(ben, before)
    assert m["id"] in [x["id"] for x in news["messages"]] and news["cursor"] >= m["rev"]
    conv = next(c for c in news["conversations"] if c["id"] == dm["id"])
    assert conv["unread"] == 1 and conv["mentions"] == 1 and conv["last_text"].startswith("Hi @")
    assert requests.post(f"{API}/team-chat/conversations/{dm['id']}/read", headers=ben["h"], json={"seq": m["seq"]}).status_code == 200
    mine = next(c for c in boot(ben)["conversations"] if c["id"] == dm["id"])
    assert mine["unread"] == 0 and mine["read_seq"] == m["seq"]
    theirs = next(c for c in boot(ann)["conversations"] if c["id"] == dm["id"])
    assert theirs["reads"][ben["id"]] == m["seq"]                       # ann sees "Seen"


def test_long_poll_answers_when_a_message_arrives(team, dm):
    ann, ben = team["ann"], team["ben"]
    cur = boot(ben)["cursor"]
    t0 = time.time()
    quiet = updates(ben, cur, wait=2)
    assert all(m["rev"] <= cur for m in quiet["messages"]) and 1.5 <= time.time() - t0 < 8   # nothing new (a short look-back repeats a few)
    got = {}
    th = threading.Thread(target=lambda: got.update(updates(ben, cur, wait=15)))
    th.start()
    time.sleep(1.0)
    t1 = time.time()
    requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"], json={"text": "ping"})
    th.join(20)
    assert time.time() - t1 < 6, "the waiting request should answer as soon as the message is saved"
    assert "ping" in [x["text"] for x in got["messages"]]


def test_only_the_author_edits_and_admins_cant_read_direct_messages(team, dm, sa):
    ann, ben = team["ann"], team["ben"]
    m = requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"], json={"text": "draft text"}).json()
    assert requests.put(f"{API}/team-chat/messages/{m['id']}", headers=ben["h"], json={"text": "hacked"}).status_code == 403
    assert requests.delete(f"{API}/team-chat/messages/{m['id']}", headers=ben["h"]).status_code == 403
    e = requests.put(f"{API}/team-chat/messages/{m['id']}", headers=ann["h"], json={"text": "final text"})
    assert e.status_code == 200 and e.json()["text"] == "final text" and e.json()["edited_at"] and e.json()["rev"] > m["rev"]
    assert requests.delete(f"{API}/team-chat/messages/{m['id']}", headers=ann["h"]).status_code == 200
    rows = requests.get(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ben["h"]).json()["messages"]
    gone = next(x for x in rows if x["id"] == m["id"])
    assert gone["deleted"] and gone["text"] == ""
    assert requests.get(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=sa).status_code == 404
    assert requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"], json={"text": "   "}).status_code == 400
    assert requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"], json={"text": "x" * 4001}).status_code == 400


def test_public_and_private_channels(team):
    ann, ben, cat = team["ann"], team["ben"], team["cat"]
    pub = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "channel", "name": f"T44 Pub {TAG}", "topic": "Testing"})
    assert pub.status_code == 200, pub.text
    pub = pub.json()
    assert pub["name"] == f"t44-pub-{TAG}" and pub["admins"] == [ann["id"]]
    assert requests.post(f"{API}/team-chat/conversations", headers=ben["h"], json={"kind": "channel", "name": f"t44-pub-{TAG}"}).status_code == 400
    listed = {c["id"]: c for c in requests.get(f"{API}/team-chat/channels", headers=ben["h"]).json()}
    assert pub["id"] in listed and not listed[pub["id"]]["member"]
    assert requests.get(f"{API}/team-chat/conversations/{pub['id']}/messages", headers=ben["h"]).status_code == 200    # read before joining
    assert requests.post(f"{API}/team-chat/conversations/{pub['id']}/messages", headers=ben["h"], json={"text": "hi"}).status_code == 403
    assert requests.post(f"{API}/team-chat/conversations/{pub['id']}/join", headers=ben["h"]).json()["member"]
    assert requests.post(f"{API}/team-chat/conversations/{pub['id']}/messages", headers=ben["h"], json={"text": "hello all"}).status_code == 200
    assert requests.post(f"{API}/team-chat/conversations/{pub['id']}/members", headers=ben["h"], json={"remove": [ann["id"]]}).status_code == 403
    cur = boot(ben)["cursor"]
    assert requests.post(f"{API}/team-chat/conversations/{pub['id']}/members", headers=ann["h"], json={"remove": [ben["id"]]}).status_code == 200
    requests.post(f"{API}/team-chat/conversations/{pub['id']}/messages", headers=ann["h"], json={"text": "after ben left"})
    news = updates(ben, cur)
    gone = next(c for c in news["conversations"] if c["id"] == pub["id"])
    assert gone == {"id": pub["id"], "member": False, "rev": gone["rev"]}           # nothing of what's said there now
    assert "after ben left" not in [m["text"] for m in news["messages"]]

    priv = requests.post(f"{API}/team-chat/conversations", headers=ann["h"],
                         json={"kind": "channel", "name": f"t44-priv-{TAG}", "private": True, "member_ids": [cat["id"]]}).json()
    requests.post(f"{API}/team-chat/conversations/{priv['id']}/messages", headers=cat["h"], json={"text": f"secret plan {TAG}"})
    assert priv["id"] not in {c["id"] for c in requests.get(f"{API}/team-chat/channels", headers=ben["h"]).json()}
    assert requests.get(f"{API}/team-chat/conversations/{priv['id']}/messages", headers=ben["h"]).status_code == 404
    assert requests.post(f"{API}/team-chat/conversations/{priv['id']}/join", headers=ben["h"]).status_code == 404
    assert requests.post(f"{API}/team-chat/conversations/{priv['id']}/members", headers=cat["h"], json={"add": [ben["id"]]}).status_code == 403
    assert requests.get(f"{API}/team-chat/search", headers=ben["h"], params={"q": f"secret plan {TAG}"}).json() == []
    hits = requests.get(f"{API}/team-chat/search", headers=cat["h"], params={"q": f"secret plan {TAG}"}).json()
    assert len(hits) == 1 and hits[0]["conversation_id"] == priv["id"]


def test_meeting_links_and_prefs(team, dm):
    ann = team["ann"]
    url = f"{API}/team-chat/conversations/{dm['id']}/meeting"
    assert requests.post(url, headers=ann["h"], json={"provider": "google", "url": "https://evil.example.com/meet"}).status_code == 400
    g = requests.post(url, headers=ann["h"], json={"provider": "google", "url": "https://meet.google.com/abc-defg-hij", "title": "Client review"})
    assert g.status_code == 200, g.text
    assert g.json()["kind"] == "meeting" and g.json()["meeting"] == {"provider": "google", "label": "Google Meet", "url": "https://meet.google.com/abc-defg-hij", "title": "Client review"}
    j = requests.post(url, headers=ann["h"], json={"provider": "jitsi"}).json()
    assert j["meeting"]["url"].startswith("https://meet.jit.si/Dotindot-")
    assert requests.post(url, headers=ann["h"], json={"provider": "zoom", "url": "https://us02web.zoom.us/j/1234567890?pwd=abc"}).status_code == 200
    assert requests.post(url, headers=ann["h"], json={"provider": "skype", "url": "https://x.y"}).status_code == 400
    unread = requests.get(f"{API}/team-chat/unread", headers=team["ben"]["h"]).json()
    assert unread["mentions"] >= 3                                                 # meetings count as asking for you
    p = f"{API}/team-chat/prefs"
    assert requests.put(p, headers=ann["h"], json={"meeting_url": "ftp://files"}).status_code == 400
    assert requests.put(p, headers=ann["h"], json={"alerts": "loud"}).status_code == 400
    saved = requests.put(p, headers=ann["h"], json={"meeting_url": "https://zoom.us/j/9988776655", "alerts": "all"}).json()
    assert saved == {"meeting_url": "https://zoom.us/j/9988776655", "meeting_provider": "zoom", "alerts": "all"}
    assert boot(ann)["prefs"] == {"meeting_url": "https://zoom.us/j/9988776655", "alerts": "all"}


def test_leaving_general_sticks_and_permission_off_means_no_chat(team, sa):
    cat = team["cat"]
    general = next(c for c in boot(cat)["conversations"] if c.get("everyone"))
    assert requests.post(f"{API}/team-chat/conversations/{general['id']}/leave", headers=cat["h"]).status_code == 200
    assert not any(c.get("everyone") for c in boot(cat)["conversations"])      # not added back
    assert requests.post(f"{API}/team-chat/conversations/{general['id']}/join", headers=cat["h"]).json()["member"]
    r = requests.put(f"{API}/access/users/{cat['id']}/permissions", headers=sa, json={"overrides": {"chat": False}})
    assert r.status_code == 200, r.text
    assert requests.get(f"{API}/team-chat/bootstrap", headers=cat["h"]).status_code == 403
    assert cat["id"] not in {p["id"] for p in boot(team["ann"])["people"]}
    assert requests.post(f"{API}/team-chat/conversations", headers=team["ann"]["h"], json={"kind": "direct", "member_ids": [cat["id"]]}).status_code == 400
    requests.post(f"{API}/access/users/{cat['id']}/permissions/reset", headers=sa)


def test_ai_connections_cant_use_team_chat():
    import ai_connector
    assert ai_connector.refusal("/api/team-chat/bootstrap", "GET", {"access": "full"})
    assert ai_connector.refusal("/api/team-chat/conversations/x/messages", "POST", {"access": "full"})


def _device():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return key, b64(pub), b64(auth)


def test_phone_alerts_for_direct_messages_and_mentions_only(sa, team):
    import webpush
    ann = team["ann"]
    email = f"t44.dan.{TAG}@example.com"
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T44 Dan {TAG}", "email": email, "password": PW, "role": "employee"}).json()
    try:
        dan = {"id": u["id"], "h": _login(email)}
        key, p256, auth = _device()
        name = f"chat-{TAG}"
        assert requests.post(f"{API}/push/subscriptions", headers=dan["h"], json={"endpoint": f"{STUB}/push/{name}", "keys": {"p256dh": p256, "auth": auth}}).status_code == 200

        def pushes():
            time.sleep(1.2)
            out = []
            for x in requests.get(f"{STUB}/_inbox", params={"kind": "push"}).json():
                if x["name"] == name:
                    out.append(json.loads(webpush.decrypt(base64.b64decode(x["body_b64"]), key, auth)))
            requests.delete(f"{STUB}/_inbox", params={"name": name})
            return out

        requests.delete(f"{STUB}/_inbox", params={"name": name})
        d = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "direct", "member_ids": [dan["id"]]}).json()
        requests.post(f"{API}/team-chat/conversations/{d['id']}/messages", headers=ann["h"], json={"text": "Are you free at 3?"})
        got = pushes()
        assert len(got) == 1 and got[0]["title"] == ann["name"] and got[0]["body"] == "Are you free at 3?" and got[0]["url"] == f"/chat?c={d['id']}"
        ch = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "channel", "name": f"t44-alerts-{TAG}", "member_ids": [dan["id"]]}).json()
        pushes()
        requests.post(f"{API}/team-chat/conversations/{ch['id']}/messages", headers=ann["h"], json={"text": "general chatter"})
        assert pushes() == []                                                    # channel talk without a mention: no alert
        requests.post(f"{API}/team-chat/conversations/{ch['id']}/messages", headers=ann["h"], json={"text": "@Dan please check", "mentions": [dan["id"]]})
        got = pushes()
        assert len(got) == 1 and got[0]["title"] == f"{ann['name']} in #t44-alerts-{TAG}"
        requests.get(f"{API}/team-chat/updates", headers=dan["h"], params={"after": 0, "wait": 0})   # dan opens team chat
        requests.post(f"{API}/team-chat/conversations/{d['id']}/messages", headers=ann["h"], json={"text": "still there?"})
        assert pushes() == []                                                    # reading chat right now: no alert
        requests.get(f"{API}/team-chat/updates", headers=dan["h"], params={"after": 0, "wait": 0, "away": 1})
        requests.put(f"{API}/team-chat/prefs", headers=dan["h"], json={"alerts": "none"})
        requests.post(f"{API}/team-chat/conversations/{d['id']}/messages", headers=ann["h"], json={"text": "ok, later"})
        assert pushes() == []                                                    # alerts switched off
    finally:
        requests.delete(f"{API}/users/{u['id']}", headers=sa)
