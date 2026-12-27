"""v4.5 — Tasks and follow-ups in Team chat: made from messages, cards in the conversation, who can do what, alerts,
follow-up reminders, live updates, private self-tasks and each person's list for managers."""
import base64
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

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
IST = timezone(timedelta(hours=5, minutes=30))
TODAY = datetime.now(IST).date()
day = lambda n: (TODAY + timedelta(days=n)).isoformat()      # noqa: E731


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
        email = f"t45.{key}.{TAG}@example.com"
        name = f"T45 {key.title()} {TAG}"
        r = requests.post(f"{API}/users", headers=sa, json={"name": name, "email": email, "password": PW, "role": role})
        assert r.status_code == 200, r.text
        made.append(r.json()["id"])
        return {"id": r.json()["id"], "name": name, "h": _login(email)}

    t = {"ann": mk("ann"), "ben": mk("ben", "sales"), "cat": mk("cat"), "mia": mk("mia", "pm")}
    yield t
    for uid in made:
        requests.delete(f"{API}/users/{uid}", headers=sa)


@pytest.fixture(scope="module")
def dm(team):
    r = requests.post(f"{API}/team-chat/conversations", headers=team["ann"]["h"], json={"kind": "direct", "member_ids": [team["ben"]["id"]]})
    assert r.status_code == 200, r.text
    return r.json()


def boot(p):
    r = requests.get(f"{API}/team-chat/bootstrap", headers=p["h"])
    assert r.status_code == 200, r.text
    return r.json()


def updates(p, after, wait=0):
    r = requests.get(f"{API}/team-chat/updates", headers=p["h"], params={"after": after, "wait": wait}, timeout=40)
    assert r.status_code == 200, r.text
    return r.json()


def give(p, **body):
    return requests.post(f"{API}/team-chat/tasks", headers=p["h"], json=body)


def change(p, tid, **body):
    return requests.put(f"{API}/team-chat/tasks/{tid}", headers=p["h"], json=body)


def bell(p):
    return requests.get(f"{API}/notifications", headers=p["h"]).json()["items"]


def history(p, cid):
    return requests.get(f"{API}/team-chat/conversations/{cid}/messages", headers=p["h"]).json()["messages"]


def test_a_message_becomes_a_task_with_a_card_and_an_alert(team, dm):
    ann, ben, cat = team["ann"], team["ben"], team["cat"]
    m = requests.post(f"{API}/team-chat/conversations/{dm['id']}/messages", headers=ann["h"], json={"text": "Can you send Bombay Brew the logo drafts?"}).json()
    r = give(ann, kind="task", title="  Send the logo   drafts ", assignee_id=ben["id"], due_date=day(1), message_id=m["id"])
    assert r.status_code == 200, r.text
    t, card = r.json()["task"], r.json()["message"]
    assert t["title"] == "Send the logo drafts" and t["status"] == "open" and t["private"] is False and t["where"] == "direct messages"
    assert t["source"]["text"] == "Can you send Bombay Brew the logo drafts?" and t["conversation_id"] == dm["id"]
    assert card["kind"] == "task" and card["task"]["id"] == t["id"] and card["mentions"] == [ben["id"]] and card["text"] == f"Task for {ben['name']}: Send the logo drafts"
    assert t["card_message_id"] == card["id"] and t["can_edit"] and t["can_done"]

    mine = next(x for x in boot(ben)["tasks"] if x["id"] == t["id"])                     # on Ben's list
    assert mine["can_done"] and not mine["can_edit"] and not mine["can_snooze"] and not mine["can_delete"]
    alert = next(i for i in bell(ben) if i["title"] == f"{ann['name']} gave you a task")
    assert alert["sub" if "sub" in alert else "body"].startswith("Send the logo drafts · due tomorrow")
    assert alert["link"] == f"/chat?c={dm['id']}&m={card['id']}&seq={card['seq']}"
    conv = next(c for c in boot(ben)["conversations"] if c["id"] == dm["id"])
    assert conv["mentions"] >= 1 and conv["last_text"].startswith("Task for")             # the card counts as a mention for Ben
    assert requests.get(f"{API}/team-chat/unread", headers=ben["h"]).json()["tasks_due"] == 0   # due tomorrow, not today

    assert change(cat, t["id"], status="done").status_code == 404                        # not Cat's business
    assert requests.get(f"{API}/team-chat/tasks", headers=cat["h"], params={"who": ben["id"]}).status_code == 403
    assert requests.delete(f"{API}/team-chat/messages/{card['id']}", headers=ann["h"]).status_code == 400   # remove the task, not its card


def test_done_reopen_and_remove_keep_the_card_in_step(team, dm):
    ann, ben = team["ann"], team["ben"]
    t = give(ann, kind="task", title="Call the printer", assignee_id=ben["id"], due_date=day(0), conversation_id=dm["id"]).json()["task"]
    assert requests.get(f"{API}/team-chat/unread", headers=ben["h"]).json()["tasks_due"] >= 1     # due today
    cur = boot(ann)["cursor"]
    assert change(ben, t["id"], title="Something else").status_code == 403              # only the giver changes it
    assert change(ben, t["id"], due_date=day(3)).status_code == 403
    done = change(ben, t["id"], status="done")
    assert done.status_code == 200 and done.json()["status"] == "done" and done.json()["done_by"] == ben["id"]
    news = updates(ann, cur)
    assert any(x["id"] == t["id"] and x["status"] == "done" for x in news["tasks"])
    card = next(m for m in news["messages"] if m["id"] == t["card_message_id"])
    assert card["task"]["status"] == "done"
    assert any(m["kind"] == "system" and m["text"] == f"{ben['name']} marked “Call the printer” done" for m in news["messages"])
    assert any(i["title"] == f"{ben['name']} finished a task" for i in bell(ann))

    again = change(ann, t["id"], status="open")
    assert again.status_code == 200 and again.json()["status"] == "open" and again.json()["done_at"] is None
    assert any(i["title"] == f"{ann['name']} reopened a task" for i in bell(ben))
    moved = change(ann, t["id"], due_date=day(2), due_time="16:30")
    assert moved.json()["due_time"] == "16:30" and moved.json()["due_date"] == day(2)
    cur = boot(ben)["cursor"]
    assert requests.delete(f"{API}/team-chat/tasks/{t['id']}", headers=ben["h"]).status_code == 403
    assert requests.delete(f"{API}/team-chat/tasks/{t['id']}", headers=ann["h"]).status_code == 200
    news = updates(ben, cur)
    assert {"id": t["id"], "gone": True} == {k: v for k, v in next(x for x in news["tasks"] if x["id"] == t["id"]).items() if k != "rev"}
    card = next(m for m in history(ben, dm["id"]) if m["id"] == t["card_message_id"])
    assert card["task"]["deleted"] is True
    assert change(ann, t["id"], status="done").status_code == 404


def _device():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return key, b64(pub), b64(auth)


def test_follow_ups_remind_at_their_time_once(team, dm, sa):
    import webpush
    ann, ben = team["ann"], team["ben"]
    key, p256, auth = _device()
    name = f"fu-{TAG}"
    assert requests.post(f"{API}/push/subscriptions", headers=ben["h"], json={"endpoint": f"{STUB}/push/{name}", "keys": {"p256dh": p256, "auth": auth}}).status_code == 200

    def pushes():
        time.sleep(0.8)
        out = [json.loads(webpush.decrypt(base64.b64decode(x["body_b64"]), key, auth))
               for x in requests.get(f"{STUB}/_inbox", params={"kind": "push"}).json() if x["name"] == name]
        requests.delete(f"{STUB}/_inbox", params={"name": name})
        return [p for p in out if p.get("tag") not in ("money", "leads", "approvals")]        # what other tests set off meanwhile

    requests.post(f"{API}/team-chat/tasks/remind-now", headers=sa)                           # nothing older waiting
    requests.delete(f"{STUB}/_inbox", params={"name": name})
    r = give(ann, kind="followup", title="Check Bombay Brew replied", assignee_id=ben["id"], due_date=day(0), due_time="00:00", conversation_id=dm["id"])
    assert r.status_code == 200, r.text
    t = r.json()["task"]
    given = pushes()
    early = [p for p in given if p["title"] == "Time to follow up"]                          # the app's own round, once a minute, may come just then
    assert [p["title"] for p in given if p not in early] == [f"{ann['name']} asked you to follow up"]
    assert requests.post(f"{API}/team-chat/tasks/remind-now", headers=ben["h"]).status_code == 403
    assert requests.post(f"{API}/team-chat/tasks/remind-now", headers=sa).json()["sent"] >= 1 or early   # its time has come
    due = early + pushes()
    assert len(due) == 1 and due[0]["title"] == "Time to follow up" and due[0]["body"] == f"Check Bombay Brew replied · from {ann['name']}"
    assert due[0]["url"] == f"/chat?c={dm['id']}&m={t['card_message_id']}&seq={t['card_seq']}"
    requests.post(f"{API}/team-chat/tasks/remind-now", headers=sa)
    assert pushes() == []                                                                     # once only

    later = change(ben, t["id"], due_date=day(1), due_time="10:00")                          # the person moves a follow-up to later
    assert later.status_code == 200 and later.json()["due_date"] == day(1)
    requests.post(f"{API}/team-chat/tasks/remind-now", headers=sa)
    assert pushes() == []                                                                     # tomorrow, not now
    assert change(ben, t["id"], title="Other").status_code == 403
    assert change(ben, t["id"], due_date="").status_code == 400                               # a follow-up needs a time


def test_tasks_you_give_yourself_are_yours_alone(team):
    ann, cat = team["ann"], team["cat"]
    t = give(cat, kind="task", title="Update my portfolio").json()["task"]
    assert t["private"] is True and t["assignee_id"] == cat["id"] and t["conversation_id"] is None and t["card_message_id"] is None
    assert change(ann, t["id"], status="done").status_code == 404
    general = next(c for c in boot(cat)["conversations"] if c.get("everyone"))
    m = requests.post(f"{API}/team-chat/conversations/{general['id']}/messages", headers=cat["h"], json={"text": f"Office closed on Friday {TAG}"}).json()
    f = give(cat, kind="followup", title="Tell clients about Friday", due_date=day(1), message_id=m["id"]).json()["task"]
    assert f["private"] and f["due_time"] == "10:00" and f["source"]["message_id"] == m["id"] and f["where"] == "#general"
    assert not any(x.get("kind") == "task" and (x.get("task") or {}).get("id") == f["id"] for x in history(cat, general["id"]))

    for bad, why in (({"title": "  "}, "Say what needs doing"), ({"kind": "followup", "title": "x"}, "Pick when to follow up"),
                     ({"title": "x", "due_date": "2026-13-01"}, "YYYY-MM-DD"), ({"title": "x", "due_date": day(1), "due_time": "25:00"}, "HH:MM"),
                     ({"title": "x", "due_time": "10:00"}, "Pick a day"), ({"title": "x", "assignee_id": "nobody"}, "uses Team chat"),
                     ({"title": "x", "kind": "chore"}, "task or followup")):
        r = give(cat, **bad)
        assert r.status_code == 400 and why in r.json()["detail"], (bad, r.text)


def test_channel_tasks_stay_with_its_members_and_can_move(team, dm):
    ann, ben, cat = team["ann"], team["ben"], team["cat"]
    ch = requests.post(f"{API}/team-chat/conversations", headers=ann["h"], json={"kind": "channel", "name": f"t45-{TAG}", "member_ids": [ben["id"]]}).json()
    r = give(ann, title="Brief the designer", assignee_id=cat["id"], conversation_id=ch["id"])
    assert r.status_code == 400 and "isn't in this conversation" in r.json()["detail"]
    t = give(ann, title="Brief the designer", assignee_id=ben["id"], conversation_id=ch["id"]).json()["task"]
    assert t["where"] == f"#t45-{TAG}"
    assert change(ann, t["id"], assignee_id=cat["id"]).status_code == 400                    # Cat isn't in the channel yet
    requests.post(f"{API}/team-chat/conversations/{ch['id']}/members", headers=ann["h"], json={"add": [cat["id"]]})
    cur = boot(ben)["cursor"]
    moved = change(ann, t["id"], assignee_id=cat["id"])
    assert moved.status_code == 200 and moved.json()["assignee_id"] == cat["id"]
    assert any(i["title"] == f"{ann['name']} gave you a task" for i in bell(cat))
    news = updates(ben, cur)
    assert any(x["id"] == t["id"] and x.get("gone") for x in news["tasks"])                  # off Ben's list
    card = next(m for m in news["messages"] if m["id"] == t["card_message_id"])
    assert card["mentions"] == [cat["id"]] and card["text"] == f"Task for {cat['name']}: Brief the designer"
    assert any(m["kind"] == "system" and m["text"] == f"{ann['name']} gave “Brief the designer” to {cat['name']}" for m in news["messages"])

    mine = give(ann, title="Draft the proposal").json()["task"]                               # yours alone, then given to Ben
    handed = change(ann, mine["id"], assignee_id=ben["id"]).json()
    assert handed["private"] is False and handed["conversation_id"] == dm["id"]               # posted in your messages with Ben


def test_live_updates_bring_a_new_task_at_once(team, dm):
    ann, ben = team["ann"], team["ben"]
    cur = boot(ben)["cursor"]
    got = {}

    def wait():
        t0 = time.time()
        got["r"] = updates(ben, cur, wait=15)
        got["s"] = time.time() - t0

    th = threading.Thread(target=wait)
    th.start()
    time.sleep(1.0)
    t = give(ann, title="Share the invoice", assignee_id=ben["id"], conversation_id=dm["id"]).json()["task"]
    th.join(20)
    assert got["s"] < 6 and any(x["id"] == t["id"] for x in got["r"]["tasks"])


def test_each_persons_list_for_managers(team, sa, dm):
    ann, ben, cat, mia = team["ann"], team["ben"], team["cat"], team["mia"]
    bs = requests.get(f"{API}/locations/branches", headers=sa).json()
    bs = bs.get("branches", bs) if isinstance(bs, dict) else bs
    a, b = bs[0]["id"], bs[1]["id"]
    for p, home in ((ann, a), (ben, a), (cat, b), (mia, a)):
        assert requests.put(f"{API}/users/{p['id']}", headers=sa, json={"branch_id": home}).status_code == 200
    assert requests.put(f"{API}/access/users/{mia['id']}/branches", headers=sa, json={"assignments": [{"branch_id": a, "branch_role": "manager"}]}).status_code == 200
    mia["h"] = _login(f"t45.mia.{TAG}@example.com")

    late = give(mia, title="Send the weekly report", assignee_id=ann["id"], due_date=day(-1)).json()["task"]
    assert late["where"] == "direct messages"
    view = requests.get(f"{API}/team-chat/tasks/team", headers=mia["h"])
    assert view.status_code == 200, view.text
    rows = {p["id"]: p for p in view.json()["people"]}
    assert ann["id"] in rows and cat["id"] not in rows and [x["id"] for x in view.json()["branches"]] == [a]
    assert rows[ann["id"]]["overdue"] >= 1 and rows[ann["id"]]["open"] >= 1
    assert rows[ben["id"]]["open"] >= 1

    bens = requests.get(f"{API}/team-chat/tasks", headers=mia["h"], params={"who": ben["id"]}).json()
    assert bens["person"]["id"] == ben["id"] and bens["items"]
    from_dm = [x for x in bens["items"] if x["where"] == "direct messages"]
    assert from_dm and all(x["source"] is None and x["conversation_id"] is None and x["card_message_id"] is None for x in from_dm)   # the task, not the chat
    assert all(not x["can_done"] and not x["can_edit"] for x in from_dm)
    assert change(mia, from_dm[0]["id"], status="done").status_code == 403
    assert requests.get(f"{API}/team-chat/tasks", headers=mia["h"], params={"who": cat["id"]}).status_code == 404   # another location
    done = requests.get(f"{API}/team-chat/tasks", headers=mia["h"], params={"who": ann["id"], "status": "done"})
    assert done.status_code == 200

    assert requests.get(f"{API}/team-chat/tasks/team", headers=ann["h"]).status_code == 403    # not a manager
    assert requests.get(f"{API}/team-chat/tasks", headers=ann["h"], params={"who": ben["id"]}).status_code == 403
    everyone = {p["id"] for p in requests.get(f"{API}/team-chat/tasks/team", headers=sa).json()["people"]}
    assert {ann["id"], cat["id"], mia["id"]} <= everyone
    gave = requests.get(f"{API}/team-chat/tasks", headers=mia["h"], params={"who": "given"}).json()["items"]
    assert [x["id"] for x in gave] == [late["id"]]


def test_ai_connections_cant_use_tasks():
    import ai_connector
    assert ai_connector.refusal("/api/team-chat/tasks", "POST", {"access": "full"})
    assert ai_connector.refusal("/api/team-chat/tasks/team", "GET", {"access": "full"})
