"""v4.8 — Nobody hears about, or finds in a list, what belongs to a location they don't cover: alerts about new leads and signed quotations, the list of
sent messages, and "Recent activity here" on the manager's dashboard."""
import base64
import os
import time
import uuid

import pytest
import requests

API = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/") + "/api"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]


def _ok(r, code=200):
    assert r.status_code == code, f"{r.status_code} {r.text[:500]}"
    return r.json()


def _login(email):
    return {"Authorization": f"Bearer {_ok(requests.post(f'{API}/auth/login', json={'email': email, 'password': PW}))['access_token']}"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def places(sa):
    return [_ok(requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"{n} {TAG}", "city": "Salem", "state": "Tamil Nadu", "status": "active"}))["id"] for n in ("Here", "There")]


def _person(sa, role, branch=None):
    mail = f"{role}.{uuid.uuid4().hex[:6]}@example.com"
    u = _ok(requests.post(f"{API}/users", headers=sa, json={"name": f"{role.title()} {uuid.uuid4().hex[:4]}", "email": mail, "password": PW, "role": role}))
    if branch:
        _ok(requests.put(f"{API}/access/users/{u['id']}/branches", headers=sa, json={"assignments": [{"branch_id": branch, "branch_role": "manager"}]}))
    return _login(mail), u


def _client(sa, name, branch):
    return _ok(requests.post(f"{API}/clients", headers=sa, json={"name": f"{name} {TAG}", "branch_id": branch, "contacts": [{"name": "Kavin R", "email": f"{name.lower()}@example.com"}]}))


def _doc(sa, c, kind="invoice"):
    d = _ok(requests.post(f"{API}/billing/docs", headers=sa, json={"type": kind, "client_id": c["id"], "title": f"For {c['name']}", "bill_to": {"name": "Kavin R", "company": c["name"], "email": c["contacts"][0]["email"], "state": "Tamil Nadu"},
                                                                   "items": [{"description": "Website", "qty": 1, "unit_price": 20000}]}))
    _ok(requests.post(f"{API}/billing/docs/{d['id']}/status", headers=sa, json={"status": "sent"}))
    return _ok(requests.get(f"{API}/billing/docs/{d['id']}", headers=sa))


def _bell(h, words):
    return [x for x in _ok(requests.get(f"{API}/notifications", headers=h))["items"] if words in f"{x['title']} {x.get('sub')}"]


def test_a_lead_without_a_location_is_for_people_who_see_everything(sa, places):
    limited, _ = _person(sa, "sales", places[0])
    free, _ = _person(sa, "sales")
    name = f"Meena {uuid.uuid4().hex[:5]}"
    lid = _ok(requests.post(f"{API}/intake/website", json={"name": name, "phone": "98765" + str(uuid.uuid4().int)[:5], "message": "Need a website"}))["id"]
    assert len(_bell(free, name)) == 1 and _bell(limited, name) == []
    assert requests.get(f"{API}/sales/leads/{lid}", headers=limited).status_code == 403 and requests.get(f"{API}/sales/leads/{lid}", headers=free).status_code == 200


def test_a_signed_quotation_is_told_where_its_client_belongs(sa, places):
    here, _ = _person(sa, "finance", places[0])
    there, _ = _person(sa, "finance", places[1])
    q = _doc(sa, _client(sa, "Signfoods", places[0]), "quotation")
    _ok(requests.post(f"{API}/share/billing/{q['share_url_path'].split('/')[-1]}/accept", json={"name": "Kavin R", "agree": True, "signature": "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + os.urandom(400)).decode()}))
    assert _bell(here, f"Quotation signed: {q['number']}") and _bell(there, q["number"]) == []


def test_the_list_of_sent_messages_stays_in_the_location(sa, places):
    h, _ = _person(sa, "admin", places[0])
    mine, other = _doc(sa, _client(sa, "Mailhere", places[0])), _doc(sa, _client(sa, "Mailthere", places[1]))
    for d in (mine, other):
        requests.post(f"{API}/billing/docs/{d['id']}/remind", headers=sa, json={"channels": ["email"]})
    for _ in range(20):
        all_ = {r.get("ref_id") for r in _ok(requests.get(f"{API}/messaging/log", headers=sa, params={"limit": 500}))}
        if {mine["id"], other["id"]} <= all_:
            break
        time.sleep(0.2)
    assert {mine["id"], other["id"]} <= all_
    seen = {r.get("ref_id") for r in _ok(requests.get(f"{API}/messaging/log", headers=h, params={"limit": 500}))}
    assert mine["id"] in seen and other["id"] not in seen


def test_activity_here_is_about_this_location(sa, places):
    h, _ = _person(sa, "admin", places[0])
    me = _ok(requests.get(f"{API}/auth/me", headers=sa))
    c1, c2 = _client(sa, "Workhere", places[0]), _client(sa, "Workthere", places[1])
    _ok(requests.post(f"{API}/projects", headers=sa, json={"client_id": c1["id"], "name": f"Here project {TAG}", "team_member_ids": [me["id"]], "status": "in_progress", "service": "web"}))
    far = _doc(sa, c2)
    _ok(requests.put(f"{API}/clients/{c2['id']}", headers=sa, json={"notes": "elsewhere"}))
    d = _ok(requests.get(f"{API}/dashboard/manager", headers=h))["activity"]
    assert d and not [a for a in d if a.get("entity_id") in (c2["id"], far["id"])]
