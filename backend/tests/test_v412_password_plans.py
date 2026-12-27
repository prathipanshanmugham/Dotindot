"""v4.12 — the Password Manager says which apps are premium and on which plan (Pro, Max …), what they cost and when they renew. Only to admins:
super admins and Admin / CEOs. Nobody else gets any of it in any answer, and nobody else's saving changes it.
Self-contained: makes its own logins, entries, location and subscriptions (names tagged) and removes them."""
import json
import os
import uuid
from datetime import date, timedelta

import pytest
import requests

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "unused")
os.environ.setdefault("JWT_SECRET", "test-only")
from cryptography.fernet import Fernet  # noqa: E402
os.environ.setdefault("CRED_ENCRYPTION_KEY", Fernet.generate_key().decode())
import login_plans as lp  # noqa: E402  (what the functions below need no database)
import routes_passwords  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
TODAY = date.today()
SECRETS = {"plan", "level", "cost", "currency", "billing_cycle", "renewal_date", "renews_on", "subscription_id", "subscription_name", "subscription_ended"}


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


def _login(email, pw=PW):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:400]}"
    return r.json()


@pytest.fixture(scope="module")
def w():
    """boss: super admin; admin: Admin / CEO; noffice: Admin / CEO without Finance's subscriptions; salem: Admin / CEO of one location;
    lead, money: a PM and somebody from Finance who were given the Password Manager; ceo: the CEO of that location."""
    boss = _login("admin@dotindot.in")
    salem = _ok(requests.post(f"{API}/locations/branches", headers=boss, json={"name": f"T412 Salem {TAG}", "city": "Salem", "country": "India"}))
    people, ids = {"boss": boss}, []
    for key, role in (("admin", "admin"), ("noffice", "admin"), ("salem", "admin"), ("lead", "pm"), ("money", "finance"), ("ceo", "pm")):
        email = f"t412-{key}-{TAG}@dotindot.in"
        u = _ok(requests.post(f"{API}/users", headers=boss, json={"name": f"T412 {key} {TAG}", "email": email, "password": PW, "role": role}))
        ids.append(u["id"])
        given = {"noffice": {"finance.subscriptions": False}, "admin": {}, "salem": {}}.get(key, {"password_manager": True, "password_manager.reveal": True})
        if given:
            _ok(requests.put(f"{API}/access/users/{u['id']}/permissions", headers=boss, json={"overrides": given}))
        if key == "salem":
            _ok(requests.put(f"{API}/access/users/{u['id']}/branches", headers=boss, json={"assignments": [{"branch_id": salem["id"], "branch_role": "staff"}]}))
        if key == "ceo":
            _ok(requests.put(f"{API}/locations/branches/{salem['id']}", headers=boss, json={"manager_id": u["id"]}))
        people[key] = _login(email)
    made = {**people, "branch": salem["id"], "entries": [], "subs": []}
    yield made
    for e in made["entries"]:
        requests.delete(f"{API}/passwords/{e}", headers=boss)
    for s in made["subs"]:
        requests.delete(f"{API}/finance/subscriptions/{s}", headers=boss)
    requests.put(f"{API}/locations/branches/{salem['id']}", headers=boss, json={"manager_id": ""})
    for u in ids:
        requests.delete(f"{API}/records/users/{u}", headers=boss, params={"permanent": True})
    requests.delete(f"{API}/workspace/branches/{salem['id']}", headers=boss, params={"cascade": True, "permanent": True})


def add(w, name, who="boss", **kw):
    e = _ok(requests.post(f"{API}/passwords", headers=w[who], json={"name": f"T412 {name} {TAG}", "username": "team@dotindot.in", **kw}))
    w["entries"].append(e["id"])
    return e


def sub(w, name, **kw):
    s = _ok(requests.post(f"{API}/finance/subscriptions", headers=w["boss"], json={"name": f"T412 {name} {TAG}", "cost": 12000, "billing_cycle": "monthly", "next_renewal_date": day(12), **kw}))
    w["subs"].append(s["id"])
    return s


def rows(h, **params):
    return _ok(requests.get(f"{API}/passwords", headers=h, params=params))


def one(h, eid, **params):
    return next((e for e in rows(h, **params) if e["id"] == eid), None)


def change(h, eid, code=200, **body):
    return _ok(requests.put(f"{API}/passwords/{eid}", headers=h, json=body), code)


# ───────────────────────── the rules, without a server ─────────────────────────
@pytest.mark.parametrize("plan,level", [
    ("Pro", "premium"), ("Max", "premium"), ("Go", "premium"), ("Premium", "premium"), ("Pay as you go", "premium"), ("Custom Plan ", "premium"),
    ("Free", "free"), (" free plan", "free"), ("Basic (free)", "free"), ("Free trial", "premium"), ("Trial, free until June", "premium"),
    ("Ad-free", "premium"), ("Freelancer", "premium"), ("", ""), (None, ""), ("   ", "")])
def test_what_a_plans_name_means(plan, level):
    assert lp.level({"plan": plan}) == level


def test_premium_without_a_name():
    assert lp.level({"cost": 500}) == lp.level({"subscription_id": "s"}) == lp.level({"renewal_date": "2027-01-01"}) == "premium"
    assert lp.level({"plan": "", "cost": 0, "renewal_date": None, "subscription_id": None}) == ""
    assert lp.level({"plan": "Free", "cost": 500}) == "free"                                      # what somebody said counts


def test_the_next_renewal():
    today = date(2026, 12, 27)
    for first, cycle, want in (("2026-12-27", "monthly", "2026-12-27"), ("2027-03-01", "yearly", "2027-03-01"), ("2026-12-26", "monthly", "2027-01-26"),
                               ("2026-09-29", "yearly", "2027-09-29"), ("2024-02-29", "yearly", "2027-02-28"), ("2026-10-31", "monthly", "2026-12-31"),
                               ("2026-08-31", "quarterly", "2027-02-28"), ("2015-06-15", "quarterly", "2027-03-15")):
        assert lp.next_renewal(first, cycle, today) == want, (first, cycle)
    assert lp.next_renewal(None, "monthly", today) is None and lp.next_renewal("soon", "monthly", today) is None


def test_an_entry_from_before():
    """The cost was for a year, and there was no cycle."""
    t = lp.told({"name": "Figma", "plan": "Professional", "cost": 12000, "renewal_date": "2026-11-08", "currency": "INR", "subscription_id": None}, {}, date(2026, 12, 27))
    assert (t["level"], t["plan"], t["cost"], t["billing_cycle"], t["renews_on"]) == ("premium", "Professional", 12000, "yearly", "2027-11-08")
    bare = lp.told({"name": "Made by the welcome form"}, {}, date(2026, 12, 27))
    assert (bare["level"], bare["plan"], bare["cost"], bare["renews_on"]) == ("", "", 0, None)


def test_the_answer_leaves_the_plan_out_unless_it_is_given():
    e = {"id": "1", "name": "Claude", "plan": "Max", "cost": 1, "currency": "INR", "billing_cycle": "monthly", "renewal_date": "2027-01-01", "subscription_id": "s", "password_encrypted": "x"}
    assert routes_passwords._public(e) == {"id": "1", "name": "Claude", "has_password": True}
    assert not lp.seen_by({"role": "finance"}) and not lp.seen_by({"role": "pm", "ceo_of": ["b"]}) and not lp.seen_by({}) and lp.seen_by({"role": "admin"})


# ───────────────────────── who sees it ─────────────────────────
def test_admins_see_the_plan_and_nobody_else_does(w):
    plan = f"Max {TAG}"
    e = add(w, "Claude", plan=plan, cost=17000.5, billing_cycle="monthly", renewal_date=day(5), branch_id=w["branch"])
    assert (e["level"], e["plan"], e["cost"], e["renews_on"]) == ("premium", plan, 17000.5, day(5))
    for who in ("boss", "admin", "noffice", "salem"):
        x = one(w[who], e["id"])
        assert (x["level"], x["plan"], x["cost"], x["billing_cycle"], x["renews_on"]) == ("premium", plan, 17000.5, "monthly", day(5)), who
        assert "password_encrypted" not in x
        s = _ok(requests.get(f"{API}/passwords/summary", headers=w[who]))
        assert s["premium"] >= 1 and s["renewals_30d"] >= 1 and {"free", "no_plan"} <= set(s), who
        assert [n["sub"] for n in _ok(requests.get(f"{API}/notifications", headers=w[who]))["items"] if n["title"] == f"Subscription renews soon: {e['name']}"] == [f"{plan} · Renews {day(5)}"], who
    for who in ("lead", "money", "ceo"):
        h = w[who]
        every = rows(h)
        assert e["id"] in [x["id"] for x in every], who                                           # they see the login itself
        assert not any(SECRETS & set(x) for x in every), who
        assert plan not in json.dumps(every) and "17000.5" not in json.dumps(every)
        assert not {"premium", "free", "no_plan", "renewals_30d"} & set(_ok(requests.get(f"{API}/passwords/summary", headers=h))), who
        for want in ("premium", "free", "none", "renewing", "x"):
            assert requests.get(f"{API}/passwords", headers=h, params={"plan": want}).status_code == 403, who
        assert requests.get(f"{API}/passwords/plan-options", headers=h).status_code == 403, who
        assert rows(h, search=plan) == [], who                                                    # searching doesn't tell either
        assert not any("renews soon" in n["title"] and TAG in n["title"] for n in _ok(requests.get(f"{API}/notifications", headers=h))["items"]), who
    assert [x["id"] for x in rows(w["admin"], search=plan)] == [e["id"]]


def test_saving_by_anybody_else_leaves_the_plan_alone(w):
    e = add(w, "Canva", plan="Pro", cost=6000, billing_cycle="yearly", renewal_date=day(90))
    before = one(w["boss"], e["id"])
    # what the form sent before v4.12: every field, with nothing in those they can't see any more
    change(w["lead"], e["id"], notes="Brand kit", plan="", cost=0, billing_cycle="monthly", renewal_date=None, currency="USD", subscription_id="nope")
    after = one(w["boss"], e["id"])
    assert after["notes"] == "Brand kit" and {k: after[k] for k in SECRETS} == {k: before[k] for k in SECRETS}
    change(w["money"], e["id"], plan="Free")
    assert one(w["boss"], e["id"])["plan"] == "Pro"
    mine = add(w, "Gamma", who="lead", plan="Enterprise", cost=99, renewal_date=day(3))
    assert not SECRETS & set(mine)
    x = one(w["boss"], mine["id"])
    assert (x["level"], x["plan"], x["cost"], x["renews_on"]) == ("", "", 0, None)


def test_set_and_take_off(w):
    e = add(w, "ChatGPT")
    assert e["level"] == "" and one(w["admin"], e["id"], plan="none") and not one(w["admin"], e["id"], plan="premium")
    change(w["admin"], e["id"], plan="  Go ")
    assert (one(w["admin"], e["id"], plan="premium"))["plan"] == "Go"
    change(w["admin"], e["id"], plan="Free")
    x = one(w["admin"], e["id"], plan="free")
    assert x["level"] == "free" and not one(w["admin"], e["id"], plan="premium")
    change(w["admin"], e["id"], plan=None)                                                        # emptied
    assert one(w["admin"], e["id"], plan="none")["plan"] == ""
    change(w["admin"], e["id"], plan="x" * 300)
    assert len(one(w["admin"], e["id"])["plan"]) == 80


def test_going_free_and_back_keeps_the_cost(w):
    e = add(w, "Notion", plan="Plus", cost=900, billing_cycle="monthly", renewal_date=day(4))
    change(w["admin"], e["id"], plan="Free")
    x = one(w["admin"], e["id"])
    assert x["level"] == "free" and x["renews_on"] is None
    assert not any(e["name"] in n["title"] for n in _ok(requests.get(f"{API}/notifications", headers=w["admin"]))["items"])
    change(w["admin"], e["id"], plan="Plus")
    x = one(w["admin"], e["id"])
    assert (x["cost"], x["renews_on"]) == (900, day(4))


# ───────────────────────── Finance → Subscriptions ─────────────────────────
def test_cost_and_renewal_come_from_finance(w):
    s = sub(w, "Claude in Finance")
    e = add(w, "Claude Team", plan="Team", cost=1, billing_cycle="yearly", renewal_date=day(3))
    change(w["admin"], e["id"], subscription_id=s["id"], cost=1, renewal_date=day(3))
    x = one(w["admin"], e["id"], plan="renewing")
    assert (x["cost"], x["billing_cycle"], x["renews_on"], x["subscription_name"], x["subscription_ended"]) == (12000, "monthly", day(12), s["name"], False)
    assert x["renewal_date"] is None                                                              # kept in one place only
    assert not any(e["name"] in n["title"] for n in _ok(requests.get(f"{API}/notifications", headers=w["admin"]))["items"])    # Finance reminds about it
    # somebody changes the price there
    _ok(requests.put(f"{API}/finance/subscriptions/{s['id']}", headers=w["boss"], json={"cost": 13500}))
    assert one(w["admin"], e["id"])["cost"] == 13500
    # an admin who doesn't see Finance: the plan, not the price; and changing the plan leaves the link alone
    for who, now, to in (("noffice", "Team", "Business"), ("salem", "Business", "Enterprise")):
        y = one(w[who], e["id"])
        assert (y["plan"], y["level"], y["cost"], y["renews_on"], y["subscription_name"]) == (now, "premium", None, None, None), who
        assert _ok(requests.get(f"{API}/passwords/plan-options", headers=w[who]))["subscriptions"] is None
        change(w[who], e["id"], plan=to, subscription_id=s["id"])                                # the link sent back as it was
        change(w[who], e["id"], 403, subscription_id=None)
    assert (one(w["boss"], e["id"])["plan"], one(w["boss"], e["id"])["subscription_id"]) == ("Enterprise", s["id"])
    # cancelled there: it says so, and there is no renewal
    _ok(requests.put(f"{API}/finance/subscriptions/{s['id']}", headers=w["boss"], json={"status": "cancelled"}))
    x = one(w["admin"], e["id"])
    assert x["subscription_ended"] is True and x["renews_on"] is None and x["subscription_name"] == s["name"]
    # deleted there: the login stays, with its plan. Put back: linked again
    _ok(requests.delete(f"{API}/finance/subscriptions/{s['id']}", headers=w["boss"]))
    x = one(w["admin"], e["id"])
    assert (x["plan"], x["subscription_id"], x["subscription_name"], x["cost"]) == ("Enterprise", None, None, 0)
    snap = next(b for b in _ok(requests.get(f"{API}/workspace/recycle-bin", headers=w["boss"])) if b["record_id"] == s["id"])
    _ok(requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=w["boss"]))
    assert one(w["admin"], e["id"])["subscription_id"] == s["id"]


def test_what_the_form_offers(w):
    on, off = sub(w, "Adobe"), sub(w, "Helium", status="cancelled")
    add(w, "Adobe CC", plan=f"All  Apps {TAG}")
    d = _ok(requests.get(f"{API}/passwords/plan-options", headers=w["admin"]))
    ids = {x["id"]: x for x in d["subscriptions"]}
    assert on["id"] in ids and off["id"] not in ids
    assert {k: ids[on["id"]][k] for k in ("cost", "billing_cycle", "renews_on")} == {"cost": 12000, "billing_cycle": "monthly", "renews_on": day(12)}
    assert f"All Apps {TAG}" in d["names"] and "" not in d["names"]
    names = [n.lower() for n in d["names"]]
    assert len(names) == len(set(names))


def test_what_is_refused(w):
    e = add(w, "Figma")
    for body, code in (({"cost": -1}, 422), ({"cost": 1e11}, 422), ({"billing_cycle": "weekly"}, 422), ({"renewal_date": "soon"}, 400), ({"subscription_id": "nope"}, 404)):
        change(w["admin"], e["id"], code, **body)
    for body, code in (({"cost": -1}, 422), ({"renewal_date": "31/12/2026"}, 400), ({"subscription_id": "nope"}, 404)):
        _ok(requests.post(f"{API}/passwords", headers=w["admin"], json={"name": f"T412 bad {TAG}", "username": "x", **body}), code)
    assert requests.get(f"{API}/passwords", headers=w["admin"], params={"plan": "banana"}).status_code == 400
    assert not [x for x in rows(w["admin"], search=f"T412 bad {TAG}")]
    x = one(w["admin"], e["id"])
    assert (x["level"], x["cost"], x["renews_on"], x["subscription_id"]) == ("", 0, None, None)


def test_the_figures_and_the_lists_agree(w):
    for name, kw in (("A", {"plan": "Pro"}), ("B", {"plan": "Free"}), ("C", {}), ("D", {"plan": "Max", "renewal_date": day(20)}), ("E", {"plan": "Max", "renewal_date": day(45)})):
        add(w, f"count {name}", **kw)
    for who in ("boss", "admin", "salem"):
        s = _ok(requests.get(f"{API}/passwords/summary", headers=w[who]))
        got = {k: len(rows(w[who], plan=k)) for k in ("premium", "free", "none", "renewing")}
        assert got == {"premium": s["premium"], "free": s["free"], "none": s["no_plan"], "renewing": s["renewals_30d"]}, who
        assert s["premium"] + s["free"] + s["no_plan"] == s["total"] == len(rows(w[who])), who
    soon = [x["name"] for x in rows(w["boss"], plan="renewing", search=f"{TAG}")]
    assert f"T412 count D {TAG}" in soon and f"T412 count E {TAG}" not in soon
