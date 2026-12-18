"""v4.0 — seeing a saved password needs a CEO's approval, and each approval opens it once.
Approvers: super admins, the Admin / CEO role, and the Location CEO of the entry's location — never the person asking.
Super admins and Admin / CEOs open passwords directly; the asker here is a PM who was given the vault.
Self-contained: makes its own locations, logins and vault entries (names tagged) and removes them."""
import os
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
SECRET = f"Vault-{TAG}-S3cret!"


def _login(email, password=PASSWORD):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def world(sa):
    made = {"branches": [], "users": [], "entries": []}
    erode = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T40 Erode {TAG}", "city": "Erode", "country": "India"}).json()
    salem = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T40 Salem {TAG}", "city": "Salem", "country": "India"}).json()
    made["branches"] += [erode["id"], salem["id"]]
    people = {}
    for key, role in (("asker", "pm"), ("admin2", "admin"), ("ceo", "pm"), ("othceo", "pm"), ("plainpm", "pm"), ("scoped", "admin")):
        email = f"t40-{key}-{TAG}@dotindot.in"
        u = requests.post(f"{API}/users", headers=sa, json={"name": f"T40 {key} {TAG}", "email": email, "password": PASSWORD, "role": role}).json()
        made["users"].append(u["id"])
        people[key] = {"id": u["id"], "email": email}
    # the asker is a PM who was given the vault and "show passwords" — so they ask a CEO each time
    requests.put(f"{API}/access/users/{people['asker']['id']}/permissions", headers=sa,
                 json={"overrides": {"password_manager": True, "password_manager.reveal": True}})
    requests.put(f"{API}/locations/branches/{erode['id']}", headers=sa, json={"manager_id": people["ceo"]["id"]})
    requests.put(f"{API}/locations/branches/{salem['id']}", headers=sa, json={"manager_id": people["othceo"]["id"]})
    # "scoped" may only see Salem
    requests.put(f"{API}/access/users/{people['scoped']['id']}/branches", headers=sa,
                 json={"assignments": [{"branch_id": salem["id"], "branch_role": "staff"}]})
    for name, branch in ((f"T40 Figma {TAG}", erode["id"]), (f"T40 Canva {TAG}", erode["id"])):
        e = requests.post(f"{API}/passwords", headers=sa, json={"name": name, "username": "team@dotindot.in", "password": SECRET, "branch_id": branch}).json()
        made["entries"].append(e["id"])
    for p in people.values():
        p["h"] = _login(p["email"])
    made.update({"erode": erode, "salem": salem, **people})
    yield made
    for e in made["entries"]:
        requests.delete(f"{API}/passwords/{e}", headers=sa)
    for b in made["branches"]:
        requests.put(f"{API}/locations/branches/{b}", headers=sa, json={"manager_id": ""})
    for u in made["users"]:
        requests.delete(f"{API}/records/users/{u}", headers=sa, params={"permanent": True})
    for b in made["branches"]:
        requests.delete(f"{API}/workspace/branches/{b}", headers=sa, params={"cascade": True, "permanent": True})


def _reveal(h, entry, rid=None, mode="reveal", pw=PASSWORD):
    body = {"login_password": pw, **({"request_id": rid} if rid else {})}
    return requests.post(f"{API}/passwords/{entry}/{mode}", headers=h, json=body)


def test_no_approval_no_password(world):
    r = _reveal(world["asker"]["h"], world["entries"][0])
    assert r.status_code == 403 and "approve" in r.json()["detail"].lower()


def test_ask_approve_view_once(world):
    asker, entry = world["asker"]["h"], world["entries"][0]
    r1 = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={"reason": "Fixing the brand kit"}).json()
    assert r1["status"] == "pending" and r1["reason"] == "Fixing the brand kit"
    r2 = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={}).json()
    assert r2["id"] == r1["id"]                                                         # asking twice doesn't pile up
    row = next(e for e in requests.get(f"{API}/passwords", headers=asker).json() if e["id"] == entry)
    assert row["my_request"]["status"] == "pending" and "password" not in row and "password_encrypted" not in row
    # the asker can't approve themselves; a CEO of another location can't either; a plain PM isn't a CEO
    assert requests.post(f"{API}/password-requests/{r1['id']}/approve", headers=asker).status_code == 403
    assert requests.post(f"{API}/password-requests/{r1['id']}/approve", headers=world["othceo"]["h"]).status_code == 403
    assert requests.get(f"{API}/password-requests", headers=world["plainpm"]["h"]).status_code == 403
    # this location's CEO sees it and approves (without having the password manager module)
    ceo_view = requests.get(f"{API}/password-requests", headers=world["ceo"]["h"]).json()
    mine = next(x for x in ceo_view["requests"] if x["id"] == r1["id"])
    assert mine["can_decide"] is True and mine["branch_name"] == world["erode"]["name"] and ceo_view["waiting"] >= 1
    assert r1["id"] not in [x["id"] for x in requests.get(f"{API}/password-requests", headers=world["othceo"]["h"]).json()["requests"]]
    ok = requests.post(f"{API}/password-requests/{r1['id']}/approve", headers=world["ceo"]["h"], json={"note": "ok"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved" and ok.json()["expires_at"]
    assert requests.post(f"{API}/password-requests/{r1['id']}/decline", headers=sa_like(world)).status_code == 409   # already decided
    # a wrong login password doesn't use up the approval
    assert _reveal(asker, entry, pw="wrong-password").status_code == 403
    first = _reveal(asker, entry)
    assert first.status_code == 200 and first.json()["password"] == SECRET
    again = _reveal(asker, entry)
    assert again.status_code == 403                                                     # once means once
    assert _reveal(asker, entry, mode="copy").status_code == 403


def sa_like(world):
    return world["admin2"]["h"]


def test_copy_also_uses_the_approval(world, sa):
    asker, entry = world["asker"]["h"], world["entries"][1]
    rid = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={}).json()["id"]
    assert requests.post(f"{API}/password-requests/{rid}/approve", headers=world["admin2"]["h"]).status_code == 200   # an Admin / CEO approves
    assert _reveal(asker, entry, rid=rid, mode="copy").json()["password"] == SECRET
    assert _reveal(asker, entry).status_code == 403


def test_decline_and_cancel(world, sa):
    asker, entry = world["asker"]["h"], world["entries"][0]
    rid = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={}).json()["id"]
    d = requests.post(f"{API}/password-requests/{rid}/decline", headers=sa, json={"note": "Use the shared login instead"}).json()
    assert d["status"] == "declined" and d["decided_by_name"]
    assert _reveal(asker, entry).status_code == 403
    rid2 = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={}).json()["id"]
    assert rid2 != rid
    assert requests.post(f"{API}/password-requests/{rid2}/cancel", headers=asker).json()["ok"] is True
    mine = requests.get(f"{API}/password-requests", headers=asker, params={"view": "mine"}).json()["requests"]
    assert {x["id"]: x["status"] for x in mine}[rid2] == "cancelled"


def test_bell_tells_both_sides(world):
    asker, entry = world["asker"]["h"], world["entries"][1]
    rid = requests.post(f"{API}/passwords/{entry}/request", headers=asker, json={}).json()["id"]
    bell = requests.get(f"{API}/notifications", headers=world["ceo"]["h"]).json()
    items = bell if isinstance(bell, list) else bell.get("items", [])
    assert any("password request" in i["title"] and i["link"] == "/password-requests" for i in items)
    requests.post(f"{API}/password-requests/{rid}/approve", headers=world["ceo"]["h"])
    bell = requests.get(f"{API}/notifications", headers=asker).json()
    items = bell if isinstance(bell, list) else bell.get("items", [])
    assert any(i["title"].startswith("Approved: you can see") for i in items)


def test_super_admin_and_admin_ceo_open_directly(world, sa):
    entry = world["entries"][0]
    for h in (sa, world["admin2"]["h"]):                                                  # super admin, Admin / CEO
        assert _reveal(h, entry).json()["password"] == SECRET
        assert _reveal(h, entry).status_code == 200                                      # no approval needed, every time
        assert _reveal(h, entry, mode="copy").status_code == 200
        assert _reveal(h, entry, pw="wrong-password").status_code == 403                 # still their own login password
        assert requests.post(f"{API}/passwords/{entry}/request", headers=h, json={}).status_code == 400
        s = requests.get(f"{API}/passwords/summary", headers=h).json()
        assert s["direct_view"] is True and "to_approve" in s
    # a PM given the vault still asks
    assert requests.get(f"{API}/passwords/summary", headers=world["asker"]["h"]).json()["direct_view"] is False


def test_entries_follow_location_access(world):
    h = world["scoped"]["h"]                                                              # an Admin / CEO who may only see Salem
    ids = [e["id"] for e in requests.get(f"{API}/passwords", headers=h).json()]
    assert world["entries"][0] not in ids                                                 # an Erode entry
    assert _reveal(h, world["entries"][0]).status_code == 404                             # opening directly stays inside their locations
    assert requests.put(f"{API}/passwords/{world['entries'][0]}", headers=h, json={"notes": "x"}).status_code == 404


# ---- v4.0 stay signed in (phones and laptops keep their login for 30 days of use) ----
def test_stay_signed_in_refresh_and_logout(sa):
    email = f"t40-sess-{TAG}@dotindot.in"
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T40 sess {TAG}", "email": email, "password": PASSWORD, "role": "employee"}).json()
    try:
        r = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json()
        rt = r["refresh_token"]
        assert rt.startswith("dsr_") and r["access_token"]
        fresh = requests.post(f"{API}/auth/refresh", json={"refresh_token": rt})
        assert fresh.status_code == 200
        h = {"Authorization": f"Bearer {fresh.json()['access_token']}"}
        assert requests.get(f"{API}/auth/me", headers=h).json()["email"] == email
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": "dsr_not-a-real-one"}).status_code == 401
        # logging out on this device ends its session
        assert requests.post(f"{API}/auth/logout", headers=h, json={"refresh_token": rt}).status_code == 200
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": rt}).status_code == 401
        # a password reset by an admin signs every device out; deactivation too
        rt2 = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json()["refresh_token"]
        requests.put(f"{API}/users/{u['id']}", headers=sa, json={"password": "Another@2026x"})
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": rt2}).status_code == 401
        lr = requests.post(f"{API}/auth/login", json={"email": email, "password": "Another@2026x"}).json()
        requests.put(f"{API}/users/{u['id']}", headers=sa, json={"is_active": False})
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": lr["refresh_token"]}).status_code == 401
    finally:
        requests.delete(f"{API}/records/users/{u['id']}", headers=sa, params={"permanent": True})


def test_changing_your_password_keeps_this_device(sa):
    email = f"t40-chg-{TAG}@dotindot.in"
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T40 chg {TAG}", "email": email, "password": PASSWORD, "role": "employee"}).json()
    try:
        a = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json()
        b = requests.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json()   # a second device
        r = requests.post(f"{API}/auth/change-password", headers={"Authorization": f"Bearer {a['access_token']}"},
                          json={"current_password": PASSWORD, "new_password": "Changed@2026x"}).json()
        assert r["ok"] and r["refresh_token"]
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": b["refresh_token"]}).status_code == 401   # the other device
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": r["refresh_token"]}).status_code == 200   # this one
    finally:
        requests.delete(f"{API}/records/users/{u['id']}", headers=sa, params={"permanent": True})
