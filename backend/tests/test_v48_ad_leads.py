"""v4.8 — Leads from Facebook and Instagram forms come in by themselves: once each, with every answer, to the right place and the right people,
also when Meta's news got lost or Meta was down, and nobody can push a false one in."""
import base64
import hashlib
import hmac
import json
import os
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

import ad_leads as a  # noqa: E402
from own_server import MONGO, OwnServer  # noqa: E402

real = pytest.mark.skipif(not MONGO, reason="needs a MongoDB of its own (TEST_MONGO_URL)")
SECRET, APP = "0123456789abcdef0123456789abcdef", "123456789012"
KEY, LONG = "EAAGshortlivedtokenshortlived", "EAAGlonglivedtokenlonglived00"
OURS, THEIRS = "1001", "1002"
ALL = ["leads_retrieval", "pages_show_list", "pages_read_engagement", "pages_manage_metadata"]


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:600]}"
    return r.json()


def row(**f):
    return [{"name": k, "values": v if isinstance(v, list) else [v]} for k, v in f.items()]


# ───────────────────────────── reading a form ─────────────────────────────
def test_the_answers_of_a_form():
    d = a.understand({"field_data": row(full_name="Priya S", phone_number="+919500012345", email="p@x.in", city="Erode") + [{"name": "what_do_you_need?", "values": ["website", "logo"]}, {"name": "உங்கள்_பட்ஜெட்", "values": ["₹50,000"]},
                                    {"name": "when_do_you_want_to_start", "values": ["in_two_weeks"]}, {"name": "empty", "values": [""]}], "campaign_name": "Diwali", "adset_name": "Erode 25-45", "ad_name": "Video 2", "platform": "ig", "is_organic": False}, "Website enquiry", "Dotindot")
    assert (d["name"], d["phone"], d["email"], d["city"]) == ("Priya S", "+919500012345", "p@x.in", "Erode") and d["where"] == "Instagram" and not d["test"] and not d["organic"]
    assert d["notes"].split("\n") == ["Filled in the form “Website enquiry” on Instagram (Dotindot).", "Ad: Diwali · Erode 25-45 · Video 2", "", "What do you need? website, logo", "உங்கள் பட்ஜெட்: ₹50,000", "When do you want to start: in two weeks"]
    assert d["campaign"] == "Diwali" and d["ad"]["ad"] == "Video 2"
    d = a.understand({"field_data": row(first_name="Ravi", last_name="K", work_email="r@y.in", mobile_number="98"), "is_organic": True, "platform": "fb"}, "", "P")
    assert d["name"] == "Ravi K" and d["email"] == "r@y.in" and d["organic"] and d["where"] == "Facebook"
    assert a.understand({"field_data": [{"name": "full_name", "values": ["<test lead: dummy data for full_name>"]}]})["test"]
    assert a.understand({})["name"] == "" and a.understand({"field_data": ["x", {"name": None}]})["phone"] == ""


@pytest.mark.parametrize("text, out", [("2026-12-20T10:12:00+0000", "2026-12-20T10:12:00+00:00"), ("2026-12-20T15:42:00+05:30", "2026-12-20T10:12:00+00:00"), (1766225520, "2025-12-20T10:12:00+00:00")])
def test_metas_times(text, out):
    assert a.moment(text) == out


def test_a_time_that_isnt_one_or_lies_ahead():
    assert a.moment("soon")[:10] == a.now()[:10] and a.moment("2030-01-01T00:00:00+0000")[:10] == a.now()[:10]


def test_ai_connections_dont_connect_pages():
    from ai_connector import area_of, refusal
    conn = {"access": "full"}
    assert refusal("/api/ad-leads", "GET", conn) is None and area_of("/api/ad-leads") == "lead_flow"
    for m, p in (("PUT", "/api/ad-leads/key"), ("PUT", "/api/ad-leads/pages/1"), ("GET", "/api/ad-leads/pages"), ("POST", "/api/ad-leads/1/again")):
        assert refusal(p, m, conn), p


# ───────────────────────────── the whole way ─────────────────────────────
@pytest.fixture(scope="module")
def s():
    if not MONGO:
        pytest.skip("needs a MongoDB of its own (TEST_MONGO_URL)")
    x = OwnServer("ads").start()
    x.person("arjun", "admin", branch_assignments=[{"branch_id": "b-chennai", "branch_role": "manager"}])
    x.person("selvi", "sales", permission_overrides={"lead_flow": False})
    x.person("mani", "employee")
    x.h = x.login("boss")
    x.tell(pages={OURS: {"name": "Dotindot Creative", "token": "PAGE-TOKEN-OURS", "users": [LONG]}, THEIRS: {"name": "Kaveri Foods", "token": "PAGE-TOKEN-KAVERI", "users": [LONG]}},
           forms={"f1": {"name": "Website enquiry", "page": OURS}, "f2": {"name": "Order sweets", "page": THEIRS}}, tokens={LONG: {"scopes": ALL, "app_id": APP}}, exchange={KEY: LONG})
    x.client = _ok(requests.post(f"{x.api}/clients", headers=x.h, json={"name": "Kaveri Foods", "status": "active", "branch_id": "b-erode", "contacts": [{"name": "Arun", "email": "arun@kaveri.example"}]}))
    yield x
    said = x.said()
    x.stop()
    assert "Traceback" not in said, said


def lead(s, form, at=None, lid=None, **f):
    lid = lid or str(uuid.uuid4().int)[:16]
    f = {"full_name": "Priya S", "phone_number": "+919500012345", "email": "", "what_do_you_need?": "website", **f}
    more = {k: f.pop(k) for k in ("campaign_name", "ad_name", "platform", "is_organic") if k in f}
    at = at or time.time()
    s.tell(leads={lid: {"id": lid, "form_id": form, "created_time": datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"), "field_data": row(**{k: v for k, v in f.items() if v}), "at": at, "platform": "ig", "is_organic": False,
                        "campaign_name": "Diwali", "ad_name": "Video 2", **more}})
    return lid


def news(s, page, lid, form="f1", secret=SECRET, code=200):
    raw = json.dumps({"object": "page", "entry": [{"id": page, "time": int(time.time()), "changes": [{"field": "leadgen", "value": {"leadgen_id": lid, "page_id": page, "form_id": form, "created_time": int(time.time()), "ad_id": "9"}}]}]}).encode()
    r = requests.post(f"{s.api}/intake/meta", data=raw, headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()}, timeout=30)
    assert r.status_code == code, r.text


def became(s, lid, state="done", tries=60):
    for _ in range(tries):
        e = s.db.ad_leads_in.find_one({"id": lid})
        if e and e["state"] == state:
            return e
        time.sleep(0.15)
    raise AssertionError(f"{e} {s.said()}")


def on(s, page, code=200, **kw):
    return _ok(requests.put(f"{s.api}/ad-leads/pages/{page}", headers=s.h, json={"on": True, **kw}), code)


@real
def test_the_key_is_checked_before_it_is_kept(s):
    put = lambda t: requests.put(f"{s.api}/ad-leads/key", headers=s.h, json={"token": t})  # noqa: E731
    assert "App ID" in put(KEY).json()["detail"]
    _ok(requests.put(f"{s.api}/messaging/meta-app", headers=s.h, json={"app_id": APP, "secret": SECRET}))
    assert "access token" in put("short").json()["detail"]
    s.tell(tokens={"EAAGwithoutrightsxxxxxxxxxx": {"scopes": ["pages_show_list"], "app_id": APP}, "EAAGotherapp00xxxxxxxxxx": {"scopes": ALL, "app_id": "999999999"}})
    r = put("EAAGwithoutrightsxxxxxxxxxx").json()["detail"]
    assert "may not read the leads" in r and "leads_retrieval, pages_read_engagement, pages_manage_metadata" in r
    assert "another app" in put("EAAGotherapp00xxxxxxxxxx").json()["detail"] and "expired" in put("EAAGunknownunknownunknown").json()["detail"]
    r = put(KEY)
    d = _ok(r)
    assert d["found"] == 2 and d["key"]["saved"] and d["key"]["hint"] == "…ed00" and d["key"]["until"] is None
    assert KEY not in r.text and LONG not in r.text and "PAGE-TOKEN" not in r.text
    raw = json.dumps(list(s.db.settings.find({}, {"_id": 0})), default=str)
    assert LONG not in raw and KEY not in raw
    pages = _ok(requests.get(f"{s.api}/ad-leads/pages", headers=s.h))
    assert [(p["name"], p["on"]) for p in pages] == [("Dotindot Creative", False), ("Kaveri Foods", False)] and "TOKEN" not in json.dumps(pages)


@real
def test_a_page_is_switched_on_with_its_leads_of_the_last_days(s):
    old = lead(s, "f1", at=time.time() - 3 * 86400, full_name="Older Lead", phone_number="+919500000001")
    lead(s, "f1", at=time.time() - 40 * 86400, full_name="Too Old", phone_number="+919500000002")
    s.tell(subs={APP: {"page": {"callback_url": "https://zapier.example/x", "active": True, "fields": []}}})
    r = requests.put(f"{s.api}/ad-leads/pages/{OURS}", headers=s.h, json={"on": True, "days": 7, "owner_id": "u-selvi", "branch_id": "b-erode"})
    assert r.status_code == 409 and "zapier.example" in r.json()["detail"] and not s.db.lead_pages.count_documents({"on": True})
    d = on(s, OURS, days=7, owner_id="u-selvi", branch_id="b-erode", replace=True)
    assert d["found"] == 1 and d["pages"][0]["on"] and d["pages"][0]["forms"] == ["Website enquiry"] and d["pages"][0]["owner_name"] == "Selvi"
    l = s.db.leads.find_one({"contact_phone": "+919500000001"})
    assert l["name"] == "Older Lead" and l["source"] == "ads" and l["owner_id"] == "u-selvi" and l["branch_id"] == "b-erode" and l["created_at"][:10] == (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
    assert not s.db.leads.find_one({"contact_phone": "+919500000002"}) and became(s, old)["is_new"]
    assert not s.db.inbox.count_documents({"title": {"$regex": "Older"}})                      # nobody needs an alert about last week
    calls = s.seen("calls")
    app = next(c for c in calls if c["what"] == "subscribed_apps" and c["id"] == OURS)
    assert app["auth"] == "Bearer PAGE-TOKEN-OURS" and app["body"]["subscribed_fields"] == "leadgen"
    assert next(c for c in calls if c["what"] == "subscriptions" and c["body"]["object"] == "page")["body"]["fields"] == "leadgen"
    assert "PAGE-TOKEN" not in json.dumps(list(s.db.lead_pages.find({}, {"_id": 0})), default=str)


@real
def test_a_new_lead_is_in_sales_within_seconds(s):
    s.db.inbox.delete_many({})
    lid = lead(s, "f1", city="Erode")
    news(s, OURS, lid)
    e = became(s, lid)
    l = _ok(requests.get(f"{s.api}/sales/leads/{e['lead_id']}", headers=s.h))
    assert l["name"] == "Priya S" and l["stage"] == "new" and l["campaign"] == "Diwali" and l["ad"]["ad"] == "Video 2" and "What do you need? website" in l["notes"] and l["city"] == "Erode"
    bell = list(s.db.inbox.find({}))
    assert [b["user_id"] for b in bell] == ["u-selvi"] and bell[0]["title"] == "New lead: Priya S" and "the ad “Video 2”" in bell[0]["body"] and bell[0]["link"] == f"/sales/leads/{l['id']}"
    news(s, OURS, lid)                                                     # Meta says it twice
    time.sleep(0.6)
    assert s.db.leads.count_documents({"contact_phone": "+919500012345"}) == 1 and s.db.ad_leads_in.count_documents({"id": lid}) == 1
    again = lead(s, "f1", full_name="Priya", phone_number="95000 12345", **{"what_do_you_need?": "logo"})
    news(s, OURS, again)
    assert became(s, again)["is_new"] is False and s.db.leads.count_documents({"contact_phone": {"$regex": "12345$"}}) == 1        # the same person, still open
    acts = _ok(requests.get(f"{s.api}/sales/leads/{l['id']}", headers=s.h))["activities"]
    assert "Got in touch again" in acts[0]["text"] and "logo" in acts[0]["text"]
    d = _ok(requests.get(f"{s.api}/ad-leads", headers=s.h))
    assert d["recent"][0]["link"] == f"/sales/leads/{l['id']}" and d["pages"][0]["this_month"] >= 2


@real
def test_nobody_else_can_push_a_lead_in(s):
    lid = lead(s, "f9", full_name="False", phone_number="+919111111111")
    news(s, OURS, lid, secret="f" * 32, code=403)
    news(s, "4040", lid)                                                   # a page we don't use
    news(s, THEIRS, lid)                                                   # one that isn't switched on
    raw = json.dumps({"object": "page", "entry": [{"id": OURS, "changes": [{"field": "leadgen", "value": {"leadgen_id": "../../me", "page_id": OURS}}, {"field": "feed", "value": {}}, "x"]}, "y"]}).encode()
    assert requests.post(f"{s.api}/intake/meta", data=raw, headers={"X-Hub-Signature-256": "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()}).status_code == 200
    time.sleep(0.6)
    assert not s.db.leads.find_one({"contact_phone": "+919111111111"}) and not s.db.ad_leads_in.find_one({"id": {"$in": [lid, "../../me"]}})


@real
def test_a_clients_page_fills_the_clients_leads(s):
    s.db.inbox.delete_many({})
    on(s, THEIRS, client_id=s.client["id"], tell_email="arun@kaveri.example")
    lid = lead(s, "f2", full_name="Lakshmi", phone_number="+919600011111", platform="fb", **{"what_do_you_need?": "laddu 5 kg"})
    news(s, THEIRS, lid, form="f2")
    e = became(s, lid)
    rows = _ok(requests.get(f"{s.api}/client-leads", headers=s.h, params={"client_id": s.client["id"]}))
    assert len(rows) == 1 and rows[0]["name"] == "Lakshmi" and rows[0]["source"] == "meta_ads" and rows[0]["campaign"] == "Diwali" and "laddu 5 kg" in rows[0]["notes"] and rows[0]["id"] == e["client_lead_id"]
    assert not s.db.leads.find_one({"contact_phone": "+919600011111"})     # not ours
    assert any(b["title"] == "New lead for Kaveri Foods" and "Lakshmi" in b["body"] for b in s.db.inbox.find({"user_id": "u-boss"}))
    for _ in range(40):
        mail = s.db.message_log.find_one({"kind": "client_lead"})
        if mail:
            break
        time.sleep(0.1)
    assert mail["to"] == "arun@kaveri.example" and mail["status"] == "skipped"                # no mail server here, but it was meant to go
    again = lead(s, "f2", full_name="Lakshmi", phone_number="9600011111", is_organic=True, **{"what_do_you_need?": "murukku"})
    news(s, THEIRS, again, form="f2")
    became(s, again)
    rows = _ok(requests.get(f"{s.api}/client-leads", headers=s.h, params={"client_id": s.client["id"]}))
    assert len(rows) == 1 and "murukku" in rows[0]["notes"]
    other = lead(s, "f2", full_name="Organic", phone_number="+919600022222", is_organic=True, platform="ig")
    news(s, THEIRS, other, form="f2")
    assert s.db.client_leads.find_one({"id": became(s, other)["client_lead_id"]})["source"] == "instagram"
    assert requests.put(f"{s.api}/ad-leads/pages/{THEIRS}", headers=s.h, json={"on": True, "client_id": "nobody"}).status_code == 400
    assert requests.put(f"{s.api}/ad-leads/pages/{THEIRS}", headers=s.h, json={"on": True, "client_id": s.client["id"], "tell_email": "arun@"}).status_code == 400


@real
def test_lost_news_is_found_by_looking(s):
    lid = lead(s, "f1", full_name="Unheard Of", phone_number="+919500033333")              # Meta never told us
    d = _ok(requests.post(f"{s.api}/ad-leads/pages/{OURS}/look", headers=s.h))
    assert d["found"] == 1 and s.db.leads.find_one({"contact_phone": "+919500033333"}) and became(s, lid)
    assert _ok(requests.post(f"{s.api}/ad-leads/pages/{OURS}/look", headers=s.h))["found"] == 0


@real
def test_when_meta_is_down_nothing_is_lost(s):
    s.db.inbox.delete_many({})
    lid = lead(s, "f1", full_name="Patient", phone_number="+919500044444")
    s.tell(fail={f"/{lid}?": [500, {"message": "An unexpected error", "code": 2}]})
    news(s, OURS, lid)
    e = became(s, lid, "failed")
    assert e["tries"] == 1 and e["next_try"] > a.now()
    d = _ok(requests.get(f"{s.api}/ad-leads", headers=s.h))
    assert next(r for r in d["recent"] if r["id"] == lid)["state"] == "failed" and next(p for p in d["pages"] if p["page_id"] == OURS)["last_error"]
    assert requests.post(f"{s.api}/ad-leads/{lid}/again", headers=s.h).status_code == 400
    s.tell(fail={})
    _ok(requests.post(f"{s.api}/ad-leads/{lid}/again", headers=s.h))
    assert became(s, lid) and s.db.leads.find_one({"contact_phone": "+919500044444"})
    assert not next(p for p in _ok(requests.get(f"{s.api}/ad-leads", headers=s.h))["pages"] if p["page_id"] == OURS)["last_error"]
    # the key died: the super admins hear about it, once
    a1, a2 = (lead(s, "f1", full_name=f"Late {i}", phone_number=f"+91950005555{i}") for i in (1, 2))
    s.tell(fail={f"/{a1}?": [401, {"message": "Error validating access token", "code": 190}], f"/{a2}?": [401, {"message": "Error validating access token", "code": 190}]})
    news(s, OURS, a1)
    became(s, a1, "failed")
    news(s, OURS, a2)
    became(s, a2, "failed")
    bell = list(s.db.inbox.find({"user_id": "u-boss", "title": {"$regex": "don't come in"}}))
    assert len(bell) == 1 and bell[0]["urgent"] and "expired" in bell[0]["body"]
    s.tell(fail={})
    on(s, OURS, owner_id="u-selvi", branch_id="b-erode")                   # saved again: what waited is tried at once by the next look
    _ok(requests.post(f"{s.api}/ad-leads/pages/{OURS}/look", headers=s.h))
    assert became(s, a1) and became(s, a2)


@real
def test_leads_of_a_long_break_come_in_once_it_works_again(s):
    """The key was dead for days: we gave up on two leads. A new key brings one, looking brings the other, and nobody has to press "Try again" for each."""
    b1, b2 = (lead(s, "f1", full_name=f"Weekend {i}", phone_number=f"+91950006666{i}") for i in (1, 2))
    dead = [401, {"message": "Error validating access token", "code": 190}]
    s.tell(fail={f"/{b1}?": dead, f"/{b2}?": dead})
    for x in (b1, b2):
        news(s, OURS, x)
        became(s, x, "failed")
    s.db.ad_leads_in.update_many({"id": {"$in": [b1, b2]}}, {"$set": {"tries": a.TRIES, "next_try": "2099-01-01"}})
    s.tell(fail={f"/{b2}?": dead})
    _ok(requests.put(f"{s.api}/ad-leads/key", headers=s.h, json={"token": KEY}))
    waits = s.db.ad_leads_in.find_one({"id": b1})
    assert waits["state"] == "done" or (waits["tries"] == 0 and waits["next_try"] <= a.now())      # the next minute fetches it
    s.db.ad_leads_in.update_one({"id": b2}, {"$set": {"state": "failed", "tries": a.TRIES, "next_try": "2099-01-01"}})
    d = _ok(requests.post(f"{s.api}/ad-leads/pages/{OURS}/look", headers=s.h))                      # b2 can't be fetched by its number, but the list of the form has it
    assert became(s, b1) and became(s, b2) and d["found"] >= 1
    assert s.db.leads.count_documents({"contact_phone": {"$in": ["+919500066661", "+919500066662"]}}) == 2
    s.tell(fail={})


@real
def test_metas_test_lead_makes_no_lead(s):
    n = s.db.leads.count_documents({})
    lid = lead(s, "f1", full_name="<test lead: dummy data for full_name>", phone_number="<test lead: dummy data for phone_number>")
    news(s, OURS, lid)
    became(s, lid, "test")
    d = _ok(requests.get(f"{s.api}/ad-leads", headers=s.h))
    assert s.db.leads.count_documents({}) == n and next(p for p in d["pages"] if p["page_id"] == OURS)["tested_at"] and d["recent"][0]["name"] == "Test lead"


@real
def test_a_key_that_may_not_see_ads_still_brings_the_answers(s):
    s.tell(pages={OURS: {"name": "Dotindot Creative", "token": "PAGE-TOKEN-OURS", "users": [LONG], "no_ads": True}})
    lid = lead(s, "f1", full_name="No Ad Name", phone_number="+919500066666")
    news(s, OURS, lid)
    assert became(s, lid) and "What do you need? website" in s.db.leads.find_one({"contact_phone": "+919500066666"})["notes"]


@real
def test_a_whatsapp_hello_goes_out_when_there_is_a_template(s):
    _ok(requests.put(f"{s.api}/messaging/settings/whatsapp", headers=s.h, json={"enabled": True, "phone_number_id": "555000111", "token": "EAAGwatokenwatokenwatoken", "templates": {"lead_hello": "new_lead_hello"}}))
    try:
        lid = lead(s, "f1", full_name="Kumar Vel", phone_number="+919500077777")
        news(s, OURS, lid)
        became(s, lid)
        for _ in range(40):
            got = [x["body"] for x in s.seen("sent") if x["body"].get("to") == "919500077777"]
            if got:
                break
            time.sleep(0.1)
        assert got[0]["template"]["name"] == "new_lead_hello" and got[0]["template"]["components"][0]["parameters"][0]["text"] == "Kumar"
        news(s, THEIRS, lead(s, "f2", full_name="Theirs", phone_number="+919500077778"), form="f2")
        time.sleep(0.8)
        assert not [x for x in s.seen("sent") if x["body"].get("to") == "919500077778"]     # a client's lead doesn't hear from us
    finally:
        _ok(requests.put(f"{s.api}/messaging/settings/whatsapp", headers=s.h, json={"enabled": False, "phone_number_id": "", "token": "", "templates": {"lead_hello": ""}}))


@real
def test_who_sees_and_who_sets_up(s):
    selvi, arjun, mani = s.login("selvi"), s.login("arjun"), s.login("mani")
    d = _ok(requests.get(f"{s.api}/ad-leads", headers=selvi))
    assert [p["page_id"] for p in d["pages"]] == [OURS] and "meta" not in d and not d["can_set_up"]                # Sales sees our own page, not the client's
    assert requests.get(f"{s.api}/ad-leads", headers=mani).status_code == 403
    assert all(p["page_id"] != OURS for p in _ok(requests.get(f"{s.api}/ad-leads", headers=arjun))["pages"])         # both belong to Erode
    for m, path, body in (("PUT", "key", {"token": KEY}), ("GET", "pages", None), ("PUT", f"pages/{OURS}", {"on": False}), ("POST", f"pages/{OURS}/look", None)):
        assert requests.request(m, f"{s.api}/ad-leads/{path}", headers=selvi, json=body).status_code == 403, path


@real
def test_somebody_of_one_location_leaves_the_pages_of_others_alone(s):
    arjun = s.login("arjun")                                               # may set up, but only looks after Chennai
    s.tell(pages={"1003": {"name": "Dotindot Chennai", "token": "PAGE-TOKEN-CHENNAI", "users": [LONG]}})
    rows = {p["page_id"]: p for p in _ok(requests.get(f"{s.api}/ad-leads/pages", headers=arjun))}
    assert rows[OURS]["on"] and rows[OURS]["elsewhere"] and not rows["1003"]["on"] and not rows["1003"]["elsewhere"]
    assert not any(p["elsewhere"] for p in _ok(requests.get(f"{s.api}/ad-leads/pages", headers=s.h)))
    for body in ({"on": False}, {"on": True}):
        assert "outside your access" in requests.put(f"{s.api}/ad-leads/pages/{OURS}", headers=arjun, json=body).json()["detail"]
    assert requests.post(f"{s.api}/ad-leads/pages/{OURS}/look", headers=arjun).status_code == 404
    theirs = s.db.ad_leads_in.find_one({"page": s.db.lead_pages.find_one({"page_id": OURS})["id"]})["id"]
    assert requests.post(f"{s.api}/ad-leads/{theirs}/again", headers=arjun).status_code == 404 and s.db.lead_pages.find_one({"page_id": OURS})["on"]
    d = _ok(requests.put(f"{s.api}/ad-leads/pages/1003", headers=arjun, json={"on": True}))               # their own page brings its leads to their location
    assert next(p for p in d["pages"] if p["page_id"] == "1003")["branch_id"] == "b-chennai"
    _ok(requests.put(f"{s.api}/ad-leads/pages/1003", headers=arjun, json={"on": False}))


@real
def test_a_deleted_client_doesnt_send_its_leads_to_us(s):
    c = _ok(requests.post(f"{s.api}/clients", headers=s.h, json={"name": "Short Lived", "status": "active"}))
    on(s, THEIRS, client_id=c["id"])
    _ok(requests.delete(f"{s.api}/records/clients/{c['id']}", headers=s.h))
    lid = lead(s, "f2", full_name="Orphan", phone_number="+919500099990")
    news(s, THEIRS, lid, form="f2")
    e = became(s, lid, "failed")
    assert "deleted" in e["error"] and not s.db.leads.find_one({"contact_phone": "+919500099990"})
    on(s, THEIRS, client_id=s.client["id"])
    _ok(requests.post(f"{s.api}/ad-leads/pages/{THEIRS}/look", headers=s.h))
    assert became(s, lid)["client_id"] == s.client["id"]


@real
def test_switching_a_page_off(s):
    _ok(requests.put(f"{s.api}/ad-leads/pages/{OURS}", headers=s.h, json={"on": False}))
    assert any(c["what"] == "unsubscribed" and c["id"] == OURS for c in s.seen("calls"))
    lid = lead(s, "f1", full_name="After", phone_number="+919500088888")
    news(s, OURS, lid)
    time.sleep(0.6)
    assert not s.db.ad_leads_in.find_one({"id": lid}) and s.db.leads.count_documents({"via": "meta_form"}) > 3          # what came in stays


@real
def test_leads_from_the_website_are_told_too(s):
    s.db.inbox.delete_many({})
    _ok(requests.post(f"{s.api}/intake/website", json={"name": "Web Visitor", "phone": "95000 10101", "service": "ERP"}))
    assert any(b["title"] == "New lead: Web Visitor" and "the website · ERP" in b["body"] for b in s.db.inbox.find({"user_id": "u-boss"}))
