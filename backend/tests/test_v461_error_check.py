"""v4.6.1 — the complete error check: odd input is turned away, emptied fields and old bad records don't break pages, "today" is India's
day, every report opens, and an unforeseen error is a sentence people can read."""
import base64
import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")   # the rules below need no database; importing them must not need one either
os.environ.setdefault("DB_NAME", "x")
os.environ.setdefault("JWT_SECRET", "x")
if "CRED_ENCRYPTION_KEY" not in os.environ:
    from cryptography.fernet import Fernet
    os.environ["CRED_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
from clock import ist_day, ist_span, ist_today, read_day  # noqa: E402
from input_guard import address_problem, body_problem  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def client(sa):
    c = requests.post(f"{API}/clients", headers=sa, json={"name": f"T461 Client {TAG}", "contacts": [{"name": "Asha", "phone": "9876543210"}],
                                                          "contracts": [{"title": "Yearly care", "value": 120000, "expiry_date": "2027-03-31"}]}).json()
    yield c
    requests.delete(f"{API}/records/clients/{c['id']}", headers=sa, params={"permanent": True})


# ---------------------------------------------------------------- 1. what comes in
@pytest.mark.parametrize("body,said", [
    ({"date": "2026-13-45"}, "Date: use a real date"), ({"next_renewal_date": "next week"}, "Next renewal date: use a real date"),
    ({"contracts": [{"title": "A", "expiry_date": "31/12/2026"}]}, "Expiry date: use a real date"), ({"renews_on": "0026-12-31"}, "pick a year from 1900"),
    ({"month": "2026-13"}, "Month: use a month (YYYY-MM)"), ({"name": "a\u0000b"}, "hidden character"), ({"note": {"deep": ["x\u0000"]}}, "hidden character")])
def test_a_body_that_cannot_be_right_is_refused(body, said):
    assert said in (body_problem(json.dumps(body).encode()) or "")


@pytest.mark.parametrize("raw", [b'{"amount": NaN}', b'{"amount": -Infinity}', b'{"amount": 1e999}', b'{"amount": 1e308}', b'{"n": 99999999999999999999999}'])
def test_numbers_that_are_not_numbers_are_refused(raw):
    assert "number" in body_problem(raw)


@pytest.mark.parametrize("body", [
    {"date": "2026-12-24", "due_date": "", "end_date": None, "expiry_date": "2027-02-28T10:00:00+05:30"}, {"runs_on": "dotindot server", "month": "2026-12"},
    {"rows": [{"date": "24/12/2026", "amount": 5}]},                                 # an import reads several date styles itself
    {"amount": 1e12, "ad_account": 1234567890123456, "text": "தமிழ் 🙂 \\u0000 as text"}, [], {}])
def test_ordinary_input_passes(body):
    assert body_problem(json.dumps(body).encode()) is None


def test_filters_must_be_real_too():
    assert "Date from" in address_problem("/api/reports/template/overview", "date_from=0002-12-20&date_to=2026-12-31")
    assert "Month" in address_problem("/api/gst/returns", "month=2026-00") and "End" in address_problem("/api/growth/overview", "end=2026-13")
    assert "hidden" in address_problem("/api/search", "q=a%00b")
    for fine in ("date_from=2026-01-01&date_to=", "q=(2026&start=&end=2026-12-31T23:59:59", "month=2026-12", "week=2026-12-21", "owner=dotindot&months=2&end=2026-12"):
        assert address_problem("/api/x", fine) is None


def test_the_app_says_it_plainly_and_quickly(sa):
    """Typing a year by hand used to ask for a report over two thousand years, which kept the whole app busy for half a minute."""
    t = time.time()
    r = requests.get(f"{API}/reports/template/attendance", headers=sa, params={"date_from": "0002-12-20", "date_to": "2026-12-31"})
    assert r.status_code == 400 and "pick a year from 2000" in r.json()["detail"] and time.time() - t < 3
    r = requests.post(f"{API}/passwords", headers=sa, json={"name": f"T461 {TAG}", "username": "a", "password": "b", "last_password_changed": "2026-13-45"})
    assert r.status_code == 400 and r.json()["detail"].startswith("Last password changed: use a real date")
    r = requests.post(f"{API}/finance/transactions", headers=sa, data='{"type": "income", "date": "2026-12-01", "amount": NaN, "category": "other"}')
    assert r.status_code == 400 and "isn't a number" in r.json()["detail"]
    assert requests.get(f"{API}/search", headers=sa, params={"q": "a\x00"}).status_code == 400


@pytest.mark.parametrize("raw", [b"[]", b"null", b'"text"', b"5", b"{bad", b"\xff\xfe", b""])
def test_a_body_that_is_not_an_object_never_breaks_the_app(sa, raw):
    for path in ("/clients", "/finance/transactions", "/intake/website", "/chat", "/auth/login"):
        assert requests.post(f"{API}{path}", headers=sa, data=raw).status_code in (400, 422), path


# ---------------------------------------------------------------- 2. fields people (or an AI) empty
def test_emptied_lists_and_amounts_keep_every_page_open(sa, client):
    lead = requests.post(f"{API}/sales/leads", headers=sa, json={"name": f"T461 Lead {TAG}", "estimated_value": 50000}).json()
    project = requests.post(f"{API}/projects", headers=sa, json={"name": f"T461 Project {TAG}", "client_id": client["id"], "budget": 1000}).json()
    asset = requests.post(f"{API}/assets", headers=sa, json={"name": f"T461 Laptop {TAG}", "purchase_value": 60000}).json()
    try:
        for path, body in ((f"/clients/{client['id']}", {"contracts": None, "contacts": None, "status": None, "city": None}),
                           (f"/sales/leads/{lead['id']}", {"estimated_value": None}), (f"/projects/{project['id']}", {"team_member_ids": None, "budget": None, "milestones": None}),
                           (f"/assets/{asset['id']}", {"purchase_value": None})):
            assert requests.put(f"{API}{path}", headers=sa, json=body).status_code == 200, path
        c = requests.get(f"{API}/clients/{client['id']}", headers=sa).json()
        assert c["contracts"] == [] and c["contacts"] == [] and c["status"] == "active"          # a list empties, a status stays as it was
        assert requests.get(f"{API}/projects/{project['id']}", headers=sa).json()["budget"] == 0
        for path in ("/clients", "/notifications", "/dashboard/stats", "/sales/overview", "/sales/hud", "/ceo/dashboard", "/assets/stats", "/locations/compare", "/projects"):
            assert requests.get(f"{API}{path}", headers=sa).status_code == 200, path
    finally:
        for coll, i in (("leads", lead["id"]), ("projects", project["id"]), ("assets", asset["id"])):
            requests.delete(f"{API}/records/{coll}/{i}", headers=sa, params={"permanent": True})


def test_what_a_record_needs_cannot_be_emptied(sa, client):
    r = requests.put(f"{API}/clients/{client['id']}", headers=sa, json={"name": None})
    assert r.status_code == 422 and "Name can't be empty" in json.dumps(r.json())
    tx = requests.post(f"{API}/finance/transactions", headers=sa, json={"type": "income", "date": "2026-12-01", "amount": 10, "category": "other"}).json()
    try:
        assert requests.put(f"{API}/finance/transactions/{tx['id']}", headers=sa, json={"amount": None}).status_code == 422
        assert requests.put(f"{API}/finance/transactions/{tx['id']}", headers=sa, json={"client_id": None}).status_code == 200      # this one may be empty
    finally:
        requests.delete(f"{API}/records/transactions/{tx['id']}", headers=sa, params={"permanent": True})


def test_an_old_bad_date_in_one_record_breaks_nothing():
    from revenue import to_date
    from routes_daily import _hm_to_min
    from routes_passwords import _due_info
    from routes_payroll import _month_label
    assert _due_info({"last_password_changed": "2026-13-45"}, "2026-12-24") == (None, "unknown")
    assert _due_info({"last_password_changed": "2026-01-01", "change_interval_days": 90}, "2026-12-24") == ("2026-04-01", "overdue")
    assert to_date("soon") is None and to_date("2026-12-24T20:00:00+00:00") == date(2026, 12, 25)
    assert _hm_to_min("soon") == 0 and _hm_to_min("09:30") == 570 and _month_label("soon") == "soon" and _month_label("2026-12") == "December 2026"


# ---------------------------------------------------------------- 3. sheets and exports
@pytest.mark.parametrize("text,day", [("24/12/2026", "2026-12-24"), ("24-12-26", "2026-12-24"), ("1/2/2026", "2026-02-01"), ("12/24/2026", "2026-12-24"),
                                      ("24 Dec 2026", "2026-12-24"), ("Dec 24, 2026", "2026-12-24"), ("2026-12-24T10:15:00+05:30", "2026-12-24"),
                                      ("31/02/2026", None), ("2026-13-45", None), ("soon", None), ("", None), (None, None)])
def test_dates_the_way_sheets_write_them(text, day):
    assert read_day(text) == day


def test_imported_leads_keep_their_dates_and_amounts(sa, client):
    """24/12/2026 used to become today and ₹45,000 used to become 0, without a word."""
    rows = [{"full_name": "Kavin", "phone_number": "9876500001", "created_time": "03/11/2026", "value": "₹45,000", "platform": "ig"},
            {"name": "Meena", "phone": "9876500002", "date": "2026-11-05", "value": "12000.50", "source": "google"},
            {"name": "Ravi", "email": "ravi@example.com", "date": "sometime", "value": "ask"}, {"notes": "nobody"}]
    r = requests.post(f"{API}/client-leads/import", headers=sa, json={"client_id": client["id"], "rows": rows}).json()
    assert r == {"imported": 3, "skipped": 1, "dates_unread": 1, "values_unread": 1}
    got = requests.get(f"{API}/client-leads", headers=sa, params={"client_id": client["id"], "start": "2026-01-01", "end": "2030-12-31"}).json()
    got = {x["name"]: x for x in (got if isinstance(got, list) else got.get("leads") or got.get("items"))}
    assert (got["Kavin"]["date"], got["Kavin"]["value"], got["Kavin"]["source"], got["Kavin"]["phone"]) == ("2026-11-03", 45000, "instagram", "9876500001")
    assert (got["Meena"]["date"], got["Meena"]["value"], got["Meena"]["source"]) == ("2026-11-05", 12000.5, "google_ads")
    assert got["Ravi"]["date"] == ist_today().isoformat() and got["Ravi"]["value"] == 0


# ---------------------------------------------------------------- 4. the day in India
def test_saved_moments_belong_to_their_day_in_india():
    assert ist_day("2026-11-30T20:30:00+00:00") == "2026-12-01"                       # 2 in the morning on the 1st
    assert ist_day("2026-11-30T18:29:59.123456+00:00") == "2026-11-30" and ist_day("2026-11-30T18:30:00Z") == "2026-12-01"
    assert ist_day("2026-12-24") == "2026-12-24" and ist_day(None) == "" and ist_day("") == ""
    span = ist_span("2026-12-01", "2026-12-31")
    assert span == {"$gte": "2026-11-30T18:30:00", "$lt": "2026-12-31T18:30:00"} and ist_span(None, None) == {}
    inside = lambda t: span["$gte"] <= t < span["$lt"]
    assert inside("2026-11-30T18:30:00.000001+00:00") and inside("2026-12-31T18:29:59.999999+00:00") and not inside("2026-12-31T18:30:00.5+00:00")
    assert ist_today() == (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()


def test_the_backend_has_one_clock():
    """date.today() is the server's day: on UTC, still yesterday until 5:30 in the morning."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for f in sorted(os.listdir(here)):
        if f.endswith(".py") and f != "clock.py":
            src = open(os.path.join(here, f), encoding="utf-8").read()
            assert "date.today()" not in src and "datetime.now(timezone.utc).date()" not in src, f"{f}: use clock.ist_today()"


# ---------------------------------------------------------------- 5. reports, logs, errors
def test_every_report_opens_and_downloads(sa):
    keys = [t["key"] for t in requests.get(f"{API}/reports/templates", headers=sa).json()]
    assert "location-comparison" in keys and len(keys) >= 18
    period = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    for k in keys:
        r = requests.get(f"{API}/reports/template/{k}", headers=sa, params=period)
        assert r.status_code == 200, f"{k}: {r.text[:200]}"
        for f in ("pdf", "xlsx"):
            r = requests.get(f"{API}/reports/template/{k}/export", headers=sa, params={**period, "format": f})
            assert r.status_code == 200 and len(r.content) > 1000, f"{k}.{f}: {r.text[:200]}"


def test_location_comparison_report_matches_the_locations_page(sa):
    page = {b["name"]: b for b in requests.get(f"{API}/locations/compare", headers=sa).json()}
    d = requests.get(f"{API}/reports/template/location-comparison", headers=sa, params={"date_from": "2020-01-01", "date_to": "2030-12-31"}).json()
    rows = d["sections"][0]["rows"]
    assert rows and {r["name"] for r in rows} == set(page)
    for r in rows:                      # over all the years, "in the period" and "all-time" are the same money
        assert r["period_revenue"] == r["revenue"] == page[r["name"]]["revenue"], r["name"]
    for email, code in (("finance@dotindot.in", 200), ("sales@dotindot.in", 403)):
        assert requests.get(f"{API}/reports/template/location-comparison", headers=_login(email)).status_code == code


def test_clearing_logs_needs_a_real_date(sa):
    """Compared as text, a word sorts after every date: "before: soon" would have emptied the whole log."""
    count = lambda: requests.get(f"{API}/logs/meta", headers=sa).json()["total_logs"]
    n = count()
    assert n > 0 and requests.post(f"{API}/records/activity_logs/purge", headers=sa, json={"confirm": "DELETE", "before": "soon"}).status_code == 400
    assert count() >= n
    assert requests.post(f"{API}/records/activity_logs/purge", headers=sa, json={"confirm": "DELETE", "before": "2001-01-01"}).json()["purged"] == 0


def test_an_unforeseen_error_is_a_sentence():
    import asyncio
    import server
    r = asyncio.run(server._unexpected(None, RuntimeError("secret detail")))
    assert r.status_code == 500 and "Something went wrong on our side" in json.loads(r.body)["detail"] and b"secret" not in r.body
    assert {c.cls.__name__ for c in server.app.user_middleware} >= {"InputGuard"}


# ---------------------------------------------------------------- 6. permissions given and taken away
@pytest.fixture(scope="module")
def people(sa):
    made = {}
    for key, role in (("boss", "admin"), ("staff", "employee"), ("hr", "hr")):
        email = f"t461-{key}-{TAG}@dotindot.in"
        u = requests.post(f"{API}/users", headers=sa, json={"name": f"T461 {key} {TAG}", "email": email, "password": PASSWORD, "role": role}).json()
        made[key] = {"id": u["id"], "h": _login(email)}
    yield made
    for u in made.values():
        requests.delete(f"{API}/users/{u['id']}", headers=sa)


def _set(sa, person, **overrides):
    r = requests.put(f"{API}/access/users/{person['id']}/permissions", headers=sa, json={"overrides": {k.replace("__", "."): v for k, v in overrides.items()}})
    assert r.status_code == 200, r.text


def test_a_permission_taken_away_closes_its_downloads_and_reports(sa, people):
    """The page closed, but the Excel download and the reports used to stay open."""
    boss = people["boss"]
    custom = {"module": "ledger", "columns": ["date", "amount"], "filters": {}}
    opens = lambda: [requests.get(f"{API}/exports/ledger", headers=boss["h"], params={"format": "xlsx"}).status_code,
                     requests.get(f"{API}/reports/template/monthly-financial", headers=boss["h"]).status_code,
                     requests.get(f"{API}/reports/template/cash-flow/export", headers=boss["h"], params={"format": "pdf"}).status_code,
                     requests.post(f"{API}/reports/custom/preview", headers=boss["h"], json=custom).status_code]
    assert opens() == [200, 200, 200, 200]
    _set(sa, boss, finance__ledger=False)
    assert opens() == [403, 403, 403, 403]
    keys = {t["key"] for t in requests.get(f"{API}/reports/templates", headers=boss["h"]).json()}
    assert not keys & {"monthly-financial", "cash-flow"} and "attendance" in keys
    assert "ledger" not in {m["key"] for m in requests.get(f"{API}/reports/custom/meta", headers=boss["h"]).json()}
    _set(sa, boss, finance__expenses=False)
    mine = requests.get(f"{API}/finance/expenses", headers=boss["h"])
    assert mine.status_code == 200 and mine.json() == []                       # only their own, and they have none
    _set(sa, boss)
    assert opens() == [200, 200, 200, 200]


def test_every_download_closes_with_its_module(sa, people):
    import routes_exports
    boss = people["boss"]
    for name, spec in routes_exports.DATASETS.items():
        if not spec.get("key"):
            assert name in ("expenses", "holidays"), f"{name}: which permission does this download belong to?"
            continue
        requests.put(f"{API}/access/users/{boss['id']}/permissions", headers=sa, json={"overrides": {spec["key"]: False}})
        assert requests.get(f"{API}/exports/{name}", headers=boss["h"], params={"format": "xlsx"}).status_code == 403, name
    _set(sa, boss)


def test_a_permission_given_opens_its_module(sa, people):
    """The menu showed Finance → Ledger, and the page then refused them."""
    staff = people["staff"]
    assert requests.get(f"{API}/finance/transactions", headers=staff["h"]).status_code == 403
    _set(sa, staff, finance__ledger=True)
    for path in ("/finance/transactions", "/finance/overview", "/exports/ledger?format=xlsx"):
        assert requests.get(f"{API}{path}", headers=staff["h"]).status_code == 200, path
    tx = requests.post(f"{API}/finance/transactions", headers=staff["h"], json={"type": "expense", "date": "2026-12-01", "amount": 5, "category": "misc"})
    assert tx.status_code == 200, tx.text
    assert requests.delete(f"{API}/finance/transactions/{tx.json()['id']}", headers=staff["h"]).status_code == 403      # deleting is its own permission
    requests.delete(f"{API}/records/transactions/{tx.json()['id']}", headers=sa, params={"permanent": True})
    assert requests.get(f"{API}/finance/budgets", headers=staff["h"]).status_code == 403                                 # only what was given
    _set(sa, staff, clients=True)
    assert requests.get(f"{API}/clients", headers=staff["h"]).status_code == 200
    assert requests.post(f"{API}/clients", headers=staff["h"], json={"name": "No"}).status_code == 403                    # finance looks at clients too, without changing them
    _set(sa, staff)
    assert requests.get(f"{API}/clients", headers=staff["h"]).status_code == 403


def test_user_management_cannot_be_used_to_get_more(sa, people):
    hr = people["hr"]
    new = lambda role, **more: requests.post(f"{API}/users", headers=hr["h"], json={"name": "T461 new", "email": f"t461-{uuid.uuid4().hex[:8]}@dotindot.in", "password": PASSWORD, "role": role, **more})
    assert new("employee").status_code == 403
    _set(sa, hr, user_management=True)
    made = new("employee")
    try:
        assert made.status_code == 200, made.text
        for role in ("finance", "pm", "sales", "admin", "super_admin"):
            assert new(role).status_code == 403, role
        assert requests.put(f"{API}/users/{made.json()['id']}", headers=hr["h"], json={"role": "finance"}).status_code == 403
        finance = next(u for u in requests.get(f"{API}/users", headers=sa).json() if u["email"] == "finance@dotindot.in")
        assert requests.put(f"{API}/users/{finance['id']}", headers=hr["h"], json={"password": "Taken@2026"}).status_code == 403
    finally:
        requests.delete(f"{API}/users/{made.json()['id']}", headers=sa)
        _set(sa, hr)
    for bad, said in (({"password": "short"}, "at least 8"), ({"email": "nobody"}, "email"), ({"name": "  "}, "name")):
        r = requests.post(f"{API}/users", headers=sa, json={"name": "T461 x", "email": f"t461x-{TAG}@dotindot.in", "password": PASSWORD, "role": "employee", **bad})
        assert r.status_code == 400 and said in r.json()["detail"], r.text


def test_hr_has_the_people_reports(people):
    """HR has Reports by default, and the page used to refuse them."""
    r = requests.get(f"{API}/reports/templates", headers=people["hr"]["h"])
    assert r.status_code == 200 and {t["key"] for t in r.json()} == {"attendance", "timesheet-utilisation"}
    assert requests.get(f"{API}/reports/template/attendance", headers=people["hr"]["h"]).status_code == 200


def test_search_shows_only_modules_you_have(sa, people, client):
    found = lambda h: [c["id"] for c in requests.get(f"{API}/search", headers=h, params={"q": f"T461 Client {TAG}"}).json()["clients"]]
    assert found(sa) == [client["id"]] and found(people["hr"]["h"]) == []


# ---------------------------------------------------------------- the website's assistant
def test_what_counts_as_a_name():
    from routes_chat import _name_in
    for text, name in [("Kumar", "Kumar"), ("I'm Priya", "Priya"), ("my name is Arun Kumar.", "Arun Kumar"), ("Hi, Fathima here", "Fathima"), ("Ravi from Kongu Solar Pvt Ltd", "Ravi"),
                       ("A R Rahman", "A R Rahman"), ("S Prathipan", "S Prathipan"), ("Dr. Meena", "Dr. Meena"), ("Will Smith", "Will Smith"), ("குமார்", "குமார்"),
                       ("Kumar 9876543210", "Kumar")]:
        assert _name_in(text) == name, text
    for text in ["What could AI automate in my business?", "Can AI reply to our WhatsApp enquiries?", "how much does it cost", "Performance marketing", "SEO & AI search",
                 "A new website", "ERP or software", "Branding or video", "Not sure yet", "I need more leads", "looking for a website", "hi", "Good morning", "no", "Why?", "why do you need it",
                 "Skip", "ok", "I'd rather not say", "9876543210", "kumar@example.com", "..", "🙂", "we sell sarees and want to go online quickly please", "a website"]:
        assert _name_in(text) == "", text


def _chat(message, sid=None, **more):
    r = requests.post(f"{API}/chat", json={"session_id": sid, "message": message, "page": "/", **more}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_question_is_not_taken_for_a_name(sa):
    """Live, "What could AI automate in my business?" became a lead called What."""
    a = _chat("We need a new website")
    sid = a["session_id"]
    assert "Who am I speaking with" in a["reply"]
    b = _chat("What could AI automate in my business?", sid)
    assert "What." not in b["reply"] and "first name" in b["reply"] and "follow-ups, reminders" in b["reply"]      # since v4.9 with the website's own answer
    c = _chat("I'm Kavitha", sid)
    assert c["reply"].startswith("Thanks, Kavitha.")
    d = _chat("Do you also work in Dubai?", sid)      # a question where a number was asked for
    assert "doesn't look like" not in d["reply"] and "invoices in AED" in d["reply"] and "WhatsApp number" in d["reply"]
    assert "doesn't look like" in _chat("98765", sid)["reply"]
    e = _chat(f"kavitha-{TAG}@example.com", sid)
    assert e["lead_saved"] and e["has_contact"]
    lead = next(x for x in requests.get(f"{API}/sales/leads", headers=sa, timeout=30).json() if x.get("contact_email") == f"kavitha-{TAG}@example.com")
    assert lead["name"] == "Kavitha" and "What could AI automate" in lead["notes"]
    requests.delete(f"{API}/records/leads/{lead['id']}", headers=sa, params={"permanent": True})


def test_someone_who_wont_give_a_name_can_still_be_reached(sa):
    sid = _chat("Hi")["session_id"]                     # a greeting isn't what they need help with
    assert "Who am I speaking with" in _chat("Social media", sid)["reply"]
    assert "WhatsApp number" in _chat("no", sid)["reply"]
    done = _chat(f"98{int(time.time()) % 10**8:08d}", sid)
    assert done["lead_saved"] and "within one working day" in done["reply"]
    leads = [x for x in requests.get(f"{API}/sales/leads", headers=sa, timeout=30).json() if "Interested in: Social media" in (x.get("notes") or "") and x["name"] == "Chat visitor"]
    assert leads
    for x in leads:
        requests.delete(f"{API}/records/leads/{x['id']}", headers=sa, params={"permanent": True})


def test_only_a_question_about_money_gets_the_money_answer():
    assert "quotation" in _chat("How much does a website cost?")["reply"]
    for text in ("We want a social media strategy", "Can you integrate our corporate website?", "We need feedback from customers"):
        assert "quotation" not in _chat(text)["reply"], text


def test_the_page_script_of_the_assistant_follows_the_same_rule():
    """If the app can't be reached the page carries on by itself; it must not take a question for a name either."""
    import re
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    src = (Path(__file__).resolve().parents[2] / "website" / "src" / "site.js").read_text()
    names = re.search(r"    function nameIn\(t\) \{.*?\n    \}\n", src, re.S).group(0)
    reach = re.search(r"    function reachIn\(t\) \{.*?\n    \}\n", src, re.S).group(0)
    ask = "['Kumar','Hi, I am Priya','Ravi from Kongu Solar Pvt Ltd','A R Rahman','What could AI automate?','no','We need a website','Not sure yet','98765 43210'].map(nameIn)"
    got = "['my mail is a.b@example.com, thanks','+91 98765 43210','call 98765 43210 please','around 5000','no'].map(reachIn)"
    out = subprocess.run([node, "-e", f"{names}{reach}console.log(JSON.stringify([{ask}, {got}]))"], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    said, reached = json.loads(out.stdout)
    assert said == ["Kumar", "Priya", "Ravi", "A R Rahman", "", "", "", "", ""]
    assert reached == ["a.b@example.com", "+91 98765 43210", "98765 43210", "", ""]


# ---------------------------------------------------------------- quotations and invoices
def _doc(sa, typ="quotation", client_id=None, total=1000, send=True):
    r = requests.post(f"{API}/billing/docs", headers=sa, json={"type": typ, "title": f"T461 {TAG}", "client_id": client_id, "tax_mode": "gst_intra",
                                                               "bill_to": {"name": "Asha Rao", "company": f"T461 Client {TAG}", "email": "asha@example.in", "state_code": "33", "country": "India"},
                                                               "items": [{"description": "Website build", "qty": 1, "unit_price": total}]})
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    if send:
        assert requests.post(f"{API}/billing/docs/{did}/status", headers=sa, json={"status": "sent"}).status_code == 200
    return requests.get(f"{API}/billing/docs/{did}", headers=sa).json()


def _save(sa, d, **changes):
    keep = ("title", "client_id", "tax_mode", "bill_to", "currency", "date", "round_off")
    return requests.put(f"{API}/billing/docs/{d['id']}", headers=sa, json={**{k: d[k] for k in keep}, "type": d["type"], "items": d["items"], **changes})


def test_nothing_changes_under_a_clients_signature(sa, client):
    q = _doc(sa, client_id=client["id"])
    token = q["share_url_path"].split("/share/")[1]
    assert not q["locked"] and _save(sa, q, title="Before they sign").status_code == 200
    r = requests.post(f"{API}/share/billing/{token}/accept", json={"name": "Asha Rao", "email": "asha@example.in", "agree": True, "method": "typed",
                                                                   "signature": "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + os.urandom(400)).decode()})
    assert r.status_code == 200, r.text
    signed = requests.get(f"{API}/billing/docs/{q['id']}", headers=sa).json()
    assert signed["status"] == "accepted" and "client has accepted" in signed["locked"]
    r = _save(sa, signed, items=[{**signed["items"][0], "unit_price": 99999}])
    assert r.status_code == 400 and "Duplicate it" in r.json()["detail"]
    assert requests.post(f"{API}/billing/docs/{q['id']}/status", headers=sa, json={"status": "sent"}).status_code == 400
    copy = requests.post(f"{API}/billing/docs/{q['id']}/duplicate", headers=sa).json()                     # a new version is a new, unsigned one
    assert copy["status"] == "draft" and copy["total"] == signed["total"] and copy["bill_to"] == signed["bill_to"]
    assert not any(copy.get(k) for k in ("signature", "accepted_at", "accepted_by", "accepted_ip", "locked", "sent_at", "payments"))
    inv = requests.post(f"{API}/billing/docs/{q['id']}/convert", headers=sa, json={"to": "invoice"}).json()
    assert inv["total"] == signed["total"] and not any(inv.get(k) for k in ("signature", "accepted_by", "accepted_ip"))
    assert requests.post(f"{API}/billing/docs/{q['id']}/status", headers=sa, json={"status": "sent"}).status_code == 400          # converted: closed
    for d in (inv, copy, q):
        requests.delete(f"{API}/records/billing_docs/{d['id']}", headers=sa, params={"permanent": True})
    if signed.get("project_id"):
        requests.delete(f"{API}/records/projects/{signed['project_id']}", headers=sa, params={"permanent": True})


def test_marked_accepted_by_mistake(sa, client):
    q = _doc(sa, client_id=client["id"])
    on = requests.get(f"{API}/payments/quotes", headers=sa).json()
    requests.put(f"{API}/payments/quotes", headers=sa, json={**on, "auto_project": False})
    try:
        requests.post(f"{API}/billing/docs/{q['id']}/status", headers=sa, json={"status": "accepted"})
        d = requests.get(f"{API}/billing/docs/{q['id']}", headers=sa).json()
        assert d["status"] == "accepted" and d["accepted_by"] and not d["locked"]                          # ours to correct
        assert _save(sa, d, title="Corrected").status_code == 200
        back = requests.post(f"{API}/billing/docs/{q['id']}/status", headers=sa, json={"status": "sent"}).json()
        assert back["status"] == "sent" and not back["accepted_at"] and not back["accepted_by"]
    finally:
        requests.put(f"{API}/payments/quotes", headers=sa, json=on)
        requests.delete(f"{API}/records/billing_docs/{q['id']}", headers=sa, params={"permanent": True})


def test_a_copied_invoice_has_its_own_payment_link_and_reminders(sa):
    """Copying last month's invoice took its payment link along: the client's money would have landed on the old invoice."""
    on = {"enabled": True, "key_id": f"rzp_test_{TAG}abc123", "key_secret": "rz-secret-" + TAG, "webhook_secret": "wh-" + TAG, "upi_on_share": True}
    if requests.put(f"{API}/payments/settings", headers=sa, json=on).status_code != 200:
        pytest.skip("no payment stub on this server")
    made = []
    try:
        old = _doc(sa, "invoice")
        made.append(old["id"])
        first = requests.post(f"{API}/share/billing/{old['share_url_path'].split('/share/')[1]}/pay").json()
        requests.put(f"{API}/billing/docs/{old['id']}/reminders", headers=sa, json={"off": True})
        new = requests.post(f"{API}/billing/docs/{old['id']}/duplicate", headers=sa).json()
        made.append(new["id"])
        assert not any(k in new for k in ("pay_link", "reminders", "reminders_off", "last_reminder_on", "recurring_period"))
        requests.post(f"{API}/billing/docs/{new['id']}/status", headers=sa, json={"status": "sent"})
        token = requests.get(f"{API}/billing/docs/{new['id']}", headers=sa).json()["share_url_path"].split("/share/")[1]
        second = requests.post(f"{API}/share/billing/{token}/pay").json()
        assert first.get("short_url") and second.get("short_url") and first["short_url"] != second["short_url"]
    finally:
        for did in made:
            requests.delete(f"{API}/records/billing_docs/{did}", headers=sa, params={"permanent": True})
        requests.put(f"{API}/payments/settings", headers=sa, json={"enabled": False, "key_id": "", "key_secret": "", "webhook_secret": "", "upi_on_share": True})
        requests.delete(f"{BASE_URL}/stub/_inbox", params={"kind": "razorpay"})          # other tests count what the stand-in got


def test_another_services_trouble_is_said_plainly():
    import smtplib
    import socket
    import ssl
    from plain import plain_error
    who = "The mail server"
    for e, said in [(smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"), "app password"), (socket.gaierror(-2, "Name or service not known"), "wasn't found"),
                    (TimeoutError(), "didn't answer in time"), (ConnectionRefusedError(111, "refused"), "couldn't be reached"), (ssl.SSLError(1, "wrong version number"), "security setting"),
                    (smtplib.SMTPServerDisconnected("closed"), "security setting"), (smtplib.SMTPDataError(550, b"5.7.1 blocked"), "5.7.1 blocked"), (RuntimeError("Our own words"), "Our own words"),
                    (KeyError("token_enc"), "Something went wrong on our side (KeyError)")]:
        assert said in plain_error(e, who), repr(e)
        assert "Errno" not in plain_error(e, who)


# ---------------------------------------------------------------- right after an update
def test_pages_opened_before_an_update_still_find_their_files(tmp_path, monkeypatch):
    """Each update replaces the page files. A tab left open asked for the old ones and got "This screen hit a problem"."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import web_static
    for name, js in (("build", "main.22222222.js"), ("build.prev", "chat.11111111.chunk.js"), ("dist", "site.bbbbbbbb.css"), ("dist.prev", "site.aaaaaaaa.css")):
        folder = tmp_path / name / ("static/js" if name.startswith("build") else "assets")
        folder.mkdir(parents=True)
        (folder / js).write_text(name)
        (tmp_path / name / "index.html").write_text(f"page of {name}")
    monkeypatch.setattr(web_static, "APP_DIR", tmp_path / "build")
    monkeypatch.setattr(web_static, "SITE_DIR", tmp_path / "dist")
    app = FastAPI()
    app.include_router(web_static.router)
    c = TestClient(app)
    assert c.get("/app/static/js/main.22222222.js").text == "build" and c.get("/app/static/js/chat.11111111.chunk.js").text == "build.prev"
    assert c.get("/assets/site.bbbbbbbb.css").text == "dist" and c.get("/assets/site.aaaaaaaa.css").text == "dist.prev"
    assert c.get("/app/static/js/never.33333333.js").status_code == 404 and c.get("/assets/never.cccccccc.css").status_code == 404
    assert c.get("/app/anything").text == "page of build" and c.get("/").text == "page of dist"          # pages themselves are always the new ones
    assert c.get("/app/static/../../../secret.33333333.js").status_code in (404, 200) and "secret" not in c.get("/app/static/../../../secret.33333333.js").text
