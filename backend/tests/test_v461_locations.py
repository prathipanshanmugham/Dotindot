"""v4.6.1 — someone limited to some locations gets those locations: lists, totals, downloads, reports, and records opened or changed by address.
Also: every delete button goes to Recently deleted, a download holds what its page shows, an emptied box is saved empty, and any name fits a file."""
import io
import os
import sys
import uuid
from datetime import date

import openpyxl
import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
TODAY = date.today().isoformat()
MONTH = TODAY[:7]


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def world(sa):
    """Two locations with the same things in each; everything "there" has THERE in its name."""
    made = []

    def make(path, coll, **body):
        r = requests.post(f"{API}{path}", headers=sa, json=body)
        assert r.status_code == 200, (path, r.status_code, r.text)
        made.append((coll, r.json()["id"]))
        return r.json()["id"]

    w = {}
    for side, city in (("HERE", "Salem"), ("THERE", "Madurai")):
        n, big = f"T461 {side} {TAG}", 7 if side == "HERE" else 9
        b = make("/locations/branches", "branches", name=f"{n} office", city=city, state="Tamil Nadu")
        c = make("/clients", "clients", name=f"{n} client", branch_id=b)
        p = make("/projects", "projects", name=f"{n} project", client_id=c, status="in_progress")
        person = make("/users", "users", name=f"{n} person", email=f"t461.{side.lower()}.{TAG}@dotindot.in", password=PASSWORD, role="employee")
        requests.put(f"{API}/users/{person}", headers=sa, json={"branch_id": b})
        lead = make("/sales/leads", "leads", name=f"{n} lead", branch_id=b, estimated_value=1000 * big)
        w[side] = {
            "branch": b, "client": c, "project": p, "person": person, "lead": lead,
            "quote": make("/sales/quotes", "quotes", title=f"{n} quote", client_id=c, items=[{"description": f"{n} line", "qty": 1, "unit_price": 100}]),
            "target": make("/sales/targets", "targets", scope="branch", branch_id=b, period=MONTH, amount=5000),
            "tx": make("/finance/transactions", "transactions", type="income", date=TODAY, amount=1000 * big, category="other", client_id=c, description=f"{n} income"),
            "expense": make("/finance/expenses", "expenses", date=TODAY, category="misc", amount=big, description=f"{n} claim", client_id=c),
            "campaign": make("/finance/campaigns", "campaigns", name=f"{n} spend", client_id=c, spend=10 * big),
            "asset": make("/assets", "assets", name=f"{n} laptop", branch_id=b),
            "ad": make("/ads/campaigns", "ad_campaigns", name=f"{n} ad", client_id=c),
            "post": make("/social/posts", "social_posts", caption=f"{n} post", client_id=c, platform="instagram", scheduled_at=f"{TODAY}T11:00", content_type="static"),
            "ticket": make("/support/tickets", "tickets", kind="client", client_id=c, subject=f"{n} ticket", body="Please look"),
            "password": make("/passwords", "password_entries", name=f"{n} tool", branch_id=b, username="ops", password="s3cret-value"),
            "plan": make("/hr/skill-plans", "hr_skill_plans", user_id=person, skill=f"{n} skill"),
        }
    w["company_tx"] = make("/finance/transactions", "transactions", type="expense", date=TODAY, amount=77, category="operational", description=f"T461 WHOLE {TAG} rent")
    yield w
    for coll, rid in reversed(made):
        requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})


@pytest.fixture(scope="module")
def limited(sa, world):
    """People limited to HERE, one per job role."""
    out, ids = {}, []
    for role in ("admin", "finance", "sales", "pm", "hr", "ads_manager", "social_manager"):
        email = f"t461.{role}.{TAG}@dotindot.in".replace("_", "-")
        u = requests.post(f"{API}/users", headers=sa, json={"name": f"T461 {role} {TAG}", "email": email, "password": PASSWORD, "role": role}).json()
        ids.append(u["id"])
        r = requests.put(f"{API}/access/users/{u['id']}/branches", headers=sa, json={"assignments": [{"branch_id": world["HERE"]["branch"], "branch_role": "manager"}]})
        assert r.status_code == 200, r.text
        out[role] = {"h": _login(email), "id": u["id"], "email": email}
    yield out
    for uid in ids:
        requests.delete(f"{API}/users/{uid}", headers=sa)


LISTS = {
    "admin": "clients projects sales/leads sales/quotes sales/targets sales/overview finance/transactions finance/expenses finance/marketing finance/project-profit finance/employee-revenue "
             "assets ads/campaigns social/posts support/tickets passwords hr/people hr/skill-plans users access/users agents locations/branches logs lead-flow notifications search?q=T461 dashboard/manager",
    "finance": "finance/transactions finance/expenses finance/project-profit finance/marketing finance/employee-revenue clients projects assets sales/quotes sales/targets notifications",
    "sales": "sales/leads sales/quotes sales/targets sales/overview sales/hud clients lead-flow notifications", "pm": "clients projects finance/project-profit support/tickets daily/team notifications",
    "hr": "hr/people hr/skill-plans support/tickets notifications", "ads_manager": "ads/campaigns clients notifications", "social_manager": "social/posts clients notifications"}


@pytest.mark.parametrize("role", list(LISTS))
def test_lists_stop_at_the_persons_locations(sa, limited, world, role):
    seen = 0
    for path in LISTS[role].split():
        r = requests.get(f"{API}/{path}", headers=limited[role]["h"])
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        assert f"T461 THERE {TAG}" not in r.text, f"{role} sees another location's record in /{path}"
        assert f"T461 WHOLE {TAG}" not in r.text, f"{role} sees the company's own entry in /{path}"
        seen += f"T461 HERE {TAG}" in r.text
    assert seen >= 1                                       # and theirs is there


def test_totals_add_up_only_those_locations(sa, limited, world):
    h = limited["finance"]["h"]
    led = requests.get(f"{API}/finance/transactions", headers=h).json()
    assert led["totals"]["income"] == 7000 and led["totals"]["expense"] == 0
    top = requests.get(f"{API}/finance/overview", headers=h).json()
    assert top["income_ytd"] == 7000 and top["net_this_month"] == 7000 and top["pending_approvals"] == 1 and top["subscription_burn_monthly"] is None
    assert requests.get(f"{API}/ads/overview", headers=limited["ads_manager"]["h"]).json()["totals"]["campaigns"] == 1
    assert requests.get(f"{API}/social/summary", headers=limited["social_manager"]["h"]).json()["total"] == 1
    ov = requests.get(f"{API}/sales/overview", headers=limited["sales"]["h"]).json()
    assert ov["total_leads"] == 1 and [t["branch_id"] for t in ov["targets"]] == [world["HERE"]["branch"]]
    everything = requests.get(f"{API}/finance/transactions", headers=sa).text                      # whoever covers every location still sees it all
    assert all(f"T461 {x} {TAG}" in everything for x in ("HERE", "THERE", "WHOLE"))


def _sheet(res):
    assert res.status_code == 200, res.text[:200]
    return "\n".join(str(c) for ws in openpyxl.load_workbook(io.BytesIO(res.content), read_only=True) for row in ws.iter_rows(values_only=True) for c in row if c is not None)


def test_downloads_and_reports_stop_there_too(limited, world):
    h = limited["admin"]["h"]
    for what in "clients projects ledger expenses marketing project-profit employee-revenue leads quotes targets assets ad-campaigns social-posts logs ai-agents".split():
        text = _sheet(requests.get(f"{API}/exports/{what}", headers=h, params={"format": "xlsx"}))
        assert f"T461 THERE {TAG}" not in text and f"T461 WHOLE {TAG}" not in text, what
    for t in requests.get(f"{API}/reports/templates", headers=h).json():
        r = requests.get(f"{API}/reports/template/{t['key']}", headers=h, params={"date_from": f"{TODAY[:4]}-01-01", "date_to": f"{TODAY[:4]}-12-31"})
        assert r.status_code == 200 and f"T461 THERE {TAG}" not in r.text and f"T461 WHOLE {TAG}" not in r.text, t["key"]
    for module in ("clients", "projects", "ledger", "expenses", "leads", "quotes"):
        r = requests.post(f"{API}/reports/custom/preview", headers=h, json={"module": module})
        assert r.status_code == 200 and f"T461 THERE {TAG}" not in r.text, module


BY_ADDRESS = [("client", "/clients/{}"), ("client", "/clients/{}/dashboard"), ("project", "/projects/{}"), ("project", "/finance/project-profit/{}"), ("lead", "/sales/leads/{}"), ("quote", "/sales/quotes/{}"),
              ("quote", "/exports/quote/{}"), ("asset", "/assets/{}"), ("ad", "/ads/campaigns/{}"), ("ticket", "/support/tickets/{}"), ("person", "/hr/people/{}"), ("person", "/users/{}/logins"), ("person", "/users/{}/assignments")]


@pytest.mark.parametrize("what,path", BY_ADDRESS)
def test_a_record_opens_only_where_you_work(limited, world, what, path):
    h = limited["admin"]["h"]
    assert requests.get(f"{API}{path.format(world['HERE'][what])}", headers=h).status_code == 200
    r = requests.get(f"{API}{path.format(world['THERE'][what])}", headers=h)
    assert r.status_code == 403 and "location outside your access" in r.json()["detail"]


CHANGES = [("PUT", "client", "/clients/{}", {"city": "X"}), ("POST", "client", "/clients/{}/credentials", {"label": "a", "username": "b", "secret": "c"}), ("PUT", "project", "/projects/{}", {"description": "X"}),
           ("PUT", "lead", "/sales/leads/{}", {"city": "X"}), ("POST", "lead", "/sales/leads/{}/stage", {"stage": "contacted"}), ("PUT", "quote", "/sales/quotes/{}", {"title": "X"}), ("PUT", "tx", "/finance/transactions/{}", {"amount": 1}),
           ("POST", "expense", "/finance/expenses/{}/approve", {}), ("PUT", "campaign", "/finance/campaigns/{}", {"spend": 1}), ("PUT", "asset", "/assets/{}", {"notes": "X"}), ("POST", "asset", "/assets/{}/retire", {}),
           ("PUT", "ad", "/ads/campaigns/{}", {"notes": "X"}), ("POST", "ad", "/ads/campaigns/{}/metrics", {"date": TODAY, "spend": 5}), ("PUT", "post", "/social/posts/{}", {"caption": "X"}), ("PUT", "ticket", "/support/tickets/{}", {"priority": "low"}),
           ("PUT", "person", "/users/{}", {"city": "X"}), ("PUT", "person", "/hr/people/{}", {"designation": "X"}), ("PUT", "person", "/access/users/{}/permissions", {"overrides": {}}), ("PUT", "branch", "/locations/branches/{}", {"city": "X"}),
           ("PUT", "plan", "/hr/skill-plans/{}", {"target_level": 4}), ("DELETE", "client", "/clients/{}", None), ("DELETE", "tx", "/finance/transactions/{}", None), ("DELETE", "target", "/sales/targets/{}", None),
           ("DELETE", "lead", "/records/leads/{}", None), ("DELETE", "asset", "/records/assets/{}", None), ("DELETE", "expense", "/records/expenses/{}", None), ("DELETE", "post", "/records/social_posts/{}", None),
           ("DELETE", "ticket", "/records/tickets/{}", None), ("DELETE", "plan", "/records/hr_skill_plans/{}", None), ("DELETE", "password", "/records/password_entries/{}", None)]


@pytest.mark.parametrize("method,what,path,body", CHANGES)
def test_a_record_changes_only_where_you_work(limited, world, method, what, path, body):
    r = requests.request(method, f"{API}{path.format(world['THERE'][what])}", headers=limited["admin"]["h"], json=body)
    assert r.status_code == 403, (method, path, r.status_code, r.text)


def test_many_at_once_skips_the_others(sa, limited, world):
    r = requests.post(f"{API}/records/leads/bulk-delete", headers=limited["admin"]["h"], json={"ids": [world["THERE"]["lead"]]}).json()
    assert r["deleted"] == 0 and "outside your access" in r["skipped"][0]["reason"]
    assert requests.post(f"{API}/assets/bulk-delete", headers=limited["admin"]["h"], json={"ids": [world["THERE"]["asset"]]}).json()["deleted"] == 0
    assert requests.get(f"{API}/sales/leads/{world['THERE']['lead']}", headers=sa).status_code == 200


@pytest.mark.parametrize("path,body", [
    ("/finance/transactions", {"type": "expense", "date": TODAY, "amount": 1, "category": "misc"}), ("/projects", {"name": "T461 x", "status": "kickoff"}), ("/social/posts", {"platform": "instagram", "scheduled_at": f"{TODAY}T11:00", "content_type": "static"}),
    ("/ads/campaigns", {"name": "T461 x"}), ("/sales/quotes", {"title": "T461 x", "items": [{"description": "x", "qty": 1, "unit_price": 1}]})])
def test_new_work_cannot_be_put_on_another_locations_client(limited, world, path, body):
    r = requests.post(f"{API}{path}", headers=limited["admin"]["h"], json={**body, "client_id": world["THERE"]["client"]})
    assert r.status_code == 403 and "client belongs to a location outside" in r.json()["detail"]


def test_what_a_limited_person_adds_stays_in_their_sight(sa, limited, world):
    h, here = limited["admin"]["h"], world["HERE"]["branch"]
    made = [("transactions", "/finance/transactions", requests.post(f"{API}/finance/transactions", headers=limited["finance"]["h"], json={"type": "expense", "date": TODAY, "amount": 3, "category": "misc", "description": f"T461 mine {TAG}"})),
            ("assets", "/assets", requests.post(f"{API}/assets", headers=h, json={"name": f"T461 mine {TAG}"})),
            ("ad_campaigns", "/ads/campaigns", requests.post(f"{API}/ads/campaigns", headers=h, json={"name": f"T461 mine {TAG}"})),
            ("social_posts", "/social/posts", requests.post(f"{API}/social/posts", headers=h, json={"caption": f"T461 mine {TAG}", "platform": "instagram", "content_type": "static", "scheduled_at": f"{TODAY}T10:00"}))]
    try:
        for coll, lst, r in made:
            assert r.status_code == 200 and r.json()["branch_id"] == here, (coll, r.text)
            assert f"T461 mine {TAG}" in requests.get(f"{API}{lst}", headers=h).text, coll
        tx = made[0][2].json()["id"]                                  # emptying its location doesn't take it out of their sight either
        assert requests.put(f"{API}/finance/transactions/{tx}", headers=limited["finance"]["h"], json={"branch_id": None}).status_code == 200
        assert f"T461 mine {TAG}" in requests.get(f"{API}/finance/transactions", headers=limited["finance"]["h"]).text
        by_all = requests.post(f"{API}/finance/transactions", headers=sa, json={"type": "expense", "date": TODAY, "amount": 3, "category": "misc"}).json()
        assert not by_all["branch_id"]                                # whoever covers every location can still book for the whole company
        requests.delete(f"{API}/records/transactions/{by_all['id']}", headers=sa, params={"permanent": True})
    finally:
        for coll, _, r in made:
            requests.delete(f"{API}/records/{coll}/{r.json()['id']}", headers=sa, params={"permanent": True})


def test_company_wide_modules_need_to_be_given(sa, limited):
    f = limited["finance"]
    perms = set(requests.get(f"{API}/me/permissions", headers=f["h"]).json()["permissions"])
    assert not perms & {"finance.gst", "finance.loans", "finance.budgets", "finance.subscriptions", "finance.api_credits", "payroll"} and "finance.ledger" in perms
    for path in ("/gst/returns?month=2026-11", "/finance/loans", "/finance/subscriptions", "/finance/api-credits/overview", "/hr/payroll/runs"):
        assert requests.get(f"{API}{path}", headers=f["h"]).status_code == 403, path
    r = requests.put(f"{API}/access/users/{f['id']}/permissions", headers=sa, json={"overrides": {"finance.gst": True}}).json()
    assert "finance.gst" in r["effective_permissions"] and "finance.gst" not in r["usual_permissions"]
    assert requests.get(f"{API}/gst/returns?month=2026-11", headers=f["h"]).status_code == 200
    r = requests.put(f"{API}/access/users/{f['id']}/branches", headers=sa, json={"assignments": []})        # no limits: back to the whole job role
    assert r.status_code == 200 and "finance.loans" in requests.get(f"{API}/me/permissions", headers=f["h"]).json()["permissions"]


def test_logins_made_or_changed_by_a_limited_admin(sa, limited, world):
    h, mail = limited["admin"]["h"], f"t461.new.{TAG}@dotindot.in"
    u = requests.post(f"{API}/users", headers=h, json={"name": f"T461 HERE {TAG} new", "email": mail, "password": PASSWORD, "role": "pm"})
    assert u.status_code == 200, u.text
    uid = u.json()["id"]
    try:
        assert f"T461 THERE {TAG}" not in requests.get(f"{API}/clients", headers=_login(mail)).text        # it covers what its maker covers
        both = [{"branch_id": world[k]["branch"], "branch_role": "staff"} for k in ("HERE", "THERE")]
        for assignments in (both, []):                                                                       # [] would be every location
            assert requests.put(f"{API}/access/users/{uid}/branches", headers=h, json={"assignments": assignments}).status_code == 403
        assert requests.put(f"{API}/access/users/{uid}/branches", headers=sa, json={"assignments": both}).status_code == 200
        r = requests.put(f"{API}/users/{uid}", headers=h, json={"password": "Another@2026"})                 # now it sees more than the admin does
        assert r.status_code == 403 and "outside yours" in r.json()["detail"]
    finally:
        requests.delete(f"{API}/users/{uid}", headers=sa)


def test_your_own_work_stays_yours_elsewhere(sa, limited, world):
    """A lead passed to you, a laptop you hold, a ticket you raised: yours, whatever its location."""
    s = limited["sales"]
    requests.put(f"{API}/sales/leads/{world['THERE']['lead']}", headers=sa, json={"owner_id": s["id"]})
    assert requests.get(f"{API}/sales/leads/{world['THERE']['lead']}", headers=s["h"]).status_code == 200
    requests.put(f"{API}/sales/leads/{world['THERE']['lead']}", headers=sa, json={"owner_id": None})
    assert requests.get(f"{API}/sales/leads/{world['THERE']['lead']}", headers=s["h"]).status_code == 403


def test_a_timesheet_moves_with_the_person(sa, limited, world):
    person = world["THERE"]["person"]
    h = _login(f"t461.there.{TAG}@dotindot.in")
    week = requests.get(f"{API}/timesheets/me", headers=h).json()["week_start"]
    r = requests.put(f"{API}/timesheets/me", headers=h, json={"week_start": week, "rows": [{"task": "Calls", "hours": {week: 2}}]})
    assert r.status_code == 200, r.text
    sid, pm = r.json().get("id") or r.json()["sheet"]["id"], limited["pm"]["h"]
    assert requests.get(f"{API}/timesheets/{sid}", headers=pm).status_code == 403
    requests.put(f"{API}/users/{person}", headers=sa, json={"branch_id": world["HERE"]["branch"]})
    assert requests.get(f"{API}/timesheets/{sid}", headers=pm).status_code == 200
    requests.put(f"{API}/users/{person}", headers=sa, json={"branch_id": world["THERE"]["branch"]})


# ---------------------------------------------------------------- deletes
@pytest.mark.parametrize("coll,make,body,address", [
    ("transactions", "/finance/transactions", {"type": "expense", "date": TODAY, "amount": 5, "category": "misc"}, "/finance/transactions/{}"), ("subscriptions", "/finance/subscriptions", {"name": "T461 tool", "cost": 5, "billing_cycle": "monthly"}, "/finance/subscriptions/{}"),
    ("campaigns", "/finance/campaigns", {"name": "T461 spend"}, "/finance/campaigns/{}"), ("budgets", "/finance/budgets", {"period": "2031-01", "category": "misc", "amount": 5}, "/finance/budgets/{}"),
    ("targets", "/sales/targets", {"scope": "team", "period": "2031-01", "amount": 5}, "/sales/targets/{}"), ("leads", "/sales/leads", {"name": "T461 lead"}, "/sales/leads/{}"),
    ("social_posts", "/social/posts", {"platform": "instagram", "content_type": "static", "scheduled_at": "2031-01-01T10:00"}, "/social/posts/{}"), ("ad_campaigns", "/ads/campaigns", {"name": "T461 ad"}, "/ads/campaigns/{}"),
    ("influencers", "/influencers", {"name": "T461 influencer", "handle": "@t461"}, "/influencers/{}"), ("training_courses", "/training/courses", {"title": "T461 course"}, "/training/courses/{}"),
    ("password_entries", "/passwords", {"name": "T461 tool", "username": "ops"}, "/passwords/{}"), ("branches", "/locations/branches", {"name": "T461 office", "city": "Salem"}, "/locations/branches/{}"), ("clients", "/clients", {"name": "T461 bin client"}, "/clients/{}")])
def test_every_delete_button_goes_to_recently_deleted(sa, coll, make, body, address):
    r = requests.post(f"{API}{make}", headers=sa, json=body)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert requests.delete(f"{API}{address.format(rid)}", headers=sa).status_code == 200
    snap = next((s for s in requests.get(f"{API}/workspace/recycle-bin", headers=sa).json() if s["record_id"] == rid), None)
    assert snap and snap["coll"] == coll and snap["label"] and snap["label"] != rid, snap
    assert requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=sa).status_code == 200
    assert requests.get(f"{API}/workspace/{coll}/{rid}", headers=sa).status_code == 200
    requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})


def test_a_client_deleted_from_its_page_comes_back_whole(sa):
    c = requests.post(f"{API}/clients", headers=sa, json={"name": f"T461 whole {TAG}"}).json()["id"]
    p = requests.post(f"{API}/projects", headers=sa, json={"name": f"T461 whole {TAG}", "client_id": c, "status": "kickoff"}).json()["id"]
    assert requests.delete(f"{API}/clients/{c}", headers=sa).status_code == 200
    assert requests.get(f"{API}/projects/{p}", headers=sa).status_code == 404
    snap = next(s for s in requests.get(f"{API}/workspace/recycle-bin", headers=sa).json() if s["record_id"] == c)
    requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=sa)
    assert requests.get(f"{API}/projects/{p}", headers=sa).json()["client_id"] == c
    requests.delete(f"{API}/records/clients/{c}", headers=sa, params={"permanent": True})


# ---------------------------------------------------------------- pages, downloads and saving
def test_a_download_holds_what_the_page_shows(sa, world):
    here = world["HERE"]
    for what, params in (("ledger", {"branch": here["branch"]}), ("assets", {"search": f"T461 HERE {TAG}"}), ("projects", {"search": f"T461 HERE {TAG}", "status": "open"}), ("social-posts", {"client_id": here["client"]}), ("ad-campaigns", {"client_id": here["client"]})):
        text = _sheet(requests.get(f"{API}/exports/{what}", headers=sa, params={**params, "format": "xlsx"}))
        assert f"T461 HERE {TAG}" in text and f"T461 THERE {TAG}" not in text and f"T461 WHOLE {TAG}" not in text, what
    done = _sheet(requests.get(f"{API}/exports/projects", headers=sa, params={"search": f"T461 HERE {TAG}", "status": "completed", "format": "xlsx"}))
    assert f"HERE {TAG} project" not in done
    pdf = requests.get(f"{API}/exports/ledger", headers=sa, params={"branch": here["branch"], "format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_reports_place_money_where_the_ledger_does(sa, world):
    """A Chennai client's project run by Erode: the Ledger counts it for Erode, so the reports do too."""
    here, there = world["HERE"], world["THERE"]
    p = requests.post(f"{API}/projects", headers=sa, json={"name": f"T461 moved {TAG}", "client_id": there["client"], "branch_id": here["branch"], "status": "in_progress"}).json()["id"]
    t = requests.post(f"{API}/finance/transactions", headers=sa, json={"type": "income", "date": TODAY, "amount": 500, "category": "other", "client_id": there["client"], "project_id": p}).json()["id"]
    try:
        span = {"date_from": f"{MONTH}-01", "date_to": TODAY, "branches": here["branch"]}
        led = requests.get(f"{API}/finance/transactions", headers=sa, params={"branch": here["branch"]}).json()["totals"]["income"]
        d = requests.get(f"{API}/reports/template/monthly-financial", headers=sa, params=span).json()
        assert next(s["value"] for s in d["summary"] if s["label"] == "Income") == led == 7500
        assert not [s for s in d["sections"] if "Budget" in s["title"] or "subscriptions" in s["title"]] and d["notes"]
        d = requests.get(f"{API}/reports/template/project-delivery", headers=sa, params=span).json()
        assert f"T461 moved {TAG}" in str(d["sections"])
        r = requests.post(f"{API}/reports/custom/preview", headers=sa, json={"module": "expenses", "branches": [here["branch"]]}).json()
        assert f"HERE {TAG} claim" in str(r["rows"]) and f"THERE {TAG} claim" not in str(r["rows"])
    finally:
        requests.delete(f"{API}/records/transactions/{t}", headers=sa, params={"permanent": True})
        requests.delete(f"{API}/records/projects/{p}", headers=sa, params={"permanent": True})


def test_your_target_is_on_your_dashboard(sa, limited):
    s = limited["sales"]
    t = requests.post(f"{API}/sales/targets", headers=sa, json={"scope": "user", "user_id": s["id"], "period": MONTH, "amount": 4000}).json()["id"]
    assert requests.get(f"{API}/dashboard/staff", headers=s["h"]).json()["sales"]["target"] == 4000
    requests.delete(f"{API}/records/targets/{t}", headers=sa, params={"permanent": True})


@pytest.mark.parametrize("coll,path,body,emptied", [
    ("social_posts", "/social/posts", {"platform": "instagram", "content_type": "static", "scheduled_at": "2031-01-01T10:00"}, ("client_id", "assigned_to")),
    ("ad_campaigns", "/ads/campaigns", {"name": "T461 ad", "start_date": "2031-01-01", "end_date": "2031-02-01"}, ("client_id", "start_date", "end_date")),
    ("assets", "/assets", {"name": "T461 asset", "purchase_date": "2026-01-01", "next_maintenance_date": "2031-01-01", "maintenance_interval_days": 90}, ("branch_id", "purchase_date", "next_maintenance_date", "maintenance_interval_days")),
    ("partnerships", "/partnerships", {"name": "T461 partner", "renewal_date": "2031-01-01"}, ("renewal_date",))])
def test_an_emptied_box_is_saved_empty(sa, world, coll, path, body, emptied):
    more = {"client_id": world["HERE"]["client"], "assigned_to": world["HERE"]["person"], "branch_id": world["HERE"]["branch"]}
    doc = requests.post(f"{API}{path}", headers=sa, json={**body, **{k: more[k] for k in emptied if k in more}}).json()
    assert all(doc[k] for k in emptied), doc
    assert requests.put(f"{API}{path}/{doc['id']}", headers=sa, json={k: None for k in emptied}).status_code == 200
    now = requests.get(f"{API}/workspace/{coll}/{doc['id']}", headers=sa).json()
    now = now.get("doc", now)
    assert [k for k in emptied if now.get(k)] == []
    requests.delete(f"{API}/records/{coll}/{doc['id']}", headers=sa, params={"permanent": True})


ODD = '=R&D\x0b <b>Labs</b> </para> "x" <img src=x> தமிழ் 😀'


def test_any_name_fits_a_pdf_and_a_spreadsheet(sa):
    c = requests.post(f"{API}/clients", headers=sa, json={"name": ODD}).json()
    q = requests.post(f"{API}/sales/quotes", headers=sa, json={"title": ODD, "client_id": c["id"], "items": [{"description": ODD, "qty": 1, "unit_price": 10}]}).json()
    a = requests.post(f"{API}/ads/campaigns", headers=sa, json={"name": ODD, "client_id": c["id"]}).json()
    try:
        for path, p in ((f"/exports/quote/{q['id']}", {}), ("/reports/template/ads-performance/export", {"client_id": c["id"], "format": "pdf"}), ("/exports/clients", {"format": "pdf"})):
            r = requests.get(f"{API}{path}", headers=sa, params=p)
            assert r.status_code == 200 and r.content[:4] == b"%PDF", (path, r.text[:200])
        r = requests.get(f"{API}/exports/clients", headers=sa, params={"format": "xlsx"})
        cells = [x for ws in openpyxl.load_workbook(io.BytesIO(r.content)) for row in ws.iter_rows() for x in row if isinstance(x.value, str) and "Labs" in x.value]
        assert cells and all(x.data_type == "s" for x in cells)                 # text, never a formula Excel would run
    finally:
        for coll, x in (("ad_campaigns", a), ("quotes", q), ("clients", c)):
            requests.delete(f"{API}/records/{coll}/{x['id']}", headers=sa, params={"permanent": True})


# ---------------------------------------------------------------- deleting a location
def test_deleting_a_location_unlinks_everything_and_can_be_undone(sa):
    """What pointed to it: work and money go back to "no location", its own targets and holidays go, its CEO isn't one any more — and it all comes back."""
    n, made = f"T461 GONE {TAG}", []

    def make(path, coll, **body):
        r = requests.post(f"{API}{path}", headers=sa, json=body)
        assert r.status_code == 200, (path, r.text)
        made.append((coll, r.json()["id"]))
        return r.json()["id"]

    def one(path, rid):
        rows = requests.get(f"{API}{path}", headers=sa).json()
        rows = rows if isinstance(rows, list) else next(v for v in rows.values() if isinstance(v, list))
        return next((x for x in rows if x["id"] == rid), None)

    try:
        head = make("/users", "users", name=f"{n} head", email=f"t461-head-{TAG}@dotindot.in", password=PASSWORD, role="admin")
        old, other = make("/locations/branches", "branches", name=f"{n} office", city="Salem", state="Tamil Nadu", manager_id=head), \
            make("/locations/branches", "branches", name=f"{n} other office", city="Madurai", state="Tamil Nadu")
        client, moved = make("/clients", "clients", name=f"{n} client", branch_id=old), make("/clients", "clients", name=f"{n} moved client", branch_id=old)
        tx = make("/finance/transactions", "transactions", type="expense", date=TODAY, amount=5, category="operational", description=f"{n} rent", branch_id=old)
        asset, target = make("/assets", "assets", name=f"{n} laptop", branch_id=old), make("/sales/targets", "targets", scope="branch", branch_id=old, period=MONTH, amount=500)
        year = int(TODAY[:4]) + 1
        only, both = make("/holidays", "holidays", name=f"{n} fair", date=f"{year}-03-02", type="company", branch_ids=[old]), \
            make("/holidays", "holidays", name=f"{n} festival", date=f"{year}-03-03", type="company", branch_ids=[old, other])
        person = make("/users", "users", name=f"{n} person", email=f"t461-person-{TAG}@dotindot.in", password=PASSWORD, role="sales")

        def access(*places):
            r = requests.put(f"{API}/access/users/{person}/branches", headers=sa, json={"assignments": [{"branch_id": b, "branch_role": "manager"} for b in places]})
            assert r.status_code == 200, r.text
        assert old in requests.get(f"{API}/auth/me", headers=_login(f"t461-head-{TAG}@dotindot.in")).json()["ceo_of"]

        # someone who could see only this location would be left with "no limit": refused, on every way of deleting it
        access(old)
        for r in (requests.delete(f"{API}/records/branches/{old}", headers=sa), requests.delete(f"{API}/workspace/branches/{old}", headers=sa, params={"cascade": True})):
            assert r.status_code == 400 and f"{n} person can only see this location" in r.json()["detail"], r.text
        r = requests.post(f"{API}/records/branches/bulk-delete", headers=sa, json={"ids": [old]}).json()
        assert r["deleted"] == 0 and "can only see this location" in r["skipped"][0]["reason"]

        access(old, other)
        linked = requests.get(f"{API}/records/branches/{old}/dependents", headers=sa).json()
        assert linked["clients"] == 2 and linked["users"] == 1 and linked["holidays"] == 2 and linked["targets"] == 1
        assert requests.delete(f"{API}/records/branches/{old}", headers=sa).status_code == 200
        limits = [a["branch_id"] for a in one("/access/users", person)["branch_assignments"]]
        assert limits == [other]
        assert not one("/clients", client).get("branch_id") and not one("/assets", asset).get("branch_id") and not one("/finance/transactions", tx).get("branch_id")
        assert one("/sales/targets", target) is None
        days = requests.get(f"{API}/holidays", headers=sa, params={"year": year}).text
        assert f"{n} fair" not in days and f"{n} festival" in days      # a holiday of that office alone doesn't become everyone's
        assert not requests.get(f"{API}/auth/me", headers=_login(f"t461-head-{TAG}@dotindot.in")).json().get("ceo_of")

        assert requests.put(f"{API}/clients/{moved}", headers=sa, json={"branch_id": other}).status_code == 200
        snap = next(x for x in requests.get(f"{API}/workspace/recycle-bin", headers=sa).json() if x["record_id"] == old)
        assert requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=sa).status_code == 200
        assert one("/clients", client)["branch_id"] == old and one("/assets", asset)["branch_id"] == old and one("/finance/transactions", tx)["branch_id"] == old
        assert one("/clients", moved)["branch_id"] == other              # moved since: stays where it was moved to
        assert one("/sales/targets", target) and f"{n} fair" in requests.get(f"{API}/holidays", headers=sa, params={"year": year}).text
        assert {(a["branch_id"], a["branch_role"]) for a in one("/access/users", person)["branch_assignments"]} == {(old, "manager"), (other, "manager")}
        assert requests.get(f"{API}/auth/me", headers=_login(f"t461-head-{TAG}@dotindot.in")).json()["ceo_of"] == [old]
    finally:
        for coll, rid in sorted(made, key=lambda m: m[0] == "branches"):   # the locations last
            requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})


# ---------------------------------------------------------------- what the page offers, the server accepts
def test_buttons_are_offered_only_where_they_work(sa, limited, world):
    h = limited["admin"]["h"]
    rows = {u["id"]: u for u in requests.get(f"{API}/users", headers=h).json()}
    for uid, u in rows.items():
        r = requests.put(f"{API}/users/{uid}", headers=h, json={"designation": u.get("designation") or "x"})
        assert (r.status_code == 200) == u["can_change"], (u["name"], u["can_change"], r.status_code, r.text[:120])
    for where in ("HERE", "THERE"):
        d = requests.get(f"{API}/employees/{world[where]['person']}", headers=h).json()
        assert d["can_edit"] is (where == "HERE") and d["within_reach"] is (where == "HERE")
        r = requests.put(f"{API}/employees/{world[where]['person']}/profile", headers=h, json={"designation": "Designer"})
        assert (r.status_code == 200) is d["can_edit"]


def test_saving_a_form_may_send_back_what_was_there(sa, limited, world):
    """A domain of another location's client that this person looks after: they can open it, so saving its form has to work too."""
    me = limited["admin"]
    host = requests.post(f"{API}/infra/items", headers=sa, json={"kind": "server", "name": f"t461 server {TAG}", "client_id": world["THERE"]["client"]}).json()
    linked = {"kind": "domain", "name": f"t461-{TAG}.in", "client_id": world["THERE"]["client"], "responsible_id": me["id"], "runs_on": host["id"], "cycle_months": 12}
    item = requests.post(f"{API}/infra/items", headers=sa, json={**linked, "cost": 900}).json()
    try:
        assert requests.get(f"{API}/infra/items/{host['id']}", headers=me["h"]).status_code == 404         # the server it runs on isn't theirs to see
        r = requests.put(f"{API}/infra/items/{item['id']}", headers=me["h"], json={**linked, "cost": 950})
        assert r.status_code == 200 and r.json()["cost"] == 950 and r.json()["runs_on"] == host["id"], r.text
        mine = requests.post(f"{API}/infra/items", headers=me["h"], json={"kind": "domain", "name": f"t461-mine-{TAG}.in", "client_id": world["HERE"]["client"]}).json()
        r = requests.put(f"{API}/infra/items/{mine['id']}", headers=me["h"], json={"kind": "domain", "name": mine["name"], "client_id": world["THERE"]["client"]})
        assert r.status_code == 403                                             # but nothing can be moved to a client they don't have
        requests.delete(f"{API}/records/infra_items/{mine['id']}", headers=sa, params={"permanent": True})
    finally:
        for made in (item, host):
            requests.delete(f"{API}/records/infra_items/{made['id']}", headers=sa, params={"permanent": True})


def test_staff_of_a_location_change_only_what_is_theirs(sa, world):
    """Staff of a location see everything there and change what is theirs; its Manager changes everything. Deleting and converting follow the same rule as editing."""
    here, n = world["HERE"]["branch"], f"T461 staff {TAG}"
    people = {}
    for role in ("staff", "manager"):
        email = f"t461-{role}-{TAG}@dotindot.in"
        uid = requests.post(f"{API}/users", headers=sa, json={"name": f"{n} {role}", "email": email, "password": PASSWORD, "role": "admin", "branch_id": here}).json()["id"]
        assert requests.put(f"{API}/access/users/{uid}/branches", headers=sa, json={"assignments": [{"branch_id": here, "branch_role": role}]}).status_code == 200
        people[role] = {"id": uid, "h": _login(email)}
    staff, manager, made = people["staff"], people["manager"], []

    def add(address, coll, body, by=sa):
        r = requests.post(f"{API}{address}", headers=by, json=body)
        assert r.status_code == 200, r.text
        made.append((coll, r.json()["id"]))
        return r.json()["id"]
    try:
        client = add("/clients", "clients", {"name": f"{n} client", "industry": "other", "branch_id": here})
        project = add("/projects", "projects", {"client_id": client, "name": f"{n} project"})
        lead = add("/sales/leads", "leads", {"name": f"{n} lead", "company": f"{n} lead", "owner_id": manager["id"], "branch_id": here})
        assert requests.post(f"{API}/sales/leads/{lead}/stage", headers=sa, json={"stage": "won"}).status_code == 200
        for coll, address, rid in (("clients", "/clients", client), ("projects", "/projects", project), ("leads", "/sales/leads", lead)):
            assert requests.get(f"{API}{address}/{rid}", headers=staff["h"]).status_code == 200                      # seen
            tries = [requests.put(f"{API}{address}/{rid}", headers=staff["h"], json={"name": f"{n} taken"}), requests.delete(f"{API}{address}/{rid}", headers=staff["h"]),
                     requests.delete(f"{API}/records/{coll}/{rid}", headers=staff["h"])]
            if coll == "leads":
                tries += [requests.post(f"{API}{address}/{rid}/stage", headers=staff["h"], json={"stage": "lost"}), requests.post(f"{API}{address}/{rid}/convert", headers=staff["h"], json={"mode": "new_client"})]
            assert all(r.status_code == 403 and "Manager" in r.json()["detail"] for r in tries), [(r.status_code, r.text[:90]) for r in tries]
            bulk = requests.post(f"{API}/records/{coll}/bulk-delete", headers=staff["h"], json={"ids": [rid]}).json()
            assert bulk["deleted"] == 0 and bulk["skipped"]
            assert requests.put(f"{API}{address}/{rid}", headers=manager["h"], json={"name": f"{n} by the manager"}).status_code == 200
        own = add("/clients", "clients", {"name": f"{n} own client", "industry": "other", "branch_id": here}, staff["h"])
        assert requests.put(f"{API}/clients/{own}", headers=staff["h"], json={"notes": "mine"}).status_code == 200
        assert requests.delete(f"{API}/records/clients/{own}", headers=staff["h"]).status_code == 200
    finally:
        for coll, rid in reversed(made):
            requests.delete(f"{API}/records/{coll}/{rid}", headers=sa, params={"permanent": True})
        for p in people.values():
            requests.delete(f"{API}/records/users/{p['id']}", headers=sa, params={"permanent": True})
