"""v4.8 — Dot on WhatsApp: only news signed by Meta gets in, only let-in numbers hear about an account (and only their own), everything else reaches a person,
nothing is answered twice, and Dot is quiet while somebody of the team writes."""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
for _k, _v in {"MONGO_URL": "mongodb://127.0.0.1:1", "DB_NAME": "unused", "JWT_SECRET": "test-only", "CRED_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"1" * 32).decode()}.items():
    os.environ.setdefault(_k, _v)

import regional  # noqa: E402
import wa_chat as w  # noqa: E402
from own_server import MONGO, OwnServer  # noqa: E402

real = pytest.mark.skipif(not MONGO, reason="needs a MongoDB of its own (TEST_MONGO_URL)")
SECRET = "0123456789abcdef0123456789abcdef"
NUMBER, APP, WABA, TOKEN = "555000111", "123456789012", "777000222", "EAAGm0PX4ZCpsBAtesttokentesttoken"
ARUN, MEENA, RAVI = "919842212345", "919842299999", "919500012345"


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:600]}"
    return r.json()


# ───────────────────────────── small things ─────────────────────────────
@pytest.mark.parametrize("text, out", [("98422 12345", [ARUN]), ("+91 98422 12345 / 98422-99999", [ARUN, MEENA]), ("098422 12345", [ARUN]), ("+971 50 123 4567", ["971501234567"]), ("12345", []), ("", []), (None, []),
                                       ("98422 12345 or 98422 12345", [ARUN])])
def test_numbers_are_read_the_way_whatsapp_writes_them(text, out):
    assert w.numbers_in(text) == out


@pytest.mark.parametrize("typed", ["98422 12345", "+91-98422-12345", "9842212345", "(+91) 98422 12345", "98422 12345 / 90000 00000"])
def test_a_number_is_found_however_it_was_typed(typed):
    from new_leads import number_pattern
    assert re.search(number_pattern(ARUN)["$regex"], typed)
    assert not re.search(number_pattern(ARUN)["$regex"], "98422 123456")


@pytest.mark.parametrize("text, just", [("ok", True), ("Ok sir", True), ("👍", True), ("சரி", True), ("ठीक है", True), ("sari anna", True), ("ok thanks", False), ("bill evlo", False), ("ok but when is it ready", False), ("no", True),
                                        ("ok send the bill", False), ("...", True)])
def test_ok_needs_no_answer(text, just):
    assert w._just_ok(text) is just


def test_somebody_with_two_companies():
    may = [{"id": "a", "name": "Kaveri Foods"}, {"id": "b", "name": "Kaveri Foods Export"}]
    row = [{"text": "bill?"}]
    assert w._which(may[:1], {}, row, "bill?") == (may[0], "bill?")
    assert w._which(may, {}, row, "bill?") == (None, "bill?")
    assert w._which(may, {}, row, "bill of kaveri foods export")[0]["id"] == "b"
    asked = {"choosing": {"text": "how much to pay"}}
    assert w._which(may, asked, [{"picked": "client:b"}], "Kaveri Foods Export") == (may[1], "how much to pay")
    assert w._which(may, asked, row, "2.") == (may[1], "how much to pay")
    assert w._which(may, {}, row, "2") == (None, "2")                      # nothing was asked: a number is only a number
    assert w._which(may, asked, [{"picked": "client:somebody-elses"}], "x")[0] is None
    chosen = {"client_id": "a", "client_at": w.now()}
    assert w._which(may, chosen, row, "and the project?")[0]["id"] == "a"
    assert w._which(may, {**chosen, "client_at": (datetime.now(timezone.utc) - timedelta(hours=13)).isoformat()}, row, "and the project?")[0] is None


def test_what_people_send():
    assert w._said({"type": "text", "text": {"body": "hi"}}) == ("hi", None, "")
    assert w._said({"type": "interactive", "interactive": {"type": "list_reply", "list_reply": {"id": "client:x", "title": "Kaveri"}}}) == ("Kaveri", None, "client:x")
    assert w._said({"type": "button", "button": {"text": "Paid", "payload": "p"}})[0] == "Paid"
    text, file, _ = w._said({"type": "document", "document": {"id": "9", "filename": "../../etc/pass<wd>.pdf", "mime_type": "application/pdf; x", "caption": "bill"}})
    assert text == "bill" and "/" not in file["name"] and "<" not in file["name"] and file["mime"] == "application/pdf"
    assert w._said({"type": "location", "location": {"latitude": 11.34, "longitude": 77.72, "name": "Shop"}})[0] == "📍 Shop https://maps.google.com/?q=11.34,77.72"
    assert "👤 Ravi +91 95000 12345" == w._said({"type": "contacts", "contacts": [{"name": {"formatted_name": "Ravi"}, "phones": [{"phone": "+91 95000 12345"}]}]})[0]
    assert w._said({"type": "order", "order": {}}) == ("", None, "") and w._said({"type": "text"}) == ("", None, "")


def test_every_language_has_the_whatsapp_sentences():
    for code in regional.ORDER:
        for k in ("wa_passed", "wa_got", "wa_which"):
            assert regional.say(code, k)
        assert "Dotindot" in regional.say(code, "wa_new", company="Dotindot") and len(regional.say(code, "wa_choose")) <= 20
        assert not any(k.startswith("wa_") for k in regional.words_of(code, "Dot", "A"))          # they aren't part of the login's screen


def test_the_ai_is_told_where_it_is():
    import routes_portal_assistant as pa
    a, b = (pa._system({"name": "Dot", "instructions": "We close at 6."}, "{}", "Kaveri", "Arun", "auto", x) for x in (False, True))
    assert "inside the client login of dotindot" in a and "Download PDF report" in a and '"chips"' in a and "We close at 6." in a and "WhatsApp number of" not in a
    assert "on the WhatsApp number of dotindot" in b and "Overview" not in b and "chips" not in b and '"bills"' in b and "We close at 6." in b
    out = pa._read('You have to pay ₹41,300.\n### {"lang":"en","open":"bills","team":false,"known":true}', pa.LINKS)
    assert out["open"] == "bills" and out["text"] == "You have to pay ₹41,300."
    assert pa._read('x\n### {"open":"billing"}', pa.LINKS)["open"] == "" and pa._read('x\n### {"open":"billing"}')["open"] == "billing"


# ───────────────────────────── the whole way, on a server of its own ─────────────────────────────
@pytest.fixture(scope="module")
def s():
    if not MONGO:
        pytest.skip("needs a MongoDB of its own (TEST_MONGO_URL)")
    x = OwnServer("wa").start()
    x.person("arjun", "admin", branch_assignments=[{"branch_id": "b-chennai", "branch_role": "manager"}])
    x.person("selvi", "sales", permission_overrides={"support": False, "client_portal": False})
    x.person("mani", "employee", phone="+91 90000 11111")
    x.h = x.login("boss")
    yield x
    said = x.said()
    x.stop()
    assert "Traceback" not in said, said


def send(s, *messages, name="Arun K", number=NUMBER, secret=SECRET, code=200, **value):
    """What Meta posts for these messages."""
    first = messages[0] if messages else {}
    card = {"profile": {"name": name}, **({"wa_id": first["from"]} if first.get("from") else {}), **({"user_id": first["from_user_id"]} if first.get("from_user_id") else {})}
    raw = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": WABA, "changes": [{"field": "messages", "value": {"messaging_product": "whatsapp", "metadata": {"display_phone_number": "918047102000", "phone_number_id": number},
                                                                                                                              **({"contacts": [card], "messages": list(messages)} if messages else {}), **value}}]}]}).encode()
    r = requests.post(f"{s.api}/intake/meta", data=raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()}, timeout=30)
    assert r.status_code == code, r.text
    return r


def msg(phone, text=None, ago=0, **more):
    m = {"id": f"wamid.IN{uuid.uuid4().hex}", "timestamp": str(int(time.time()) - ago), **({"from": phone} if phone else {}), "from_user_id": f"IN.{phone}" if phone else None, **({"type": "text", "text": {"body": text}} if text is not None else {}), **more}
    return {k: v for k, v in m.items() if v is not None}


def settle(s, phone=None, user_id=None, tries=80):
    """The chat, once every message of it has been looked at."""
    for _ in range(tries):
        time.sleep(0.15)
        c = s.db.wa_chats.find_one({"phone": phone} if phone else {"user_id": user_id})
        if c and not s.db.wa_messages.count_documents({"chat_id": c["id"], "todo": True}):
            return c
    raise AssertionError("still working: " + s.said())


def talk(s, phone, text, **more):
    before = len(answers(s, phone))
    send(s, msg(phone, text, **more))
    settle(s, phone)
    return answers(s, phone)[before:]


def answers(s, phone):
    c = s.db.wa_chats.find_one({"phone": phone})
    return [m["text"] for m in s.db.wa_messages.find({"chat_id": c["id"], "role": "assistant"}).sort("at", 1)] if c else []


def sent_to(s, phone):
    return [x["body"] for x in s.seen("sent") if x["body"].get("to") == phone]


def chat_of(s, phone, h=None):
    c = s.db.wa_chats.find_one({"phone": phone})
    return _ok(requests.get(f"{s.api}/whatsapp/chats/{c['id']}", headers=h or s.h))


def client(s, name, contacts, branch="b-erode", bill=0, **more):
    c = _ok(requests.post(f"{s.api}/clients", headers=s.h, json={"name": name, "status": "active", "state": "Tamil Nadu", "branch_id": branch, "contacts": contacts, "notes": "SECRET slow payer", **more}))
    if bill:
        d = _ok(requests.post(f"{s.api}/billing/docs", headers=s.h, json={"type": "invoice", "client_id": c["id"], "title": "Website", "bill_to": {"name": name, "company": name, "country": "India", "state_code": "33"},
                                                                         "date": (datetime.now() - timedelta(days=9)).date().isoformat(), "due_date": (datetime.now() + timedelta(days=9)).date().isoformat(), "currency": "INR", "tax_mode": "none",
                                                                         "items": [{"description": "Website, part 1", "qty": 1, "unit_price": bill}]}))
        _ok(requests.post(f"{s.api}/billing/docs/{d['id']}/status", headers=s.h, json={"status": "sent"}))
        c["bill"] = _ok(requests.get(f"{s.api}/billing/docs/{d['id']}", headers=s.h))
        c["token"] = s.db.billing_docs.find_one({"id": d["id"]})["share_token"]
    return c


def let(s, c, phone, on=True, code=200):
    return _ok(requests.put(f"{s.api}/whatsapp/people/{c['id']}", headers=s.h, json={"phone": phone, "on": on}), code)


@pytest.fixture(scope="module")
def on(s):
    """The number, our app at Meta, the connection, and Dot switched on."""
    _ok(requests.put(f"{s.api}/messaging/settings/whatsapp", headers=s.h, json={"enabled": True, "phone_number_id": NUMBER, "business_id": WABA, "token": TOKEN, "templates": {"invoice_reminder": "payment_reminder"}}))
    s.tell(numbers={NUMBER: {"display_phone_number": "+91 80 4710 2000", "verified_name": "Dotindot Creative"}})
    _ok(requests.put(f"{s.api}/messaging/meta-app", headers=s.h, json={"app_id": APP, "secret": SECRET}))
    _ok(requests.post(f"{s.api}/whatsapp/connect", headers=s.h, json={}))
    _ok(requests.put(f"{s.api}/whatsapp/settings", headers=s.h, json={"enabled": True}))
    return s


@pytest.fixture(scope="module")
def kaveri(on):
    c = client(on, "Kaveri Foods", [{"name": "Mr. Arun Kumar", "phone": "98422 12345", "email": "", "role": "Owner"}, {"name": "Meena", "phone": "+91 98422-99999", "role": "Accounts"}], bill=41300)
    let(on, c, ARUN)
    return c


@real
def test_the_door_only_opens_for_meta(s):
    word = _ok(requests.get(f"{s.api}/messaging/meta-app", headers=s.h))
    assert word["address"] == "https://dotindot.test/api/intake/meta" and len(word["verify"]) > 20 and not word["secret_set"]
    q = {"hub.mode": "subscribe", "hub.challenge": "12345", "hub.verify_token": word["verify"]}
    r = requests.get(f"{s.api}/intake/meta", params=q)
    assert r.status_code == 200 and r.text == "12345" and r.headers["content-type"].startswith("text/plain")
    for bad in ({"hub.verify_token": "x"}, {"hub.mode": "x"}, {"hub.challenge": "<script>"}, {"hub.verify_token": ""}):
        assert requests.get(f"{s.api}/intake/meta", params={**q, **bad}).status_code == 403
    send(s, msg(ARUN, "hi"), code=403)                                     # no secret saved yet: nobody can sign
    for body, why in (({"secret": "tooshort"}, "32"), ({"app_id": "abc"}, "digits")):
        r = requests.put(f"{s.api}/messaging/meta-app", headers=s.h, json=body)
        assert r.status_code == 400 and why in r.json()["detail"]
    out = requests.put(f"{s.api}/messaging/meta-app", headers=s.h, json={"app_id": APP, "secret": SECRET})
    assert out.json()["secret_hint"] == "…cdef" and SECRET not in out.text and SECRET not in requests.get(f"{s.api}/messaging/meta-app", headers=s.h).text
    assert SECRET not in json.dumps(s.db.settings.find_one({"id": "meta_app"}), default=str)
    send(s, msg(ARUN, "hi"), secret="f" * 32, code=403)
    assert requests.post(f"{s.api}/intake/meta", json={"object": "page"}).status_code == 403
    assert s.db.wa_chats.count_documents({}) == 0
    selvi = s.login("selvi")
    assert requests.get(f"{s.api}/messaging/meta-app", headers=selvi).status_code == 403 and requests.get(f"{s.api}/whatsapp/setup", headers=selvi).status_code == 403


@real
def test_connecting_does_everything_at_meta(s):
    say = lambda **b: requests.post(f"{s.api}/whatsapp/connect", headers=s.h, json=b)  # noqa: E731
    _ok(requests.put(f"{s.api}/messaging/meta-app", headers=s.h, json={"app_id": APP, "secret": SECRET}))
    assert "number first" in say().json()["detail"]
    _ok(requests.put(f"{s.api}/messaging/settings/whatsapp", headers=s.h, json={"enabled": True, "phone_number_id": NUMBER, "token": TOKEN}))
    assert "Business Account ID" in say().json()["detail"]
    _ok(requests.put(f"{s.api}/messaging/settings/whatsapp", headers=s.h, json={"enabled": True, "phone_number_id": NUMBER, "business_id": WABA}))
    s.tell(numbers={NUMBER: {"display_phone_number": "+91 80 4710 2000", "verified_name": "Dotindot Creative"}}, subs={APP: {"whatsapp_business_account": {"callback_url": "https://other-crm.example/hook", "active": True, "fields": []}}})
    r = say()
    assert r.status_code == 409 and "other-crm.example" in r.json()["detail"]                    # another tool uses this app: a person decides
    d = _ok(say(replace=True))
    assert d["display"] == {"number": "+91 80 4710 2000", "name": "Dotindot Creative"} and d["connected_at"] and d["meta"]["verified_at"] and "whatsapp_business_account" in d["meta"]["listening"]
    calls = s.seen("calls")
    sub = next(c for c in calls if c["what"] == "subscriptions")
    assert sub["auth"] == f"Bearer {APP}|{SECRET}" and sub["body"]["object"] == "whatsapp_business_account" and sub["body"]["fields"] == "messages" and sub["body"]["callback_url"] == "https://dotindot.test/api/intake/meta"
    assert next(c for c in calls if c["what"] == "subscribed_apps") ["id"] == WABA and next(c for c in calls if c["what"] == "subscribed_apps")["auth"] == f"Bearer {TOKEN}"
    assert TOKEN not in json.dumps(d) and SECRET not in json.dumps(d)
    s.tell(fail={"subscribed_apps": [401, {"message": "Error validating access token: Session has expired EAAGabcdefghijklmnopqrstuvwxyz", "code": 190}]})
    r = say()
    assert r.status_code == 400 and "expired" in r.json()["detail"] and "EAAG" not in r.text
    s.tell(fail={})
    _ok(requests.put(f"{s.api}/whatsapp/settings", headers=s.h, json={"enabled": True}))
    assert requests.put(f"{s.api}/whatsapp/settings", headers=s.h, json={"new_people": "shout"}).status_code == 400


@real
def test_a_client_asks_and_gets_their_own_answer(on, kaveri):
    a = talk(on, ARUN, "bill evlo kattanum?")
    assert len(a) == 1 and "₹41,300" in a[0] and f"https://dotindot.test/app/share/{kaveri['token']}" in a[0] and "SECRET" not in a[0]
    assert regional.say("ta", "to_pay") in a[0]                            # asked in Tamil with English letters
    body = sent_to(on, ARUN)[-1]
    assert body["type"] == "text" and body["messaging_product"] == "whatsapp" and body["text"]["preview_url"] is False
    reads = [x["body"] for x in on.seen("sent") if x["body"].get("status") == "read"]
    assert reads and reads[-1]["typing_indicator"] == {"type": "text"} and reads[-1]["message_id"].startswith("wamid.IN")
    d = chat_of(on, ARUN)
    assert d["kind"] == "client" and d["client_name"] == "Kaveri Foods" and d["name"] == "Mr. Arun Kumar" and not d["waiting"] and not d["unread"] and d["window"]["open"] and d["answers"] == "dot"
    assert [m["role"] for m in d["messages"]] == ["user", "assistant"] and d["messages"][1]["status"] == "sent"
    assert talk(on, ARUN, "ok") == [] and talk(on, ARUN, "👍") == []        # nothing to say to that
    assert not chat_of(on, ARUN)["unread"]
    assert talk(on, ARUN, "thanks") == [regional.say("en", "a_thanks")]
    assert "Kaveri" not in json.dumps(on.db.leads.find_one({}) or {}, default=str)                  # a client's contact is no lead


@real
def test_only_who_was_let_in_hears_about_the_account(on, kaveri):
    assert talk(on, MEENA, "ok sir") == [] and talk(on, MEENA, "ok thank you") == [regional.say("en", "a_thanks")]
    d = chat_of(on, MEENA)
    assert d["kind"] == "contact" and not d["waiting"] and not d["unread"]  # an "ok" to a reminder of ours is no work for the team
    a = talk(on, MEENA, "How much do we have to pay?")
    assert a == [regional.say("en", "wa_got")]                             # the same company, but nobody switched her on
    d = chat_of(on, MEENA)
    assert d["kind"] == "contact" and d["waiting"] and d["why"] == "Isn't let in yet" and d["client_name"] == "Kaveri Foods" and d["name"] == "Meena"
    assert talk(on, MEENA, "hello? how much?") == []                       # said once, not at every line
    let(on, kaveri, MEENA)
    settle(on, MEENA)
    d, a = chat_of(on, MEENA), answers(on, MEENA)
    assert len(a) == 3 and "₹41,300" in a[2]                               # she needn't ask again: what waited for that is answered now
    assert d["kind"] == "client" and not d["waiting"] and not d["why"] and not d["unread"]
    let(on, kaveri, MEENA)
    settle(on, MEENA)
    assert answers(on, MEENA) == a                                         # and only once
    assert "₹41,300" in talk(on, MEENA, "How much do we have to pay?")[0]
    let(on, kaveri, MEENA, on=False)
    assert chat_of(on, MEENA)["kind"] == "contact"                         # the chat says so at once, not with the next message
    assert "41,300" not in " ".join(talk(on, MEENA, "How much do we have to pay?"))
    let(on, kaveri, MEENA)
    settle(on, MEENA)
    people = [{"name": "Mr. Arun Kumar", "phone": "98422 12345", "role": "Owner"}, {"name": "Meena", "phone": "", "role": "Accounts"}]
    _ok(requests.put(f"{on.api}/clients/{kaveri['id']}", headers=on.h, json={"contacts": people}))
    assert "41,300" not in " ".join(talk(on, MEENA, "How much do we have to pay?"))                # she left: the number is off the client, so the answers stop, switched on or not
    assert chat_of(on, MEENA)["kind"] == "new"
    r = requests.put(f"{on.api}/whatsapp/people/{kaveri['id']}", headers=on.h, json={"phone": "919999999999", "on": True})
    assert r.status_code == 400 and "contacts" in r.json()["detail"]


@real
def test_what_waited_is_only_answered_when_that_is_right(on):
    late, ours = "919500044441", "919500044442"
    c = client(on, "Palani Traders", [{"name": "Devi", "phone": late, "role": "Owner"}, {"name": "Hari", "phone": ours, "role": "Accounts"}], bill=20000)
    for phone in (late, ours):
        assert talk(on, phone, "How much do I have to pay?") == [regional.say("en", "wa_got")]
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()   # she asked yesterday: WhatsApp doesn't let us write freely any more
    chat = on.db.wa_chats.find_one({"phone": late})
    on.db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"last_in_at": old}})
    on.db.wa_messages.update_many({"chat_id": chat["id"]}, {"$set": {"at": old, "sent_at": old}})
    hari = chat_of(on, ours)
    _ok(requests.post(f"{on.api}/whatsapp/chats/{hari['id']}/who", headers=on.h, json={"answers": "team"}))          # one of us has taken this one
    assert _ok(requests.put(f"{on.api}/whatsapp/people", headers=on.h, json={"client_ids": [c["id"]]}))["added"] == 2
    time.sleep(1)
    for phone in (late, ours):
        settle(on, phone)
        d = chat_of(on, phone)
        assert answers(on, phone) == [regional.say("en", "wa_got")] and d["kind"] == "client" and d["waiting"] and d["why"] == "Asked before they were let in"


@real
def test_one_answer_for_one_question(on, kaveri):
    m = msg(ARUN, "How much do I have to pay?")
    n = len(answers(on, ARUN))
    for _ in range(3):
        send(on, m)                                                        # Meta sends it again when it isn't sure
    settle(on, ARUN)
    send(on, m)
    settle(on, ARUN)
    assert len(answers(on, ARUN)) == n + 1
    for part in ("hi", "one question", "how much do I have to pay?"):
        send(on, msg(ARUN, part))
    settle(on, ARUN)
    a = answers(on, ARUN)
    assert len(a) == n + 2 and "₹41,300" in a[-1]                          # three lines in a row are one question
    send(on, msg(ARUN, "hi"), number="999")                                # another number of the same account isn't ours
    time.sleep(0.8)
    assert len(answers(on, ARUN)) == n + 2


@real
def test_what_dot_cant_do_goes_to_a_person(on, kaveri):
    on.db.inbox.delete_many({})
    a = talk(on, ARUN, "Please change the photo on the website")
    assert a == [regional.say("en", "wa_passed")]
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["unread"] and d["why"] == "Dot couldn't answer this" and d["messages"][-1]["role"] == "note" and "passed this on" in d["messages"][-1]["text"]
    bell = list(on.db.inbox.find({"user_id": "u-boss"}))
    assert len(bell) == 1 and "Mr. Arun Kumar, Kaveri Foods" in bell[0]["title"] and bell[0]["body"] == "Please change the photo on the website" and bell[0]["link"] == f"/whatsapp?chat={d['id']}"
    assert talk(on, ARUN, "the photo of the shop is wrong") == []          # it's with the team already: no second promise
    assert _ok(requests.get(f"{on.api}/whatsapp", headers=on.h))["counts"]["waiting"] >= 1
    assert _ok(requests.get(f"{on.api}/whatsapp/chats?only=waiting", headers=on.h))[0]["waiting"]
    r = _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/messages", headers=on.h, json={"text": "It's changed, please look", "key": "k1"}))
    assert r["messages"][-2]["text"] == "It's changed, please look" and r["messages"][-2]["by_name"] == "Boss" and r["answers"] == "team" and r["taken_by"] == "Boss" and not r["waiting"]
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/messages", headers=on.h, json={"text": "It's changed, please look", "key": "k1"}))
    assert sum(b.get("text", {}).get("body") == "It's changed, please look" for b in sent_to(on, ARUN)) == 1       # pressed twice, sent once
    assert talk(on, ARUN, "How much do I have to pay?") == []              # Dot keeps quiet while somebody of us writes
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["why"] == "Wrote again"
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/who", headers=on.h, json={"answers": "dot"}))
    assert "₹41,300" in talk(on, ARUN, "How much do I have to pay?")[0]
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/who", headers=on.h, json={"answers": "team"}))
    on.db.wa_chats.update_one({"id": d["id"]}, {"$set": {"until": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}})
    assert "₹41,300" in talk(on, ARUN, "How much do I have to pay?")[0]    # after the quiet hours Dot is back by itself
    d = _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))
    assert not d["waiting"] and not d["unread"]


@real
def test_somebody_new_becomes_a_lead_once(on):
    a = talk(on, RAVI, "எனக்கு ஒரு வெப்சைட் வேண்டும்", )
    assert a == [regional.say("ta", "wa_new", company=re.search(r"!\s(.+?)-க்கு", a[0])[1])]
    d = chat_of(on, RAVI)
    lead = on.db.leads.find_one({"id": d["lead"]["id"]})
    assert d["kind"] == "new" and d["waiting"] and d["why"] == "New person" and lead["contact_phone"] == f"+{RAVI}" and lead["source"] == "whatsapp" and lead["name"] == "Arun K" and lead["stage"] == "new"
    assert "வெப்சைட்" in lead["notes"]
    assert talk(on, RAVI, "for my shop in Erode") == []
    assert on.db.leads.count_documents({"contact_phone": f"+{RAVI}"}) == 1 and "for my shop" in on.db.leads.find_one({"id": lead["id"]})["notes"]
    _ok(requests.put(f"{on.api}/sales/leads/{lead['id']}", headers=on.h, json={"notes": "Called him, wants 5 pages"}))
    talk(on, RAVI, "one more thing")
    assert on.db.leads.find_one({"id": lead["id"]})["notes"] == "Called him, wants 5 pages"        # what somebody wrote by hand stays
    n = on.db.leads.count_documents({})
    _ok(requests.delete(f"{on.api}/sales/leads/{lead['id']}", headers=on.h))
    talk(on, RAVI, "hello?")
    assert on.db.leads.count_documents({}) == n - 1                         # deleted by us: it doesn't come back
    # somebody who already is a lead
    old = _ok(requests.post(f"{on.api}/sales/leads", headers=on.h, json={"name": "Latha", "contact_phone": "95000 77777", "source": "referral"}))
    talk(on, "919500077777", "Hello, I spoke with you last week")
    d = chat_of(on, "919500077777")
    assert d["lead"]["id"] == old["id"] and on.db.leads.count_documents({"contact_phone": {"$regex": "77777"}}) == 1
    acts = _ok(requests.get(f"{on.api}/sales/leads/{old['id']}", headers=on.h))["activities"]
    assert "WhatsApp" in acts[0]["text"]


@real
def test_an_ad_that_opened_the_chat_is_remembered(on):
    talk(on, "919500088888", "Is this still available?", referral={"source_url": "https://fb.me/x", "source_id": "1201", "source_type": "ad", "headline": "Website from ₹9,999", "body": "…"})
    lead = on.db.leads.find_one({"contact_phone": "+919500088888"})
    assert lead["source"] == "ads" and lead["campaign"] == "Website from ₹9,999" and "after the ad “Website from ₹9,999”" in lead["notes"]


@real
def test_somebody_who_runs_two_companies_is_asked_which(on):
    a = client(on, "Malar Textiles", [{"name": "Malar", "phone": "98400 55555"}], bill=15000)
    b = client(on, "Malar Exports", [{"name": "Malar", "phone": "+91 98400 55555"}], bill=88000)
    let(on, a, "919840055555")
    phone = "919840055555"
    assert "₹15,000" in talk(on, phone, "How much do I have to pay?")[0]   # let in for one: no question, and nothing about the other
    assert "88,000" not in answers(on, phone)[-1]
    let(on, b, phone)
    on.db.wa_chats.update_one({"phone": phone}, {"$set": {"client_at": None}})
    q = talk(on, phone, "How much do I have to pay?")
    assert len(q) == 1 and regional.say("en", "wa_which") in q[0] and "2. Malar Textiles" in q[0]
    ask = sent_to(on, phone)[-1]
    assert ask["type"] == "interactive" and ask["interactive"]["type"] == "button" and {x["reply"]["id"] for x in ask["interactive"]["action"]["buttons"]} == {f"client:{a['id']}", f"client:{b['id']}"}
    out = talk(on, phone, None, type="interactive", interactive={"type": "button_reply", "button_reply": {"id": f"client:{b['id']}", "title": "Malar Exports"}})
    assert out[0].startswith("*Malar Exports*") and "₹88,000" in out[0] and "15,000" not in out[0]                 # the question from before, for the one they tapped
    assert "₹88,000" in talk(on, phone, "and what do I have to pay now?")[0]
    assert "₹15,000" in talk(on, phone, "And how much for Malar Textiles?")[0]
    assert chat_of(on, phone)["companies"] == ["Malar Exports", "Malar Textiles"]


@real
def test_people_who_hide_their_number(on, kaveri):
    a = talk(on, ARUN, "How much do I have to pay?")
    assert "₹41,300" in a[0]
    n = len(answers(on, ARUN))
    send(on, msg(None, "How much do I have to pay?", from_user_id=f"IN.{ARUN}"), name="Arun")        # a username now, so no number: WhatsApp's own id is known from before
    settle(on, ARUN)
    assert len(answers(on, ARUN)) == n + 1 and "₹41,300" in answers(on, ARUN)[-1]
    uid = "IN.998877665544"
    send(on, msg(None, "How much is my bill?", from_user_id=uid), name="Kumar")
    c = settle(on, user_id=uid)
    assert c["kind"] == "new" and on.db.leads.find_one({"id": c["lead_id"]})["contact_phone"] == ""
    assert "41,300" not in " ".join(m["text"] for m in on.db.wa_messages.find({"chat_id": c["id"]}))
    d = _ok(requests.post(f"{on.api}/whatsapp/chats/{c['id']}/connect", headers=on.h, json={"client_id": kaveri["id"], "name": "Kumar", "let_in": True}))
    assert d["kind"] == "client" and d["client_name"] == "Kaveri Foods" and d["name"] == "Kumar" and not on.db.leads.find_one({"id": c["lead_id"]})       # he was no new lead after all
    settle(on, user_id=uid)
    out = [x["body"] for x in on.seen("sent") if x["body"].get("recipient") == uid]
    assert "₹41,300" in out[-1]["text"]["body"] and "to" not in out[-1]      # what he asked before we knew who he is
    hidden = next(x for x in _ok(requests.get(f"{on.api}/whatsapp/people", headers=on.h)) if x["id"] == kaveri["id"])["hidden"]
    assert hidden[0]["name"] == "Kumar"
    _ok(requests.put(f"{on.api}/whatsapp/people/{kaveri['id']}", headers=on.h, json={"user_id": uid, "on": False}))
    send(on, msg(None, "How much is my bill?", from_user_id=uid), name="Kumar")
    settle(on, user_id=uid)
    assert len([x for x in on.seen("sent") if x["body"].get("recipient") == uid and "41,300" in json.dumps(x, ensure_ascii=False)]) == 1
    d = _ok(requests.get(f"{on.api}/whatsapp/chats/{c['id']}", headers=on.h))
    assert d["kind"] == "contact" and d["client_name"] == "Kaveri Foods" and d["name"] == "Kumar" and d["why"] == "Isn't let in yet" and d["lead"] is None       # still theirs, and no new lead


@real
def test_connected_but_not_let_in_stays_with_the_client(on, kaveri):
    """Their number is hidden, so only the chat knows whose it is: the next message made a stranger of them, and a lead."""
    uid = "IN.112233445566"
    send(on, msg(None, "Is the site ready?", from_user_id=uid), name="Office")
    c = settle(on, user_id=uid)
    d = _ok(requests.post(f"{on.api}/whatsapp/chats/{c['id']}/connect", headers=on.h, json={"client_id": kaveri["id"], "name": "Office", "let_in": False}))
    assert d["kind"] == "contact" and d["why"] == "Isn't let in yet" and d["lead"] is None
    send(on, msg(None, "How much is the bill?", from_user_id=uid), name="Somebody")
    settle(on, user_id=uid)
    d = _ok(requests.get(f"{on.api}/whatsapp/chats/{c['id']}", headers=on.h))
    assert d["kind"] == "contact" and d["client_name"] == "Kaveri Foods" and d["name"] == "Office" and d["lead"] is None and "41,300" not in json.dumps(d, ensure_ascii=False)
    assert on.db.wa_chats.find_one({"id": c["id"]})["lead_id"] is None


@real
def test_a_new_number_is_connected_to_a_client(on, kaveri):
    phone = "919500033333"
    talk(on, phone, "Hello, this is Arun's office")
    d = chat_of(on, phone)
    out = _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/connect", headers=on.h, json={"client_id": kaveri["id"], "name": "Office", "let_in": False}))
    assert out["kind"] == "contact" and out["client_name"] == "Kaveri Foods" and out["lead"] is None
    assert any(x["name"] == "Office" and x["phone"] == f"+{phone}" for x in on.db.clients.find_one({"id": kaveri["id"]})["contacts"])
    assert not on.db.leads.find_one({"contact_phone": f"+{phone}"})
    assert "41,300" not in " ".join(talk(on, phone, "How much to pay?"))


@real
def test_photos_and_voice_messages(on, kaveri):
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode()
    on.tell(media={"media-1": {"b64": png, "mime_type": "image/png"}, "media-2": {"b64": base64.b64encode(b"OggS voice-one").decode(), "mime_type": "audio/ogg"}, "media-3": {"b64": png, "url": "https://evil.example/x", "mime_type": "image/png"}})
    a = talk(on, ARUN, None, type="image", image={"id": "media-1", "mime_type": "image/png", "caption": "paid, see screenshot"})
    assert a == [regional.say("en", "wa_got")]
    d = chat_of(on, ARUN)
    m = next(x for x in reversed(d["messages"]) if x.get("file"))
    assert d["waiting"] and d["why"] == "Sent a file" and m["file"]["there"] and m["text"] == "paid, see screenshot" and "path" not in m["file"]
    r = requests.get(f"{on.api}/whatsapp/files/{m['id']}", headers=on.h)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG") and r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"
    assert requests.get(f"{on.api}/whatsapp/files/{m['id']}").status_code in (401, 403) and requests.get(f"{on.api}/whatsapp/files/{m['id']}", headers=on.login("mani")).status_code == 403
    talk(on, ARUN, None, type="image", image={"id": "media-3", "mime_type": "image/png"})                          # an address that isn't Meta's gets neither our token nor a visit
    assert "isn't Meta's" in next(x for x in reversed(chat_of(on, ARUN)["messages"]) if x.get("file"))["file"]["problem"]
    # a voice message: without an AI that can hear, a person listens
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))
    talk(on, ARUN, None, type="audio", audio={"id": "media-2", "mime_type": "audio/ogg; codecs=opus", "voice": True})
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["why"] == "Sent a voice message"
    _ok(requests.put(f"{on.api}/ai-settings/providers/openai", headers=on.h, json={"api_key": "sk-hear-0000000000", "model": "", "base_url": f"{on.stub}/hear"}))
    on.tell(hear={"voice-one": "எவ்வளவு பணம் கட்ட வேண்டும்"})
    try:
        out = talk(on, ARUN, None, type="audio", audio={"id": "media-2", "mime_type": "audio/ogg; codecs=opus", "voice": True})
        assert "₹41,300" in out[0] and regional.say("ta", "to_pay") in out[0]
        m = next(x for x in reversed(chat_of(on, ARUN)["messages"]) if x["role"] == "user")
        assert m["heard"] and m["text"] == "எவ்வளவு பணம் கட்ட வேண்டும்" and m["file"]["kind"] == "audio"
        call = next(c for c in on.seen("calls") if c["what"] == "hear")
        assert call["model"] == "gpt-transcribe" and call["name"] == "voice.ogg"
        _ok(requests.put(f"{on.api}/whatsapp/settings", headers=on.h, json={"voice": False}))
        n = len(on.seen("calls"))
        talk(on, ARUN, None, type="audio", audio={"id": "media-2", "mime_type": "audio/ogg", "voice": True})
        assert len(on.seen("calls")) == n
    finally:
        _ok(requests.put(f"{on.api}/whatsapp/settings", headers=on.h, json={"voice": True}))
        requests.put(f"{on.api}/ai-settings/providers/openai", headers=on.h, json={"remove": True})
        _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))


@real
def test_with_an_ai_it_knows_only_this_client(on, kaveri):
    client(on, "Yamuna Mills", [{"name": "Y", "phone": "90000 22222"}], bill=77700)
    _ok(requests.put(f"{on.api}/ai-settings/providers/custom", headers=on.h, json={"api_key": "sk-own-0000000000", "model": "m1", "base_url": f"{on.stub}/ai"}))
    on.tell(script=[{"match": "due", "reply": f"நீங்கள் ₹41,300 கட்ட வேண்டும், பில் {kaveri['bill']['number']}.\n### {{\"lang\":\"ta\",\"open\":\"bills\",\"team\":false,\"known\":true}}"},
                    {"match": "discount", "reply": "I can't promise that, I've passed it to the team.\n### {\"lang\":\"en\",\"open\":\"\",\"team\":true,\"known\":true}"},
                    {"match": "invent", "reply": "You owe ₹99,999.\n### {\"lang\":\"en\",\"open\":\"\",\"team\":false,\"known\":true}"}, {"match": "broken", "status": 500},
                    {"match": "website price", "reply": json.dumps({"reply": "A specialist gives you a fixed quotation. What is your business?", "chips": [], "lead": {"name": "Velu", "company": "", "interest": "website"}})}], asked=None)
    try:
        out = talk(on, ARUN, "due evlo?")
        assert out[0].startswith("நீங்கள் ₹41,300") and f"{kaveri['bill']['number']}: https://dotindot.test/app/share/{kaveri['token']}" in out[0] and "###" not in out[0]
        asked = on.seen("asked")[-1]["messages"]
        assert "on the WhatsApp number of dotindot" in asked[0]["content"] and "Kaveri Foods" in asked[0]["content"] and "Yamuna" not in json.dumps(asked) and "77,700" not in json.dumps(asked, ensure_ascii=False) and "SECRET" not in json.dumps(asked)
        out = talk(on, ARUN, "any discount?")
        assert out == ["I can't promise that, I've passed it to the team."]
        d = chat_of(on, ARUN)
        assert d["waiting"] and d["messages"][-1]["role"] == "note"
        _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))
        assert regional.say("en", "check") in talk(on, ARUN, "invent something")[0]          # an amount it was never given
        assert "₹41,300" in talk(on, ARUN, "How much do I have to pay? broken")[0]           # the AI is down: the plain answer comes anyway
        # somebody new: the website's assistant, without anything about clients
        phone = "919500066666"
        out = talk(on, phone, "website price?")
        assert out == ["A specialist gives you a fixed quotation. What is your business?"]
        asked = on.seen("asked")[-1]["messages"]
        assert "They are not a client yet" in asked[0]["content"] and "Kaveri" not in json.dumps(asked) and f"+{phone}" in asked[0]["content"]
        lead = on.db.leads.find_one({"contact_phone": f"+{phone}"})
        assert lead["service_interest"] == "website" and "What is your business?" in lead["notes"] and lead["name"] == "Arun K"       # "Velu" was never typed by them
        d = _ok(requests.post(f"{on.api}/whatsapp/chats/{chat_of(on, ARUN)['id']}/english", headers=on.h)) if False else chat_of(on, ARUN)
        assert d["foreign"]
    finally:
        requests.put(f"{on.api}/ai-settings/providers/custom", headers=on.h, json={"remove": True})


@real
def test_whatsapps_24_hours(on, kaveri):
    d = chat_of(on, ARUN)
    on.db.wa_chats.update_one({"id": d["id"]}, {"$set": {"last_in_at": (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()}})
    n = len(on.seen("sent"))
    r = requests.post(f"{on.api}/whatsapp/chats/{d['id']}/messages", headers=on.h, json={"text": "Hello"})
    assert r.status_code == 400 and "24 hours" in r.json()["detail"] and len(on.seen("sent")) == n and not chat_of(on, ARUN)["window"]["open"]
    assert talk(on, ARUN, "How much do I have to pay?", ago=8 * 3600) == []             # it waited at Meta for eight hours: a person looks at it
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["why"] == "Came in while the app was away" and d["window"]["open"]
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))


@real
def test_what_became_of_a_message(on, kaveri):
    talk(on, ARUN, "How much do I have to pay?")
    m = on.db.wa_messages.find_one({"role": "assistant", "chat_id": chat_of(on, ARUN)["id"]}, sort=[("at", -1)])
    for st in ("delivered", "read", "delivered"):
        send(on, statuses=[{"id": m["wamid"], "status": st, "timestamp": "1", "recipient_id": ARUN}])
    assert on.db.wa_messages.find_one({"id": m["id"]})["status"] == "read"                # news that comes late doesn't take it back
    talk(on, ARUN, "How much do I have to pay?")
    m = on.db.wa_messages.find_one({"role": "assistant", "chat_id": m["chat_id"]}, sort=[("at", -1)])
    send(on, statuses=[{"id": m["wamid"], "status": "failed", "timestamp": "1", "recipient_id": ARUN, "errors": [{"code": 131026, "title": "Message undeliverable"}]}])
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["why"] == "An answer couldn't be sent" and "can't get WhatsApp messages" in next(x for x in d["messages"] if x["id"] == m["id"])["error"]
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))
    # the same news for a payment reminder sent from Billing
    r = requests.post(f"{on.api}/messaging/test/whatsapp", headers=on.h, json={"to": "98422 12345"})
    assert r.status_code == 200
    log = on.db.message_log.find_one({"channel": "whatsapp"}, sort=[("at", -1)])
    send(on, statuses=[{"id": log["wamid"], "status": "failed", "errors": [{"code": 131047}]}])
    log = on.db.message_log.find_one({"id": log["id"]})
    assert log["status"] == "failed" and "24 hours" in log["error"]
    on.db.message_log.insert_one({"id": "rem1", "wamid": "wamid.REM", "channel": "whatsapp", "kind": "invoice_reminder", "ref_id": kaveri["bill"]["id"], "status": "sent", "at": w.now(), "to": ARUN})
    talk(on, ARUN, "Paid yesterday", context={"id": "wamid.REM"})
    last = [x for x in chat_of(on, ARUN)["messages"] if x["role"] == "user"][-1]
    assert last["reply_to"]["text"].startswith(f"Our payment reminder {kaveri['bill']['number']} of")


@real
def test_two_machines_dont_talk_forever(on, kaveri):
    d = chat_of(on, ARUN)
    on.db.wa_messages.insert_many([{"id": uuid.uuid4().hex, "chat_id": d["id"], "wamid": uuid.uuid4().hex, "role": "assistant", "text": "x", "at": w.now(), "status": "sent"} for _ in range(30)])
    assert talk(on, ARUN, "How much do I have to pay?") == []
    d = chat_of(on, ARUN)
    assert d["waiting"] and d["why"] == "Many messages in a short time"
    on.db.wa_messages.delete_many({"chat_id": d["id"], "text": "x"})
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))


@real
def test_who_sees_which_chats(on, kaveri):
    sales, arjun, mani = on.login("selvi"), on.login("arjun"), on.login("mani")
    seen = _ok(requests.get(f"{on.api}/whatsapp/chats", headers=sales))
    assert seen and {c["kind"] for c in seen} == {"new"}
    arun = chat_of(on, ARUN)["id"]
    assert requests.get(f"{on.api}/whatsapp/chats/{arun}", headers=sales).status_code == 404 and requests.get(f"{on.api}/whatsapp/people", headers=sales).status_code == 403
    assert requests.get(f"{on.api}/whatsapp/chats", headers=mani).status_code == 403 and requests.get(f"{on.api}/whatsapp", headers=mani).status_code == 403
    assert arun not in {c["id"] for c in _ok(requests.get(f"{on.api}/whatsapp/chats", headers=arjun))}                       # Erode's client, he looks after Chennai
    for path, body in (("messages", {"text": "x"}), ("read", {}), ("done", {}), ("who", {"answers": "team"}), ("block", {"blocked": True}), ("connect", {"client_id": kaveri["id"]}), ("ticket", {"subject": "abc", "body": "x"}), ("english", {})):
        assert requests.post(f"{on.api}/whatsapp/chats/{arun}/{path}", headers=arjun, json=body).status_code == 403, path
    assert requests.put(f"{on.api}/whatsapp/people/{kaveri['id']}", headers=arjun, json={"phone": ARUN, "on": False}).status_code == 403
    assert kaveri["id"] not in {c["id"] for c in _ok(requests.get(f"{on.api}/whatsapp/people", headers=arjun))}
    assert requests.put(f"{on.api}/whatsapp/people", headers=arjun, json={"client_ids": [kaveri["id"]]}).status_code == 403
    assert "41,300" not in requests.get(f"{on.api}/whatsapp/chats", headers=arjun).text


@real
def test_an_ai_connection_reads_but_never_writes_to_people():
    from ai_connector import area_of, refusal
    conn = {"access": "full", "manage_access": True}
    assert refusal("/api/whatsapp/chats", "GET", conn) is None and area_of("/api/whatsapp/chats") == "clients"
    for method, path in (("POST", "/api/whatsapp/chats/x/messages"), ("PUT", "/api/whatsapp/people/x"), ("PUT", "/api/whatsapp/settings"), ("POST", "/api/whatsapp/connect"), ("GET", "/api/whatsapp/setup"), ("GET", "/api/messaging/meta-app"),
                         ("PUT", "/api/messaging/meta-app")):
        assert refusal(path, method, conn), path


@real
def test_tickets_blocking_and_the_team_itself(on, kaveri):
    d = chat_of(on, ARUN)
    t = _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/ticket", headers=on.h, json={"subject": "Change the shop photo", "body": "The photo on the home page is old", "category": "website"}))
    row = on.db.tickets.find_one({"id": t["id"]})
    assert row["client_id"] == kaveri["id"] and row["messages"][-1]["internal"] and "The conversation:" in row["messages"][-1]["body"]
    assert t["number"] in chat_of(on, ARUN)["messages"][-1]["text"]
    phone = "919500099999"
    talk(on, phone, "spam spam")
    c = chat_of(on, phone)
    _ok(requests.post(f"{on.api}/whatsapp/chats/{c['id']}/block", headers=on.h, json={"blocked": True}))
    n = on.db.wa_messages.count_documents({"chat_id": c["id"]})
    send(on, msg(phone, "more spam"))
    time.sleep(0.8)
    assert on.db.wa_messages.count_documents({"chat_id": c["id"]}) == n and c["id"] not in {x["id"] for x in _ok(requests.get(f"{on.api}/whatsapp/chats", headers=on.h))}
    assert c["id"] in {x["id"] for x in _ok(requests.get(f"{on.api}/whatsapp/chats?only=blocked", headers=on.h))}
    out = talk(on, "919000011111", "How much is the bill of Kaveri?")      # Mani of our team tries it
    assert "WhatsApp works" in out[0] and "Mani" in out[0] and not on.db.leads.find_one({"contact_phone": "+919000011111"})
    _ok(requests.delete(f"{on.api}/records/wa_chats/{c['id']}", headers=on.h))
    assert not on.db.wa_messages.count_documents({"chat_id": c["id"]})


@real
def test_switched_off_or_restarted_nothing_is_lost(on, kaveri):
    _ok(requests.put(f"{on.api}/whatsapp/settings", headers=on.h, json={"enabled": False}))
    try:
        assert talk(on, ARUN, "How much do I have to pay?") == []
        assert chat_of(on, ARUN)["waiting"] and chat_of(on, ARUN)["why"] == "Dot is off here"
        assert talk(on, "919500044444", "I need a logo") == [] and on.db.leads.find_one({"contact_phone": "+919500044444"})
    finally:
        _ok(requests.put(f"{on.api}/whatsapp/settings", headers=on.h, json={"enabled": True}))
    d = chat_of(on, ARUN)
    _ok(requests.post(f"{on.api}/whatsapp/chats/{d['id']}/done", headers=on.h))
    old = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    on.db.wa_messages.insert_one({"id": "left-over", "chat_id": d["id"], "wamid": "wamid.INleft", "role": "user", "type": "text", "text": "How much do I have to pay?", "at": old, "sent_at": old, "todo": True, "client_id": None})
    n = len(answers(on, ARUN))
    for _ in range(140):                                                   # every minute the app looks for messages it kept but didn't get to
        time.sleep(0.5)
        if len(answers(on, ARUN)) > n:
            break
    assert "₹41,300" in answers(on, ARUN)[-1] and len(answers(on, ARUN)) == n + 1
