"""v4.3 — Reports → Customer acquisition cost (CAC) and MRR & ARR; charts in report PDFs; a visual CEO report."""
import os
import sys
import uuid
from datetime import date, timedelta

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")   # the maths below needs no database; importing it must not need one either
os.environ.setdefault("DB_NAME", "x")
os.environ.setdefault("JWT_SECRET", "x")
if "CRED_ENCRYPTION_KEY" not in os.environ:
    from cryptography.fernet import Fernet
    os.environ["CRED_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
from unit_economics import acquisition_totals, acquisition_trend, mrr_period, months_between, won_on  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
TODAY = date.today()


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


# ---------------------------------------------------------------- the maths, on made-up projects
def _p(cid, amount, start, end=None, cycle="monthly", status="in_progress", service="social", loc="L1"):
    return {"id": uuid.uuid4().hex, "client_id": cid, "name": f"{cid} {service}", "kind": "client", "billing_type": "recurring",
            "recurring_amount": amount, "billing_cycle": cycle, "start_date": start, "end_date": end, "status": status, "service": service, "_loc": loc}


def test_mrr_period_movement_retention_and_bridge():
    projects = [_p("A", 10000, "2026-01-01"), _p("B", 20000, "2026-03-01", "2026-05-31", service="seo"),
                _p("C", 30000, "2026-04-01", cycle="quarterly", service="ads", loc="L2"), _p("A", 5000, "2026-05-01", service="web")]
    clients = {c: {"id": c, "name": f"Client {c}"} for c in "ABC"}
    r = mrr_period(clients, projects, date(2026, 4, 1), date(2026, 6, 30), today=date(2026, 12, 21), bnames={"L1": "Erode", "L2": "Chennai"})
    assert (r["start_mrr"], r["mrr"], r["arr"]) == (30000, 25000, 300000)
    assert (r["new"], r["expansion"], r["contraction"], r["churn"]) == (10000, 5000, 0, 20000)
    assert r["net_new"] == -5000 and r["growth_pct"] == -16.7
    assert r["nrr_pct"] == 50.0 and r["grr_pct"] == 33.3          # A grew 10k → 15k, B left: (15k + 0) ÷ 30k and (10k + 0) ÷ 30k
    assert (r["start_clients"], r["lost_clients"], r["logo_churn_pct"], r["clients"]) == (2, 1, 50.0, 2)
    assert [b["value"] for b in r["bridge"]] == [30000, 10000, 5000, 0, -20000, 25000]
    assert [s["service"] for s in r["by_service"]] == ["social", "ads", "web"] and r["by_client"][0]["client_id"] == "A"
    assert {b["name"]: b["mrr"] for b in r["by_location"]} == {"Erode": 15000, "Chennai": 10000}
    months = [t["month"] for t in r["trend"]]
    assert months[-1] == "2026-06" and len(months) == 12          # twelve months ending with the period's last month
    june = r["trend"][-1]
    assert (june["mrr"], june["churn"], june["gained"], june["lost"]) == (25000, 20000, 0, -20000)


def test_cac_counts_new_customers_only_and_adds_sales_pay():
    data = {"with_pay": True, "campaigns": {},
            "tx": [{"date": "2026-11-05", "amount": 30000, "_loc": "L1"}, {"date": "2026-11-20", "amount": 15000, "_loc": None},
                   {"date": "2026-10-02", "amount": 9000, "_loc": "L1"}],
            "pay": {"2026-11": 45000, "2026-10": 45000},
            "wins": [{"date": "2026-11-10", "repeat": False, "value": 100000}, {"date": "2026-11-12", "repeat": False, "value": 50000},
                     {"date": "2026-11-15", "repeat": True, "value": 80000}, {"date": "2026-10-20", "repeat": False, "value": 20000}]}
    t = acquisition_totals(data, "2026-11-01", "2026-11-30")
    assert (t["spend"], t["sales_pay"], t["customers"], t["repeat_deals"]) == (45000, 45000, 2, 1)
    assert (t["cac"], t["cac_full"]) == (22500, 45000)
    assert t["won_value"] == 150000 and t["avg_deal"] == 75000 and t["value_per_rupee"] == round(150000 / 90000, 2)
    trend = acquisition_trend(data, months_between(date(2026, 9, 1), date(2026, 11, 30)))
    assert [(x["month"], x["customers"], x["cac"]) for x in trend] == [("2026-09", 0, None), ("2026-10", 1, 9000), ("2026-11", 2, 22500)]
    data["with_pay"] = False
    assert acquisition_totals(data, "2026-11-01", "2026-11-30")["cac_full"] is None


def test_won_on_uses_the_latest_move_to_won():
    lead = {"stage": "won", "stage_history": [{"stage": "won", "at": "2026-03-01T10:00:00"}, {"stage": "proposal", "at": "2026-03-02T10:00:00"},
                                              {"stage": "won", "at": "2026-04-09T10:00:00+00:00"}]}
    assert won_on(lead) == "2026-04-09"
    assert won_on({**lead, "stage": "lost"}) is None


def test_pdf_charts_draw_every_type():
    from pdf_charts import draw
    rows = [{"name": "Jan", "a": 10, "b": -4, "value": 3}, {"name": "Feb", "a": None, "b": -2, "value": 5}]
    specs = [{"type": "line", "data": rows, "keys": ["a", "value"]}, {"type": "area", "data": rows, "keys": ["value"]},
             {"type": "bar", "data": rows, "keys": ["a", "value"], "fmt": "money"}, {"type": "stacked", "data": rows, "keys": ["a", "b"]},
             {"type": "hbar", "data": rows, "fmt": "pct"}, {"type": "donut", "data": rows},
             {"type": "bridge", "data": [{"name": "Start", "value": 10, "kind": "total"}, {"name": "Up", "value": 3, "kind": "up"}, {"name": "End", "value": 13, "kind": "total"}]},
             {"type": "meters", "data": [{"name": "Kept", "value": 90, "note": "1 of 10 left"}]},
             {"type": "heat", "rows": ["Erode"], "cols": ["Sales", "Delivery"], "values": [[80, None]]},
             {"type": "line", "data": []}]
    for spec in specs:
        d = draw(spec, 240, 130)
        assert d.width == 240 and d.height > 0 and d.contents, spec["type"]


# ---------------------------------------------------------------- the reports, end to end
@pytest.fixture(scope="module")
def world(sa):
    """A fresh location with one marketing expense, a new customer and a repeat deal (an old client), all today."""
    b = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T43 Loc {TAG}", "city": "Erode"})
    assert b.status_code == 200, b.text
    bid = b.json()["id"]
    made = {"leads": [], "tx": [], "branch": bid}
    tx = requests.post(f"{API}/finance/transactions", headers=sa, json={"type": "expense", "date": TODAY.isoformat(), "amount": 30000, "category": "marketing",
                                                                       "description": f"T43 ads {TAG}", "branch_id": bid})
    assert tx.status_code == 200, tx.text
    made["tx"].append(tx.json()["id"])
    cl = requests.get(f"{API}/clients", headers=sa).json()
    old = min(cl if isinstance(cl, list) else cl["clients"], key=lambda c: c.get("created_at") or "9")   # on the books before the lead is won
    for name, repeat in ((f"T43 New Co {TAG}", False), (f"T43 Again {TAG}", True)):
        lead = requests.post(f"{API}/sales/leads", headers=sa, json={"name": name, "company": name, "source": "referral", "estimated_value": 120000, "branch_id": bid})
        assert lead.status_code == 200, lead.text
        lid = lead.json()["id"]
        made["leads"].append(lid)
        assert requests.post(f"{API}/sales/leads/{lid}/stage", headers=sa, json={"stage": "won"}).status_code == 200
        if repeat:
            r = requests.post(f"{API}/sales/leads/{lid}/convert", headers=sa, json={"mode": "existing_client", "client_id": old["id"]})
            assert r.status_code == 200, r.text
    yield made
    for t in made["tx"]:
        requests.delete(f"{API}/finance/transactions/{t}", headers=sa)
    for lid in made["leads"]:
        requests.delete(f"{API}/sales/leads/{lid}", headers=sa)


def _range():
    return {"date_from": (TODAY - timedelta(days=1)).isoformat(), "date_to": (TODAY + timedelta(days=1)).isoformat()}


def test_cac_report_for_a_location(sa, world):
    r = requests.get(f"{API}/reports/template/cac", headers=sa, params={**_range(), "branches": world["branch"]})
    assert r.status_code == 200, r.text
    d = r.json()
    tiles = {s["label"]: s for s in d["summary"]}
    assert tiles["Marketing CAC"]["value"] == 30000 and tiles["New customers"]["value"] == 1
    assert "1 repeat deal" in tiles["New customers"]["note"]
    deals = next(s for s in d["sections"] if s["title"] == "Deals won in the period")["rows"]
    assert sorted(x["kind"] for x in deals) == ["New customer", "Repeat business"]
    assert {c["type"] for c in d["charts"]} >= {"line", "bar", "hbar"} and d["notes"]
    assert any("company-wide" in n.lower() for n in d["notes"])
    month = next(s for s in d["sections"] if s["title"] == "Month by month")["rows"][0]
    assert month["customers"] == 1 and month["cac"] == 30000


def test_both_reports_export_with_charts(sa, world):
    names = [t["key"] for t in requests.get(f"{API}/reports/templates", headers=sa).json()]
    assert names[:2] == ["mrr-arr", "cac"]
    for key in ("cac", "mrr-arr"):
        d = requests.get(f"{API}/reports/template/{key}", headers=sa, params=_range()).json()
        assert d["charts"] and d["summary"] and d["notes"], key
        pdf = requests.get(f"{API}/reports/template/{key}/export", headers=sa, params={**_range(), "format": "pdf"})
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF", key
        xlsx = requests.get(f"{API}/reports/template/{key}/export", headers=sa, params={**_range(), "format": "xlsx"})
        assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK", key
    m = requests.get(f"{API}/reports/template/mrr-arr", headers=sa, params=_range()).json()
    assert {c["type"] for c in m["charts"]} >= {"area", "stacked", "bridge", "hbar"}
    tiles = {s["label"]: s for s in m["summary"]}
    assert set(tiles) == {"MRR", "ARR", "Net new MRR", "Net revenue retention", "Recurring clients"}
    assert tiles["ARR"]["value"] == round(tiles["MRR"]["value"] * 12, 2)


def test_reports_follow_permissions(sa):
    email = f"t43.sales.{TAG}@example.com"
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T43 Sales {TAG}", "email": email, "password": PASSWORD, "role": "sales"})
    assert u.status_code == 200, u.text
    try:
        h = _login(email)
        keys = [t["key"] for t in requests.get(f"{API}/reports/templates", headers=h).json()]
        assert "mrr-arr" not in keys
        assert requests.get(f"{API}/reports/template/mrr-arr", headers=h, params=_range()).status_code == 403
        if "cac" not in keys:      # sales people see CAC only once they're given Finance → Marketing
            assert requests.get(f"{API}/reports/template/cac", headers=h, params=_range()).status_code == 403
    finally:
        requests.delete(f"{API}/users/{u.json()['id']}", headers=sa)


def test_ceo_report_numbers_and_visual_pdf(sa, world):
    d = requests.get(f"{API}/ceo/dashboard", headers=sa, params={"period": "this_month"}).json()
    assert len(d["cac"]["trend"]) == 6 and len(d["mrr"]["trend"]) == 6
    assert [b["name"] for b in d["mrr"]["bridge"]] == ["Start", "New", "Grew", "Shrank", "Lost", "End"]
    assert d["mrr"]["bridge"][-1]["value"] == d["mrr"]["value"]
    assert all(t["margin_pct"] is None for t in d["margin"]["trend"] if not t["income"])   # no income → no margin, not 0%
    one = requests.get(f"{API}/ceo/dashboard", headers=sa, params={"period": "this_month", "branch": world["branch"]}).json()
    assert one["cac"]["value"] == 30000 and one["cac"]["new_clients_won"] == 1 and one["cac"]["repeat_deals"] == 1
    for period in ("this_month", "ytd"):
        pdf = requests.get(f"{API}/ceo/report.pdf", headers=sa, params={"period": period})
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
