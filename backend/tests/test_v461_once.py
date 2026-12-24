"""v4.6.1 — what must happen once happens once, even when it's asked twice in the same moment; and the ledger follows the records that wrote in it."""
import concurrent.futures as cf
import json
import os
import sys
import time
import uuid
from datetime import date

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
TODAY = date.today().isoformat()


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


def _post(h, path, **body):
    r = requests.post(f"{API}{path}", headers=h, json=body)
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def _gone(h, coll, rid, **params):
    return requests.delete(f"{API}/records/{coll}/{rid}", headers=h, params=params)


def _at_once(h, path, body, n=5):
    """The same request n times at the same moment, on connections that are already open."""
    sessions = [requests.Session() for _ in range(n)]
    for s in sessions:
        s.headers.update(h)
        s.get(f"{API}/auth/me")
    with cf.ThreadPoolExecutor(n) as ex:
        return sorted(r.status_code for r in ex.map(lambda s: s.post(f"{API}{path}", json=body), sessions))


def _entries(h, text):
    d = requests.get(f"{API}/finance/transactions", headers=h).json()
    return [t for t in next(v for v in d.values() if isinstance(v, list)) if text in json.dumps(t)]


def _restore(h, rid):
    snap = next(x for x in requests.get(f"{API}/workspace/recycle-bin", headers=h).json() if x["record_id"] == rid)
    r = requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=h)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- once
def test_which_requests_wait_for_each_other():
    from one_at_a_time import queue_for
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    assert queue_for("GET", f"/api/clients/{a}", "x") is None                                                       # reading never waits
    same = {queue_for(m, p, who) for m, p, who in [("POST", f"/api/finance/expenses/{a}/approve", "me"), ("POST", f"/api/finance/expenses/{a}/pay", "you"), ("PUT", f"/api/finance/expenses/{a}", "me")]}
    assert same == {f"/api/finance/expenses/{a}"}                                                                    # one record, whoever and whatever
    assert queue_for("POST", f"/api/finance/expenses/{b}/approve", "me") not in same
    assert queue_for("POST", "/api/clients", "me") != queue_for("POST", "/api/clients", "you")                       # adding: each person their own
    assert queue_for("POST", "/api/hr/payroll/runs", "me") == queue_for("POST", "/api/hr/payroll/runs/", "you")      # one payroll a month for the company
    assert queue_for("POST", f"/api/infra/items/{a}/check", "me") != queue_for("PUT", f"/api/infra/items/{a}", "me")   # a slow look outside holds nobody up
    for path in ("/api/auth/login", "/api/intake/website", "/api/chat", "/api/mcp", "/robots.txt"):
        assert queue_for("POST", path, "") is None, path


def test_the_queue_lets_go_when_something_goes_wrong():
    import asyncio
    from one_at_a_time import OneAtATime
    seen = []

    async def inner(scope, receive, send):
        n = len(seen)
        seen.append("in")
        await asyncio.sleep(0.01)
        assert seen.count("in") - seen.count("out") == 1                     # never two at the same time
        seen.append("out")
        if n == 0:
            raise ValueError("broken")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def go():
        app = OneAtATime(inner)
        scope = {"type": "http", "method": "POST", "path": f"/api/clients/{uuid.uuid4()}", "headers": []}

        async def send(_):
            pass
        out = await asyncio.gather(*(app(scope, None, send) for _ in range(4)), return_exceptions=True)
        assert [type(x).__name__ for x in out] == ["ValueError", "NoneType", "NoneType", "NoneType"] and not app.queues
    asyncio.run(go())


def test_an_expense_is_approved_and_written_down_once(sa):
    e = _post(sa, "/finance/expenses", date=TODAY, category="misc", amount=111, description=f"T461 once {TAG}")
    try:
        assert _at_once(sa, f"/finance/expenses/{e['id']}/approve", {}) == [200, 400, 400, 400, 400]
        assert len(_entries(sa, f"T461 once {TAG}")) == 1
        assert _at_once(sa, f"/finance/expenses/{e['id']}/pay", {}).count(200) == 1
    finally:
        _gone(sa, "expenses", e["id"], permanent=True)
    assert not _entries(sa, f"T461 once {TAG}")                                 # deleted: its entry isn't left behind in the books


def test_one_quotation_makes_one_invoice_and_one_project(sa):
    c = _post(sa, "/clients", name=f"T461 Once {TAG}")

    def doc(typ):
        d = _post(sa, "/billing/docs", type=typ, title=f"Once {TAG}", client_id=c["id"], tax_mode="none", bill_to={"name": "A", "company": c["name"], "state_code": "33", "country": "India"},
                  items=[{"description": "x", "qty": 1, "unit_price": 1000}])
        _post(sa, f"/billing/docs/{d['id']}/status", status="sent")
        return d["id"]
    made = [doc("quotation"), doc("quotation"), doc("invoice")]
    try:
        assert _at_once(sa, f"/billing/docs/{made[0]}/convert", {"to": "invoice"}) == [200, 400, 400, 400, 400]
        kids = requests.get(f"{API}/billing/docs/{made[0]}", headers=sa).json()["children"]
        assert len(kids) == 1
        made.append(kids[0]["id"])
        _at_once(sa, f"/billing/docs/{made[1]}/status", {"status": "accepted"})
        projects = [p for p in requests.get(f"{API}/projects", headers=sa).json() if p.get("client_id") == c["id"]]
        assert len(projects) <= 1
        # two part payments in the same moment: both are kept
        assert _at_once(sa, f"/billing/docs/{made[2]}/payments", {"amount": 300, "method": "upi", "date": TODAY}, n=3) == [200, 200, 200]
        inv = requests.get(f"{API}/billing/docs/{made[2]}", headers=sa).json()
        assert len(inv["payments"]) == 3 and inv["balance"] == 100
        assert _at_once(sa, f"/billing/docs/{made[2]}/payments", {"amount": 100, "method": "upi", "date": TODAY}).count(200) == 1
    finally:
        for did in made:
            _gone(sa, "billing_docs", did, permanent=True)
        _gone(sa, "clients", c["id"], permanent=True)


# ---------------------------------------------------------------- the ledger follows
def test_a_deleted_expense_or_top_up_takes_its_ledger_entry_along(sa):
    e = _post(sa, "/finance/expenses", date=TODAY, category="misc", amount=222, description=f"T461 claim {TAG}")
    _post(sa, f"/finance/expenses/{e['id']}/approve")
    acct = _post(sa, "/finance/api-credits/accounts", name=f"T461 keys {TAG}", provider="openai", currency="INR")
    top = _post(sa, "/finance/api-credits/txns", account_id=acct["id"], kind="topup", amount=500, post_to_ledger=True)
    try:
        for coll, rid, text in (("expenses", e["id"], f"T461 claim {TAG}"), ("api_credit_txns", top["id"], f"T461 keys {TAG}")):
            assert len(_entries(sa, text)) == 1, coll
            assert requests.get(f"{API}/records/{coll}/{rid}/dependents", headers=sa).json() == {"transactions": 1}      # and the question says so
            assert _gone(sa, coll, rid).status_code == 200
            assert not _entries(sa, text), coll
            _restore(sa, rid)
            assert len(_entries(sa, text)) == 1, coll
    finally:
        _gone(sa, "expenses", e["id"], permanent=True)
        _gone(sa, "api_accounts", acct["id"], permanent=True)
        for t in _entries(sa, f"T461 keys {TAG}"):
            _gone(sa, "transactions", t["id"], permanent=True)


def test_a_loan_takes_no_more_than_is_left_and_opens_again(sa):
    ln = _post(sa, "/finance/loans", name=f"T461 loan {TAG}", principal=10000, tenure_months=10, first_emi_date=TODAY, method="zero")
    try:
        pay = lambda **b: requests.post(f"{API}/finance/loans/{ln['id']}/payments", headers=sa, json={"date": TODAY, **b})  # noqa: E731
        r = pay(amount=25000)
        assert r.status_code == 400 and "Only ₹10,000" in r.json()["detail"]
        full = pay(amount=10000, post_to_ledger=True).json()
        assert full["status"] == "closed" and full["outstanding_principal"] == 0 and len(_entries(sa, f"T461 loan {TAG}")) == 1
        r = pay(amount=500)
        assert r.status_code == 400 and "fully repaid" in r.json()["detail"]
        assert requests.delete(f"{API}/records/loans/{ln['id']}/items/payments/{full['payments'][0]['id']}", headers=sa).status_code == 200
        back = requests.get(f"{API}/finance/loans/{ln['id']}", headers=sa).json()
        assert back["status"] == "active" and back["outstanding_principal"] == 10000 and not _entries(sa, f"T461 loan {TAG}")
    finally:
        _gone(sa, "loans", ln["id"], permanent=True)


def test_a_deleted_payroll_gives_everything_back(sa):
    """The bonus waits for the next payroll, the loan is owed again and the salaries leave the ledger."""
    month = f"{date.today().year + 2}-02"
    u = _post(sa, "/users", name=f"T461 pay {TAG}", email=f"t461-pay-{TAG}@dotindot.in", password=PASSWORD, role="employee")
    requests.put(f"{API}/hr/payroll/structures", headers=sa, json={"user_id": u["id"], "effective_from": "2025-04-01", "monthly": {"basic": 30000}})
    item = _post(sa, "/hr/payroll/items", user_id=u["id"], month=month, kind="incentive", title="Bonus", amount=5000)
    _post(sa, f"/hr/payroll/items/{item['id']}/approve")
    ln = _post(sa, "/finance/loans", name=f"T461 advance {TAG}", direction="lent", kind="employee_advance", employee_id=u["id"], principal=2000, tenure_months=1, first_emi_date=f"{month}-05", method="zero", recover_via_payroll=True)
    slip = lambda run: next(s for s in requests.get(f"{API}/hr/payroll/runs/{run}", headers=sa).json()["payslips"] if s["user_id"] == u["id"])  # noqa: E731
    loan = lambda: requests.get(f"{API}/finance/loans/{ln['id']}", headers=sa).json()  # noqa: E731
    runs = []
    try:
        runs.append(_post(sa, "/hr/payroll/runs", month=month)["id"])
        assert item["id"] in requests.get(f"{API}/hr/payroll/payslips/{slip(runs[0])['id']}", headers=sa).json()["item_ids"]
        _post(sa, f"/hr/payroll/runs/{runs[0]}/finalise")
        assert _at_once(sa, f"/hr/payroll/runs/{runs[0]}/pay", {"paid_on": TODAY, "post_to_ledger": True}, n=3) == [200, 400, 400]
        assert loan()["status"] == "closed" and len(loan()["payments"]) == 1 and len(_entries(sa, f"PAYROLL-{month}")) == 1
        assert _gone(sa, "payroll_runs", runs[0]).status_code == 200
        assert loan()["status"] == "active" and loan()["payments"] == [] and not _entries(sa, f"PAYROLL-{month}")
        runs.append(_post(sa, "/hr/payroll/runs", month=month)["id"])                                              # the month can be done again…
        s = requests.get(f"{API}/hr/payroll/payslips/{slip(runs[1])['id']}", headers=sa).json()
        assert item["id"] in s["item_ids"] and s["loan_lines"]                                                    # …with the bonus and the deduction in it
        _gone(sa, "payroll_runs", runs[1], permanent=True)
        _restore(sa, runs[0])
        assert loan()["status"] == "closed" and len(_entries(sa, f"PAYROLL-{month}")) == 1
    finally:
        for r in runs:
            _gone(sa, "payroll_runs", r, permanent=True)
        _gone(sa, "loans", ln["id"], permanent=True)
        _gone(sa, "pay_items", item["id"], permanent=True)
        _gone(sa, "users", u["id"], permanent=True)
