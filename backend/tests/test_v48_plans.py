"""v4.8 — Maintenance plans: every period is billed exactly once, on its day, for the right price; a bill is only "sent" when it went out; the plan
counts in MRR and ARR everywhere, without counting a project's fee twice; and only the people who may do so can see and change plans."""
import json
import os
import threading
import uuid
from datetime import date, timedelta

import pytest
import requests

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "unused")
os.environ.setdefault("JWT_SECRET", "test-only")
from cryptography.fernet import Fernet  # noqa: E402
os.environ.setdefault("CRED_ENCRYPTION_KEY", Fernet.generate_key().decode())
import plans  # noqa: E402  (the dates and the revenue rows need no database)
import revenue  # noqa: E402
from billing_auto import party_for, tax_mode_for  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
STUB = f"{BASE_URL}/stub"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
TODAY = date.today()
day = lambda n: (TODAY + timedelta(days=n)).isoformat()      # noqa: E731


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


def _client(sa, name, email="", phone="", **kw):
    return _ok(requests.post(f"{API}/clients", headers=sa, json={"name": f"{name} {TAG}", "city": "Erode", "state": "Tamil Nadu",
                                                                 "contacts": [{"name": "Kavin R", "email": email, "phone": phone}], **kw}))


def _plan(sa, client, code=200, **kw):
    body = {"client_id": client["id"], "name": f"Website care {TAG}", "amount": 10000, "cycle": "monthly", "next_bill_date": TODAY.isoformat(), **kw}
    return _ok(requests.post(f"{API}/plans", headers=sa, json=body), code)


def _get(sa, pid):
    return _ok(requests.get(f"{API}/plans/{pid}", headers=sa))


def _run(sa):
    return _ok(requests.post(f"{API}/reminders/run", headers=sa))["plans"]


def _mail(sa, on=True):
    _ok(requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": on, "host": "127.0.0.1", "port": 8025, "security": "none", "username": "", "password": "",
                                                                          "from_name": "Dotindot Creative", "from_email": "accounts@dotindot.in", "reply_to": ""}))


# ───────────── the dates and the maths ─────────────
def test_the_31st_stays_the_31st():
    p = {"anchor_day": 31, "prices": [{"from": "2026-01-31", "amount": 1, "cycle": "monthly"}]}
    d, seen = date(2026, 1, 31), []
    for _ in range(5):
        d = plans.after(p, d)
        seen.append(d.isoformat())
    assert seen == ["2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31", "2026-06-30"]
    p["prices"][0]["cycle"] = "yearly"
    assert plans.after({**p, "anchor_day": 29}, date(2028, 2, 29)).isoformat() == "2029-02-28"
    assert plans.after({**p, "prices": [{"from": "2026-01-31", "amount": 1, "cycle": "quarterly"}]}, date(2026, 11, 30)).isoformat() == "2027-02-28"


def test_what_a_period_is_called():
    p = {"anchor_day": 1, "prices": [{"from": "2026-01-01", "amount": 1, "cycle": "monthly"}]}
    assert plans.period_text(p, date(2027, 1, 1)) == "January 2027"
    assert plans.period_text({**p, "anchor_day": 21}, date(2026, 12, 21)) == "21 Dec 2026 – 20 Jan 2027"
    assert plans.period_text({"anchor_day": 21, "prices": [{"from": "2026-01-01", "amount": 1, "cycle": "yearly"}]}, date(2027, 1, 21)) == "21 Jan 2027 – 20 Jan 2028"


def test_a_plan_in_the_revenue_maths():
    today = date(2026, 12, 25)
    p = {"id": "p", "name": "Care", "client_id": "c", "status": "active", "start_date": "2026-01-10", "end_date": None, "anchor_day": 10,
         "prices": [{"from": "2026-01-10", "amount": 10000, "cycle": "monthly"}, {"from": "2026-07-10", "amount": 36000, "cycle": "quarterly"}],
         "pauses": [{"from": "2026-03-15", "to": "2026-05-15"}]}
    rows = plans.as_projects(p)
    month = lambda m, r=rows: sum(revenue.mrr_in_month(x, 2026, m, today) for x in r)          # noqa: E731
    assert [month(m) for m in range(1, 13)] == [10000, 10000, 0, 0, 10000, 10000, 12000, 12000, 12000, 12000, 12000, 12000]
    assert [r["continues"] for r in rows] == [True, True, False]
    # paused since October: this month and the months since then count nothing, the months before keep what they were
    q = {**p, "status": "paused", "pauses": p["pauses"] + [{"from": "2026-10-05", "to": None}]}
    rows = plans.as_projects(q)
    assert [month(m, rows) for m in range(8, 13)] == [12000, 12000, 0, 0, 0]
    assert sum(revenue.monthly(r) for r in rows if revenue.live_on(r, today) and r["status"] == "on_hold") == 12000
    assert plans.as_projects({**p, "status": "ended", "end_date": "2026-01-09"}) == []          # it never ran
    # a project's fee that moved to a plan isn't counted a second time
    pr = {"billing_type": "recurring", "recurring_amount": 9000, "billing_cycle": "monthly", "start_date": "2026-01-01", "status": "in_progress"}
    assert revenue.mrr_in_month(pr, 2026, 12, today) == 9000 and revenue.mrr_in_month({**pr, "plan_id": "p"}, 2026, 12, today) == 0


def test_no_gst_without_our_gstin():
    """Only a registered business may charge GST; a bill nobody types in must not add it by itself."""
    party = party_for({"name": "Acme", "state": "Tamil Nadu", "contacts": [{"name": "A", "email": ""}, {"name": "B", "email": "b@x.in", "phone": "98"}]})
    assert party.company == "Acme" and party.state_code == "33" and party.email == "b@x.in" and party.name == "A"
    assert tax_mode_for({"gstin": "", "state_code": "33"}, party) == "none"
    assert tax_mode_for({"gstin": "33ABCDE1234F1Z5", "state_code": "33"}, party) == "gst_intra"
    assert tax_mode_for({"gstin": "29ABCDE1234F1Z5", "state_code": "29"}, party) == "gst_inter"
    assert tax_mode_for({"gstin": "33ABCDE1234F1Z5", "state_code": "33", "lut": "AD33"}, party_for({"name": "Acme", "region": "Thailand"})) == "zero_rated"
    assert tax_mode_for({"gstin": "33ABCDE1234F1Z5", "state_code": "33"}, party_for({"name": "Acme", "region": "Thailand"})) == "none"


# ───────────── bills ─────────────
def test_the_first_bill_is_made_today_and_only_once(sa):
    c = _client(sa, "Once Foods")
    p = _plan(sa, c, bill_note="Updates, backups and small changes")
    assert p["first_bill"]["number"].startswith("INV/") and not p["first_bill"]["sent"] and p["state"] == "active" and p["mrr"] == 10000
    assert p["next"]["start"] == plans.after({"anchor_day": TODAY.day, "prices": [{"from": TODAY.isoformat(), "amount": 1, "cycle": "monthly"}]}, TODAY).isoformat()
    bill = _ok(requests.get(f"{API}/billing/docs/{p['first_bill']['id']}", headers=sa))
    assert bill["status"] == "draft" and bill["subtotal"] == 10000 and bill["items"][0]["details"] == "Updates, backups and small changes" and bill["client_id"] == c["id"]
    assert bill["date"] == TODAY.isoformat() and bill["due_date"] > bill["date"] and bill["title"].startswith(f"Website care {TAG} — ")
    before = len(_get(sa, p["id"])["bills"])
    _run(sa)
    _run(sa)
    assert len(_get(sa, p["id"])["bills"]) == before == 1


def test_two_people_making_the_same_bill_get_one(sa):
    c = _client(sa, "Race Foods")
    p = _plan(sa, c, next_bill_date=day(3))
    assert p["first_bill"] is None and _get(sa, p["id"])["bills"] == []
    other, out = _login("admin@dotindot.in"), []
    go = lambda h: out.append(requests.post(f"{API}/plans/{p['id']}/bill-now", headers=h, json={"start": day(3)}))       # noqa: E731
    ts = [threading.Thread(target=go, args=(h,)) for h in (sa, other)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    d = _get(sa, p["id"])
    periods = [b["plan_period"] for b in d["bills"]]
    assert periods == [day(3)] and sorted(r.status_code for r in out) == [200, 409]
    assert requests.post(f"{API}/plans/{p['id']}/bill-now", headers=sa).status_code == 400       # and nobody can bill a whole period ahead


def test_a_bill_can_be_made_some_days_before(sa):
    c = _client(sa, "Early Foods")
    p = _plan(sa, c, cycle="yearly", amount=30000, next_bill_date=day(20), days_before=30)       # its day was 10 days ago
    bill = _ok(requests.get(f"{API}/billing/docs/{p['first_bill']['id']}", headers=sa))
    assert bill["date"] == TODAY.isoformat() and bill["due_date"] == day(20)                     # never due before the period it pays for
    later = _plan(sa, _client(sa, "Later Foods"), next_bill_date=day(20), days_before=15)
    assert later["first_bill"] is None and later["next"]["made_on"] == day(5)
    short = _plan(sa, _client(sa, "Short Foods"), due_days=3)
    assert _ok(requests.get(f"{API}/billing/docs/{short['first_bill']['id']}", headers=sa))["due_date"] == day(3)


def test_sent_only_when_it_went_out(sa):
    """By itself to the client: marked sent when the email left, a draft with the reason when it couldn't."""
    _mail(sa, True)
    mail = f"kavin.{TAG}@example.com"
    good, silent = _client(sa, "Mailed Foods", email=mail), _client(sa, "Silent Foods")
    p = _plan(sa, good, auto="send")
    assert p["first_bill"]["sent"] and p["first_bill"]["why"] == "" and p["problem"] is None
    bill = _ok(requests.get(f"{API}/billing/docs/{p['first_bill']['id']}", headers=sa))
    assert bill["status"] == "sent" and any("sent by email" in h["event"] for h in bill["history"])
    got = [m for m in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if mail in json.dumps(m)]
    assert len(got) == 1, got
    raw = json.dumps(got[0])
    assert bill["number"] in raw and "/app/share/" in raw and "application/pdf" in raw
    # the reminder job leaves it alone today: the client has just heard about it
    _ok(requests.post(f"{API}/reminders/run", headers=sa))
    assert len([m for m in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if mail in json.dumps(m)]) == 1
    q = _plan(sa, silent, auto="send")
    assert not q["first_bill"]["sent"] and "no email address or phone" in q["first_bill"]["why"] and "couldn't be sent" in q["problem"]["text"]
    assert _ok(requests.get(f"{API}/billing/docs/{q['first_bill']['id']}", headers=sa))["status"] == "draft"
    _mail(sa, False)
    r = _plan(sa, _client(sa, "Off Foods", email=f"off.{TAG}@example.com"), auto="send")
    assert not r["first_bill"]["sent"] and "isn't set up" in r["first_bill"]["why"]
    # the team can send a draft later, from the bill itself
    _mail(sa, True)
    s = _ok(requests.post(f"{API}/billing/docs/{r['first_bill']['id']}/send", headers=sa, json={"channels": ["email"]}))
    assert s["sent"] and s["status"] == "sent" and s["to"] == [f"off.{TAG}@example.com"]
    _mail(sa, False)
    s = _ok(requests.post(f"{API}/billing/docs/{q['first_bill']['id']}/send", headers=sa, json={}))
    assert not s["sent"] and s["status"] == "draft" and s["wa_link"].startswith("https://wa.me/")


def test_a_bill_that_cant_be_made_keeps_its_period(sa):
    c = _client(sa, "Broken Foods")
    p = _plan(sa, c, next_bill_date=day(2))
    from_db = _ok(requests.put(f"{API}/workspace/clients/{c['id']}", headers=sa, json={"billing": {"company": "Broken Foods", "gstin": "NOT-A-GSTIN"}}))
    assert from_db
    r = requests.post(f"{API}/plans/{p['id']}/bill-now", headers=sa)
    assert r.status_code == 400 and "GSTIN" in r.json()["detail"]
    d = _get(sa, p["id"])
    assert d["next_bill_date"] == day(2) and "GSTIN" in d["problem"]["text"] and d["bills"] == []
    _ok(requests.put(f"{API}/workspace/clients/{c['id']}", headers=sa, json={"billing": {"company": "Broken Foods"}}))
    assert _ok(requests.post(f"{API}/plans/{p['id']}/bill-now", headers=sa))["problem"] is None
    assert len(_get(sa, p["id"])["bills"]) == 1


def test_no_pile_of_old_bills(sa):
    c = _client(sa, "Old Foods")
    r = requests.post(f"{API}/plans", headers=sa, json={"client_id": c["id"], "name": "Care", "amount": 5000, "cycle": "monthly", "next_bill_date": day(-200)})
    assert r.status_code == 400 and "several bills at once" in r.json()["detail"]
    p = _plan(sa, c, amount=5000, next_bill_date=day(-10))                                        # one missed period is fine: it's billed today
    d = _get(sa, p["id"])
    assert len(d["bills"]) == 1 and d["bills"][0]["plan_period"] == day(-10) and d["next_bill_date"] > TODAY.isoformat()


@pytest.mark.parametrize("body,why", [
    ({"amount": 0}, None), ({"amount": -5}, None), ({"cycle": "weekly"}, "every month"), ({"name": "  "}, "name"), ({"next_bill_date": "soon"}, "2026-11-30"), ({"next_bill_date": ""}, "first bill"),
    ({"days_before": 4}, "days before"), ({"auto": "maybe"}, "draft to check"), ({"end_date": day(-1)}, "after the first bill"), ({"start_date": day(5)}, "after its first bill"),
    ({"service": "plumbing"}, "service"), ({"project_id": "nope"}, "isn't this client's"), ({"next_bill_date": day(1000)}, "two years")])
def test_what_it_asks_for(sa, body, why):
    c = _client(sa, f"Check {uuid.uuid4().hex[:4]}")
    r = requests.post(f"{API}/plans", headers=sa, json={"client_id": c["id"], "name": "Care", "amount": 5000, "cycle": "monthly", "next_bill_date": TODAY.isoformat(), **body})
    assert r.status_code in (400, 422) and (why is None or why in r.json()["detail"]), r.text


# ───────────── changing it ─────────────
def test_a_new_price_counts_from_the_next_bill(sa):
    c = _client(sa, "Price Foods")
    p = _plan(sa, c)
    nxt = p["next"]["start"]
    d = _ok(requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"amount": 12000}))
    assert d["amount"] == 10000 and d["new_price"] == {"amount": 12000, "cycle": "monthly", "from": nxt, "label": "₹12,000 / month"} and d["next"]["amount"] == 12000 and d["mrr"] == 10000
    d = _ok(requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"amount": 12500}))           # changed again before it counted: one new price, not two
    assert d["new_price"]["amount"] == 12500 and len(_get(sa, p["id"])["prices"]) == 2
    d = _ok(requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"amount": 9000, "price_from": "always"}))
    assert d["amount"] == 9000 and d["new_price"] is None and len(_get(sa, p["id"])["prices"]) == 1
    fresh = _plan(sa, _client(sa, "Fresh Foods"), next_bill_date=day(9))                          # nothing billed yet: simply another price and date
    d = _ok(requests.put(f"{API}/plans/{fresh['id']}", headers=sa, json={"amount": 7000, "cycle": "quarterly", "next_bill_date": day(15)}))
    assert d["amount"] == 7000 and d["cycle"] == "quarterly" and d["new_price"] is None and d["start_date"] == day(15) == d["next"]["start"]
    r = requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"next_bill_date": TODAY.isoformat()})
    assert r.status_code == 400 and "already made" in r.json()["detail"]


def test_pause_go_on_and_end(sa):
    c = _client(sa, "Pause Foods")
    p = _plan(sa, c)
    d = _ok(requests.post(f"{API}/plans/{p['id']}/pause", headers=sa))
    assert d["state"] == "paused" and d["mrr"] == 0 and d["next"] is None and d["paused_since"] == TODAY.isoformat()
    assert requests.post(f"{API}/plans/{p['id']}/bill-now", headers=sa).status_code == 400
    assert requests.post(f"{API}/plans/{p['id']}/pause", headers=sa).status_code == 400
    assert _ok(requests.get(f"{API}/clients/{c['id']}", headers=sa))["revenue"]["mrr"] == 0
    r = requests.post(f"{API}/plans/{p['id']}/resume", headers=sa, json={"next_bill_date": TODAY.isoformat()})
    assert r.status_code == 400 and "already has a bill" in r.json()["detail"]
    d = _ok(requests.post(f"{API}/plans/{p['id']}/resume", headers=sa, json={"next_bill_date": day(12)}))
    assert d["state"] == "active" and d["next"]["start"] == day(12) and d["mrr"] == 10000
    d = _ok(requests.post(f"{API}/plans/{p['id']}/end", headers=sa, json={"end_date": day(20), "reason": "Moving in house"}))
    assert d["state"] == "active" and d["end_date"] == day(20) and d["next"]["start"] == day(12)
    d = _ok(requests.post(f"{API}/plans/{p['id']}/end", headers=sa, json={}))
    assert d["state"] == "ended" and d["mrr"] == 0 and d["next"] is None and d["end_reason"] == ""
    assert requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"amount": 1}).status_code == 400
    ahead = _plan(sa, _client(sa, "Ahead Foods"), next_bill_date=day(10), days_before=15)         # billed for a period that then doesn't come
    d = _ok(requests.post(f"{API}/plans/{ahead['id']}/end", headers=sa, json={}))
    assert [b["number"] for b in d["made_ahead"]] == [ahead["first_bill"]["number"]]


def test_a_cancelled_bill_can_be_made_again(sa):
    p = _plan(sa, _client(sa, "Again Foods"))
    _ok(requests.post(f"{API}/billing/docs/{p['first_bill']['id']}/status", headers=sa, json={"status": "cancelled"}))
    d = _ok(requests.put(f"{API}/plans/{p['id']}", headers=sa, json={"next_bill_date": TODAY.isoformat()}))
    assert d["next"]["start"] == TODAY.isoformat()
    assert _run(sa)["made"] >= 1
    assert [b["status"] for b in _get(sa, p["id"])["bills"]].count("draft") == 1


# ───────────── counted once, everywhere ─────────────
def test_mrr_and_arr_count_it_everywhere(sa):
    c = _client(sa, "Counted Foods")
    was = _ok(requests.get(f"{API}/revenue/summary", headers=sa))
    p = _plan(sa, c, amount=36000, cycle="quarterly", service="web")
    now = _ok(requests.get(f"{API}/revenue/summary", headers=sa))
    assert round(now["mrr"] - was["mrr"], 2) == 12000 and round(now["arr"] - was["arr"], 2) == 144000 and now["plans"] == was["plans"] + 1
    row = next(x for x in now["by_client"] if x["client_id"] == c["id"])
    assert row["mrr"] == 12000 and row["since"] == TODAY.isoformat()
    b = next(x for x in now["bills"] if x.get("plan_id") == p["id"])
    assert b["amount"] == 36000 and b["invoice"]["number"] == p["first_bill"]["number"] and now["bills_open"] == was["bills_open"]
    one = _ok(requests.get(f"{API}/clients/{c['id']}", headers=sa))
    assert one["revenue"]["mrr"] == 12000 and one["recurring"] and one["plans"][0]["id"] == p["id"] and one["revenue"]["plans"] == 1
    listed = next(x for x in _ok(requests.get(f"{API}/clients", headers=sa, params={"billing": "recurring"})) if x["id"] == c["id"])
    assert listed["mrr"] == 12000 and listed["arr"] == 144000
    ceo = _ok(requests.get(f"{API}/ceo/dashboard", headers=sa))
    assert ceo["mrr"]["value"] == now["mrr"]
    loc = _ok(requests.get(f"{API}/locations/insights", headers=sa))
    assert loc["kpis"]["mrr"] <= now["mrr"]
    assert _ok(requests.get(f"{API}/plans", headers=sa))["totals"]["mrr"] >= 12000


def _project(sa, client, **kw):
    return _ok(requests.post(f"{API}/projects", headers=sa, json={"client_id": client["id"], "name": f"Portal {TAG}", "service": "software", **kw}))


def test_a_finished_projects_fee_moves_to_its_plan(sa):
    c = _client(sa, "Moved Foods")
    pr = _project(sa, c, name=f"Shop ERP {TAG}", billing_type="recurring", recurring_amount=20000, billing_cycle="monthly", start_date=day(-40), budget=50000)
    _ok(requests.put(f"{API}/projects/{pr['id']}", headers=sa, json={"status": "completed"}))
    s = next(x for x in _ok(requests.get(f"{API}/plans/suggestions", headers=sa))["projects"] if x["project_id"] == pr["id"])
    assert s["finished"] and s["amount"] == 20000 and s["cycle"] == "monthly" and s["name"] == f"Shop ERP {TAG} maintenance" and s["start_date"] == day(-40)
    assert s["late"] and s["next_bill_date"] <= TODAY.isoformat()                                 # last month's bill was never made
    body = {k: s[k] for k in ("project_id", "client_id", "name", "amount", "cycle", "service", "next_bill_date", "start_date")}
    out = _ok(requests.post(f"{API}/plans/bulk", headers=sa, json={"plans": [body, {**body, "amount": 1}]}))
    assert out["started"] == 1 and out["bills"] == 1 and "already has a plan" in out["results"][1]["error"]
    pid = out["results"][0]["id"]
    got = _ok(requests.get(f"{API}/projects/{pr['id']}", headers=sa))
    assert got["billing_type"] == "one_time" and got["plan"]["id"] == pid and got["plan"]["label"] == "₹20,000 / month"
    assert _ok(requests.get(f"{API}/clients/{c['id']}", headers=sa))["revenue"]["mrr"] == 20000    # the plan's, once
    ids = lambda t: [x["id"] for x in _ok(requests.get(f"{API}/projects", headers=sa, params={"billing_type": t, "client_id": c["id"]}))]       # noqa: E731
    assert pr["id"] in ids("one_time") and pr["id"] not in ids("recurring")
    assert not any(x["project_id"] == pr["id"] for x in _ok(requests.get(f"{API}/plans/suggestions", headers=sa))["projects"])
    # without its plan the fee is the project's again; its bills stay
    bill = _get(sa, pid)["bills"][0]["id"]
    _ok(requests.delete(f"{API}/records/plans/{pid}", headers=sa))
    assert _ok(requests.get(f"{API}/projects/{pr['id']}", headers=sa))["billing_type"] == "recurring"
    assert _ok(requests.get(f"{API}/billing/docs/{bill}", headers=sa))["client_id"] == c["id"]
    _ok(requests.post(f"{API}/plans/suggestions/{pr['id']}/skip", headers=sa))
    assert not any(x["project_id"] == pr["id"] for x in _ok(requests.get(f"{API}/plans/suggestions", headers=sa))["projects"])


def test_draft_invoices_for_projects_leave_plans_alone(sa):
    c = _client(sa, "Both Foods")
    p = _plan(sa, c, next_bill_date=day(1))
    r = _ok(requests.post(f"{API}/revenue/draft-invoices", headers=sa, json={}))
    assert not any(x["client"] == c["name"] for x in r["created"] + r["skipped"])
    assert _get(sa, p["id"])["bills"] == []


# ───────────── who may ─────────────
def _person(sa, role, branches=None):
    mail = f"{role}.{uuid.uuid4().hex[:6]}@example.com"
    u = _ok(requests.post(f"{API}/users", headers=sa, json={"name": f"{role.title()} {TAG}", "email": mail, "password": PW, "role": role}))
    if branches:
        _ok(requests.put(f"{API}/access/users/{u['id']}/branches", headers=sa, json={"assignments": [{"branch_id": b, "branch_role": "manager"} for b in branches]}))
    return _login(mail), u


def _branch(sa, name):
    return _ok(requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"{name} {TAG}", "city": "Salem", "state": "Tamil Nadu", "status": "active"}))


def test_who_may_see_and_change_plans(sa):
    here, there = _branch(sa, "Here"), _branch(sa, "There")
    c1, c2 = _client(sa, "Here Foods", branch_id=here["id"]), _client(sa, "There Foods", branch_id=there["id"])
    p1, p2 = _plan(sa, c1), _plan(sa, c2)
    fin, _ = _person(sa, "finance", [here["id"]])
    ids = {x["id"] for x in _ok(requests.get(f"{API}/plans", headers=fin))["plans"]}
    assert p1["id"] in ids and p2["id"] not in ids
    assert requests.get(f"{API}/plans/{p2['id']}", headers=fin).status_code == 403
    for call in ("pause", "bill-now", "end"):
        assert requests.post(f"{API}/plans/{p2['id']}/{call}", headers=fin, json={}).status_code == 403
    assert requests.post(f"{API}/plans", headers=fin, json={"client_id": c2["id"], "name": "x", "amount": 5, "next_bill_date": day(1)}).status_code == 403
    out = _ok(requests.post(f"{API}/plans/bulk", headers=fin, json={"plans": [{"client_id": c2["id"], "name": "x", "amount": 5, "next_bill_date": day(1)}]}))
    assert out["started"] == 0 and "outside your access" in out["results"][0]["error"]
    assert _ok(requests.put(f"{API}/plans/{p1['id']}", headers=fin, json={"note": "ok"}))["note"] == "ok"
    pm, _ = _person(sa, "pm")
    assert requests.get(f"{API}/plans", headers=pm).status_code == 200 and requests.post(f"{API}/plans/{p1['id']}/pause", headers=pm).status_code == 403
    emp, _ = _person(sa, "employee")
    assert requests.get(f"{API}/plans", headers=emp).status_code == 403 and requests.get(f"{API}/plans/{p1['id']}", headers=emp).status_code == 403
    assert "plan" not in str([x.get("plan") for x in _ok(requests.get(f"{API}/projects", headers=emp))]).lower().replace("none", "")
    assert requests.get(f"{API}/plans").status_code == 401


def _dot_says(sa, client_id, question):
    """Dot's answer for this client. While another test file has an AI connected, the stand-in for the AI answers: then what it was told about the client."""
    ask = f"{question} ({uuid.uuid4().hex[:6]})"
    r = _ok(requests.post(f"{API}/client-assistant/try", headers=sa, json={"client_id": client_id, "text": ask}))
    if r["mode"] != "ai":
        return r["answer"]["text"]
    sent = requests.get(f"{STUB}/_inbox", params={"kind": "assistant"}).json()
    return next(json.dumps(x["body"], ensure_ascii=False) for x in reversed(sent) if ask in str(x["body"]["messages"][-1]["content"]))


def test_the_client_sees_their_plans_and_dot_knows_them(sa):
    c = _client(sa, "Seen Foods")
    p = _plan(sa, c, note="margin is thin", next_bill_date=day(6))
    mail = f"portal.{TAG}@example.com"
    _ok(requests.post(f"{API}/clients/{c['id']}/portal-users", headers=sa, json={"name": "Kavin", "email": mail, "password": "Client@2026"}))
    tok = _ok(requests.post(f"{API}/portal/login", json={"email": mail, "password": "Client@2026"}))["access_token"]
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    got = _ok(requests.get(f"{API}/portal/billing", headers=h))["plans"]
    assert len(got) == 1 and got[0]["label"] == "₹10,000 / month" and got[0]["next_bill_date"] == day(6) and "thin" not in json.dumps(got) and "id" not in got[0]
    _ok(requests.post(f"{API}/portal/assistant/messages", headers=h, json={"text": "How much do I have to pay?"}))
    said = _dot_says(sa, c["id"], "How much do I have to pay?")
    assert f"Website care {TAG}" in said and "10,000" in said, said[-1500:]
    _ok(requests.post(f"{API}/plans/{p['id']}/end", headers=sa, json={}))
    assert _ok(requests.get(f"{API}/portal/billing", headers=h))["plans"] == []


def test_downloads_and_reports(sa):
    _plan(sa, _client(sa, "Sheet Foods"))
    for fmt in ("pdf", "xlsx"):
        r = requests.get(f"{API}/exports/plans", headers=sa, params={"format": fmt, "search": "Sheet"})
        assert r.status_code == 200 and len(r.content) > 1000
    r = _ok(requests.post(f"{API}/reports/custom/preview", headers=sa, json={"module": "plans", "filters": {"status": "active"}, "columns": [], "branches": []}))
    assert any("Sheet Foods" in json.dumps(x) for x in r["rows"])
    r = _ok(requests.post(f"{API}/reports/custom/preview", headers=sa, json={"module": "projects", "filters": {"billing_type": "recurring"}, "columns": [], "branches": []}))
    assert all(x["billing"] != "One-time" for x in r["rows"])
