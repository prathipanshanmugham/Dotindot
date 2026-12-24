"""v4.6.1: leave, pay and investor figures: a day worked isn't a leave day, New Year uses each year's own allowance, a closed payroll takes nothing more,
a location's revenue is one figure everywhere, and paying an investor back lowers the right investment."""
import os
import uuid
from datetime import date, timedelta

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API, PASSWORD, TAG = f"{BASE_URL}/api", "Dotindot@2026", uuid.uuid4().hex[:6]


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def place(sa):
    bid = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T461 pay {TAG}", "city": "Erode", "country": "India"}).json()["id"]
    yield bid
    requests.delete(f"{API}/records/branches/{bid}", headers=sa, params={"permanent": True})


@pytest.fixture(scope="module")
def person(sa, place):
    email = f"t461-pay-{TAG}@dotindot.in"
    uid = requests.post(f"{API}/users", headers=sa, json={"name": f"T461 Pay {TAG}", "email": email, "password": PASSWORD, "role": "employee", "branch_id": place}).json()["id"]
    yield {"id": uid, "h": _login(email)}
    requests.delete(f"{API}/records/users/{uid}", headers=sa, params={"permanent": True})


def workdays(sa, person, start, n):
    """The next n days that count as working days for this person."""
    out, d = [], start
    off = requests.get(f"{API}/daily/settings", headers=sa).json().get("weekly_off") or []
    days = {h["date"] for y in {d.year, d.year + 1} for h in requests.get(f"{API}/holidays", headers=sa, params={"year": y}).json()}
    while len(out) < n:
        if d.weekday() not in off and d.isoformat() not in days:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def used(h, kind):
    return next(t for t in requests.get(f"{API}/leave/balance", headers=h).json()["types"] if t["key"] == kind)


def ask(h, kind, a, b=None, ok=True):
    r = requests.post(f"{API}/leave/requests", headers=h, json={"type": kind, "from": a, "to": b or a})
    assert (r.status_code == 200) is ok, r.text
    return r.json()


def test_a_day_worked_is_not_a_leave_day(sa, person):
    today = date.today()
    first = date(today.year, 1, 1)
    days = [d for d in workdays(sa, person, max(today - timedelta(days=40), first), 12) if d < today.isoformat()][:2]
    if len(days) < 2:
        pytest.skip("too early in the year")
    for kind, d in (("casual", days[0]), ("unpaid", days[1])):
        rid = ask(person["h"], kind, d)["id"]
        assert requests.post(f"{API}/leave/requests/{rid}/approve", headers=sa, json={}).status_code == 200
        assert used(person["h"], kind)["used"] == 1
        r = requests.put(f"{API}/daily/mark", headers=sa, json={"user_id": person["id"], "date": d, "status": "office", "note": "came in after all"})
        assert r.status_code == 200, r.text
        assert used(person["h"], kind)["used"] == 0                       # the day goes back to their balance


def test_leave_over_new_year_uses_both_years(sa, person):
    """Two days left this year and a fresh allowance next year: four days across New Year is fine, and too many in one year isn't."""
    today = date.today()
    year = today.year if today.month > 10 else today.year - 1            # a New Year that can be asked for
    a, b = date(year, 12, 30), date(year + 1, 1, 4)
    if a < today - timedelta(days=59) or requests.get(f"{API}/leave/types", headers=person["h"]).json()["year_start_month"] != 1:
        pytest.skip("no New Year near enough to ask for")
    span = workdays(sa, person, a, 12)
    old, new = [d for d in span if d < f"{year + 1}"], [d for d in span if f"{year + 1}" <= d <= b.isoformat()]
    if not old or not new:
        pytest.skip("those days are all holidays")
    room = max(len(old), len(new))                                        # enough for each year's days, not for all of them together
    assert requests.put(f"{API}/leave/quota/{person['id']}", headers=sa, json={"quota": {"casual": room}}).status_code == 200
    rid = ask(person["h"], "casual", a.isoformat(), b.isoformat())["id"]
    assert requests.post(f"{API}/leave/requests/{rid}/cancel", headers=person["h"]).status_code == 200
    requests.put(f"{API}/leave/quota/{person['id']}", headers=sa, json={"quota": {"casual": 0}})
    assert "left" in ask(person["h"], "casual", a.isoformat(), b.isoformat(), ok=False)["detail"]


def test_a_closed_payroll_takes_nothing_more(sa, person):
    month = "2031-03"
    if any(r["month"] == month for r in requests.get(f"{API}/hr/payroll/runs", headers=sa).json()["runs"]):
        pytest.skip("that month is in use")
    pay = {"basic": 20000, "hra": 8000, "special": 2000, "conveyance": 0, "other_allowances": []}
    r = requests.put(f"{API}/hr/payroll/structures", headers=sa, json={"user_id": person["id"], "effective_from": "2031-01-01", "monthly": pay, "pf_applicable": False, "esi_applicable": "no"})
    assert r.status_code == 200, r.text
    late = requests.post(f"{API}/hr/payroll/items", headers=sa, json={"user_id": person["id"], "month": month, "kind": "bonus", "title": "Asked early", "amount": 500}).json()
    run = requests.post(f"{API}/hr/payroll/runs", headers=sa, json={"month": month}).json()
    try:
        assert requests.post(f"{API}/hr/payroll/runs/{run['id']}/finalise", headers=sa).status_code == 200
        bonus = {"user_id": person["id"], "month": month, "kind": "bonus", "title": "Late", "amount": 1000}
        for r in (requests.post(f"{API}/hr/payroll/items", headers=sa, json=bonus), requests.post(f"{API}/hr/payroll/items/{late['id']}/approve", headers=sa)):
            assert r.status_code == 400 and "already finalised" in r.json()["detail"], r.text          # it would have been promised and never paid
        assert requests.post(f"{API}/hr/payroll/runs/{run['id']}/reopen", headers=sa).status_code == 200
        assert requests.post(f"{API}/hr/payroll/items/{late['id']}/approve", headers=sa).status_code == 200
        done = requests.post(f"{API}/hr/payroll/runs/{run['id']}/finalise", headers=sa).json()
        assert next(s for s in done["payslips"] if s["user_id"] == person["id"])["gross"] == 30500
    finally:
        requests.delete(f"{API}/records/payroll_runs/{run['id']}", headers=sa, params={"permanent": True})
        requests.delete(f"{API}/records/pay_items/{late['id']}", headers=sa, params={"permanent": True})


def test_a_locations_revenue_is_one_figure(sa, place, person):
    """Money booked on the location itself (no client) counted on the Locations page and in the CEO report, but not for the incentive or the manager."""
    month = date.today().isoformat()[:7]
    made = []
    try:
        for extra in ({"branch_id": place}, {}):                                  # one for the location, one for nobody
            r = requests.post(f"{API}/finance/transactions", headers=sa, json={"type": "income", "date": f"{month}-01", "amount": 7000, "category": "other", "description": f"T461 {TAG}", **extra})
            assert r.status_code == 200, r.text
            made.append(("transactions", r.json()["id"]))
        plan = requests.post(f"{API}/hr/payroll/plans", headers=sa, json={"name": f"T461 {TAG}", "kind": "monthly_incentive", "metric": "branch_revenue", "branch_id": place, "payout_type": "percent_of_metric",
                                                                          "payout_value": 10, "user_ids": [person["id"]]}).json()
        made.append(("incentive_plans", plan["id"]))
        r = requests.post(f"{API}/hr/payroll/plans/{plan['id']}/calculate", headers=sa, json={"start": f"{month}-01", "end": f"{month}-28", "pay_month": "2031-05"})
        assert r.status_code == 200, r.text
        assert r.json()["results"][0]["metric_value"] == 7000 and r.json()["results"][0]["amount"] == 700
        made.append(("pay_items", r.json()["results"][0]["item_id"]))
        assert requests.get(f"{API}/dashboard/manager", headers=sa, params={"branch": place}).json()["sales"]["revenue"] == 7000
    finally:
        for coll, rid in reversed(made):
            requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})


def test_paying_an_investor_back_lowers_one_investment(sa):
    inv = requests.post(f"{API}/investors", headers=sa, json={"name": f"T461 Investor {TAG}"}).json()["id"]
    try:
        def put_in(amount):
            r = requests.post(f"{API}/investors/investments", headers=sa, json={"investor_id": inv, "date": "2026-04-01", "amount": amount, "instrument": "capital"})
            assert r.status_code == 200, r.text
            return r.json()

        def back(**kw):
            return requests.post(f"{API}/investors/returns", headers=sa, json={"investor_id": inv, "date": "2026-06-01", "amount": 40000, "kind": "principal", **kw})
        one = put_in(100000)
        assert back().status_code == 200                                          # only one it can be
        t = requests.get(f"{API}/investors/{inv}", headers=sa).json()
        pos = t.get("position") or t
        assert pos["totals"]["current_value"] == 60000 and pos["totals"]["principal_back"] == 40000 and pos["totals"]["gain"] == 0
        put_in(50000)
        r = back()
        assert r.status_code == 400 and "which investment" in r.json()["detail"]
        r = requests.put(f"{API}/investors/investments/{one['id']}", headers=sa, json={"investor_id": inv, "date": "2026-04-01", "amount": -5, "instrument": "capital"})
        assert r.status_code == 400
    finally:
        requests.delete(f"{API}/records/investors/{inv}", headers=sa, params={"permanent": True})


def test_an_advance_is_taken_from_the_salary_when_it_is_due(sa, person):
    """The first instalment is due in August: June's salary was cut all the same. And what was paid back by hand isn't taken again."""
    pay = {"basic": 20000, "hra": 8000, "special": 2000, "conveyance": 0, "other_allowances": []}
    requests.put(f"{API}/hr/payroll/structures", headers=sa, json={"user_id": person["id"], "effective_from": "2031-01-01", "monthly": pay, "pf_applicable": False, "esi_applicable": "no"})
    loan = requests.post(f"{API}/finance/loans", headers=sa, json={"name": f"T461 advance {TAG}", "direction": "lent", "kind": "employee_advance", "employee_id": person["id"], "principal": 6000, "method": "zero",
                                                                   "tenure_months": 3, "first_emi_date": "2031-08-05", "recover_via_payroll": True}).json()
    runs = []

    def taken(month):
        r = requests.post(f"{API}/hr/payroll/runs", headers=sa, json={"month": month})
        assert r.status_code == 200, r.text
        runs.append(r.json()["id"])
        slip = next(s for s in r.json()["payslips"] if s["user_id"] == person["id"])
        return sum(d["amount"] for d in requests.get(f"{API}/hr/payroll/payslips/{slip['id']}", headers=sa).json()["loan_lines"])
    try:
        assert taken("2031-07") == 0
        assert taken("2031-08") == 2000
        assert requests.post(f"{API}/finance/loans/{loan['id']}/payments", headers=sa, json={"date": "2031-08-01", "amount": 3500}).status_code == 200
        assert taken("2031-09") == 500                                             # two instalments asked by then, 3,500 paid
    finally:
        for rid in runs:
            requests.delete(f"{API}/records/payroll_runs/{rid}", headers=sa, params={"permanent": True})
        requests.delete(f"{API}/records/loans/{loan['id']}", headers=sa, params={"permanent": True})


def test_a_loan_ends_at_zero(sa):
    """Banks round the instalment: twelve of them left a few rupees, and the loan never closed."""
    body = {"name": f"T461 loan {TAG}", "principal": 100000, "rate_annual": 12, "tenure_months": 12, "method": "reducing", "first_emi_date": date.today().isoformat(), "emi_override": 8884}
    r = requests.post(f"{API}/finance/loans", headers=sa, json={**body, "emi_override": 900})
    assert r.status_code == 400 and "doesn't cover the interest" in r.json()["detail"]
    loan = requests.post(f"{API}/finance/loans", headers=sa, json=body).json()
    try:
        plan = loan["schedule"]
        assert len(plan) == 12 and plan[-1]["closing"] == 0 and 8884 < plan[-1]["emi"] < 8900 and round(sum(x["principal"] for x in plan)) == 100000
        assert loan["overdue_amount"] == 0 and loan["next_due"]["n"] == 1           # due today isn't late yet
    finally:
        requests.delete(f"{API}/records/loans/{loan['id']}", headers=sa, params={"permanent": True})


def test_renewals_come_round_again(sa):
    """A monthly tool renewed once in the app: after its first date no reminder ever came again."""
    past, made = date.today() - timedelta(days=12), []

    def new(**kw):
        d = requests.post(f"{API}/finance/subscriptions", headers=sa, json={"name": f"T461 {TAG}", "cost": 900, "billing_cycle": "monthly", "next_renewal_date": past.isoformat(), **kw}).json()
        made.append(d["id"])
        return d["id"]
    try:
        on, off, year = new(), new(status="cancelled"), new(billing_cycle="yearly")
        rows = {s["id"]: s for s in requests.get(f"{API}/finance/subscriptions", headers=sa).json()["subscriptions"]}
        nxt = date.fromisoformat(rows[on]["next_renewal_date"])
        assert nxt >= date.today() and (nxt.day == past.day or nxt.day >= 28) and rows[on]["renewal_alert"]
        assert rows[off]["next_renewal_date"] == past.isoformat() and rows[year]["next_renewal_date"][:4] == str(past.year + 1)
    finally:
        for sid in made:
            requests.delete(f"{API}/records/subscriptions/{sid}", headers=sa, params={"permanent": True})


def test_a_target_set_again_replaces_the_first(sa, place):
    """Two targets for the same month were added up in the location's score."""
    body = {"scope": "branch", "branch_id": place, "period": "2031-02", "amount": 100000}
    one = requests.post(f"{API}/sales/targets", headers=sa, json=body).json()
    try:
        two = requests.post(f"{API}/sales/targets", headers=sa, json={**body, "amount": 150000}).json()
        rows = [t for t in requests.get(f"{API}/sales/targets", headers=sa, params={"period": "2031-02"}).json() if t.get("branch_id") == place]
        assert two["id"] == one["id"] and [t["amount"] for t in rows] == [150000]
    finally:
        requests.delete(f"{API}/records/targets/{one['id']}", headers=sa, params={"permanent": True})


def test_one_budget_for_a_category_and_month(sa):
    body = {"period": "2031-02", "category": "tools", "amount": 5000}
    first = requests.post(f"{API}/finance/budgets", headers=sa, json=body).json()
    try:
        again = requests.post(f"{API}/finance/budgets", headers=sa, json={**body, "amount": 8000}).json()
        rows = requests.get(f"{API}/finance/budgets/report", headers=sa, params={"period": "2031-02"}).json()["rows"]
        assert again["id"] == first["id"] and [r["amount"] for r in rows if r["category"] == "tools"] == [8000]
    finally:
        requests.delete(f"{API}/records/budgets/{first['id']}", headers=sa, params={"permanent": True})


def test_leaving_and_what_they_had(sa, person, place):
    """A laptop given after the exit was started stood on the checklist but couldn't be ticked; an exit that couldn't be closed was closed all the same."""
    requests.put(f"{API}/hr/people/{person['id']}", headers=sa, json={"status": "probation"})
    out = requests.post(f"{API}/hr/offboarding", headers=sa, json={"user_id": person["id"], "last_working_day": (date.today() + timedelta(days=20)).isoformat(), "type": "resignation", "create_kt": False})
    assert out.status_code == 200, out.text
    out = out.json()
    asset = requests.post(f"{API}/assets", headers=sa, json={"name": f"T461 laptop {TAG}", "asset_type": "laptop", "branch_id": place}).json()
    try:
        assert requests.post(f"{API}/assets/{asset['id']}/assign", headers=sa, json={"assigned_to": person["id"]}).status_code == 200
        seen = requests.get(f"{API}/hr/process/offboarding/{out['id']}", headers=sa).json()
        assert any(a["id"] == asset["id"] for a in seen["assets"])
        r = requests.post(f"{API}/hr/offboarding/{out['id']}/assets/{asset['id']}", headers=sa)
        assert r.status_code == 200 and [a["returned"] for a in r.json()["assets"] if a["id"] == asset["id"]] == [True], r.text
        now = requests.get(f"{API}/assets/{asset['id']}", headers=sa).json()
        assert now["status"] == "available" and not now["assigned_to"] and all(h["to_date"] for h in now["assignment_history"])
        # taken out of use by hand: it isn't "with" anybody either
        requests.post(f"{API}/assets/{asset['id']}/assign", headers=sa, json={"assigned_to": person["id"]})
        requests.post(f"{API}/assets/{asset['id']}/retire", headers=sa)
        now = requests.get(f"{API}/assets/{asset['id']}", headers=sa).json()
        assert now["status"] == "retired" and all(h["to_date"] for h in now["assignment_history"])
        # they stay after all: back to what they were, and only once
        assert requests.post(f"{API}/hr/process/offboarding/{out['id']}/cancel", headers=sa).status_code == 200
        assert requests.get(f"{API}/hr/people/{person['id']}", headers=sa).json()["status"] == "probation"
        assert requests.post(f"{API}/hr/process/offboarding/{out['id']}/complete", headers=sa, json={"deactivate_login": True}).status_code == 400
        me = requests.get(f"{API}/auth/me", headers=sa).json()["id"]
        mine = requests.post(f"{API}/hr/offboarding", headers=sa, json={"user_id": me, "last_working_day": (date.today() + timedelta(days=20)).isoformat(), "type": "resignation", "create_kt": False}).json()
        r = requests.post(f"{API}/hr/process/offboarding/{mine['id']}/complete", headers=sa, json={"deactivate_login": True})
        assert r.status_code == 400 and requests.get(f"{API}/hr/process/offboarding/{mine['id']}", headers=sa).json()["status"] == "in_progress"
        requests.post(f"{API}/hr/process/offboarding/{mine['id']}/cancel", headers=sa)
        requests.delete(f"{API}/records/hr_offboarding/{mine['id']}", headers=sa, params={"permanent": True})
    finally:
        requests.delete(f"{API}/records/assets/{asset['id']}", headers=sa, params={"permanent": True})
        requests.delete(f"{API}/records/hr_offboarding/{out['id']}", headers=sa, params={"permanent": True})


def test_this_month_is_compared_with_as_many_days(sa):
    d = requests.get(f"{API}/ceo/dashboard", headers=sa, params={"period": "this_month"}).json()
    a, b, c, e = (date.fromisoformat(x) for x in (d["range"]["start"], d["range"]["end"], d["prev_range"]["start"], d["prev_range"]["end"]))
    assert e < a and (e - c).days <= (b - a).days and (e.day == b.day or (e + timedelta(days=1)).day == 1)


def test_a_ticket_asked_again_gets_a_new_answer_time(sa, person):
    """A colleague who answers "thanks" to a solved request reopened it, and it was past its time at once."""
    t = requests.post(f"{API}/support/tickets", headers=person["h"], json={"subject": f"T461 laptop {TAG}", "body": "It's slow", "category": "it", "priority": "urgent"})
    if t.status_code == 400:
        cats = requests.get(f"{API}/support/meta", headers=sa).json()["internal_categories"]
        t = requests.post(f"{API}/support/tickets", headers=person["h"], json={"subject": f"T461 laptop {TAG}", "body": "It's slow", "category": cats[0]["value"], "priority": "urgent"})
    assert t.status_code == 200, t.text
    tid = t.json()["id"]
    try:
        put = lambda **b: requests.put(f"{API}/support/tickets/{tid}", headers=sa, json=b).json()   # noqa: E731
        closed = put(status="closed")
        assert closed["resolved_at"] and closed["closed_at"]                            # closing it is solving it
        again = put(status="open")
        assert not again["resolved_at"] and not again["closed_at"]
        solved = put(status="resolved")
        asked = requests.post(f"{API}/support/tickets/{tid}/messages", headers=person["h"], json={"body": "Thanks! One more thing"}).json()
        assert asked["status"] == "open" and asked["due_at"] > solved["due_at"] and not asked["overdue"]
        back = requests.post(f"{API}/support/tickets/{tid}/messages", headers=sa, json={"body": "Done", "status": "resolved"}).json()
        assert back["resolved_at"]
        back = requests.post(f"{API}/support/tickets/{tid}/messages", headers=sa, json={"body": "Not quite", "status": "in_progress"}).json()
        assert back["status"] == "in_progress" and not back["resolved_at"]
    finally:
        requests.delete(f"{API}/records/tickets/{tid}", headers=sa, params={"permanent": True})


def test_money_for_a_project_is_its_clients_money(sa):
    """Income booked on a client's project alone counted in the project's profit, but not on the client's page or in the client report."""
    c = requests.post(f"{API}/clients", headers=sa, json={"name": f"T461 money {TAG}", "industry": "other"}).json()["id"]
    p = requests.post(f"{API}/projects", headers=sa, json={"client_id": c, "name": f"T461 money {TAG}", "budget": 1000}).json()["id"]
    made = []
    try:
        for path, body in (("/finance/transactions", {"type": "income", "date": date.today().isoformat(), "amount": 4321, "category": "project_income", "description": f"T461 {TAG}"}),
                           ("/finance/expenses", {"date": date.today().isoformat(), "amount": 50, "category": "tools", "description": f"T461 {TAG}"})):
            r = requests.post(f"{API}{path}", headers=sa, json={**body, "project_id": p})
            assert r.status_code == 200 and r.json()["client_id"] == c, r.text
            made.append((path.split("/")[-1], r.json()["id"]))
        month = date.today().isoformat()[:7]
        rows = requests.get(f"{API}/reports/template/client-status", headers=sa, params={"date_from": f"{month}-01", "date_to": date.today().isoformat()}).json()["sections"][0]["rows"]
        assert any(4321 in r.values() and f"T461 money {TAG}" in r.values() for r in rows)
    finally:
        for coll, rid in made + [("projects", p), ("clients", c)]:
            requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})
