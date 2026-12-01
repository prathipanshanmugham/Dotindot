"""v3.9 — Tutorial progress: per-person lessons done and level checks, team view for HR / user managers.
Self-contained: makes its own logins (names tagged) and removes them."""
import os
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]


def _login(email, password=PASSWORD):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def people(sa):
    made = {}
    for key, role in (("learner", "employee"), ("other", "employee")):
        email = f"t39-{key}-{TAG}@dotindot.in"
        u = requests.post(f"{API}/users", headers=sa, json={"name": f"T39 {key} {TAG}", "email": email, "password": PASSWORD, "role": role}).json()
        made[key] = {"id": u["id"], "h": _login(email)}
    yield made
    for p in made.values():
        requests.delete(f"{API}/records/users/{p['id']}", headers=sa, params={"permanent": True})


def test_starts_empty_and_marks_lessons(people):
    h = people["learner"]["h"]
    assert requests.get(f"{API}/tutorial/progress", headers=h).json() == {"done": {}, "checks": {}, "updated_at": None}
    d = requests.put(f"{API}/tutorial/progress/welcome", headers=h, json={"done": True}).json()
    first = d["done"]["welcome"]
    d = requests.put(f"{API}/tutorial/progress/welcome", headers=h, json={"done": True}).json()
    assert d["done"]["welcome"] == first                                   # finishing twice keeps the first date
    requests.put(f"{API}/tutorial/progress/check-in", headers=h, json={"done": True})
    d = requests.put(f"{API}/tutorial/progress/check-in", headers=h, json={"done": False}).json()
    assert set(d["done"]) == {"welcome"}
    assert requests.get(f"{API}/tutorial/progress", headers=people["other"]["h"]).json()["done"] == {}   # progress is per person


def test_bad_ids_are_refused(people):
    h = people["learner"]["h"]
    for bad in ("Bad.Id", "a", "x" * 80, "$where"):
        assert requests.put(f"{API}/tutorial/progress/{bad}", headers=h, json={"done": True}).status_code == 404, bad
    assert requests.put(f"{API}/tutorial/checks/wizard", headers=h, json={"score": 1, "total": 2}).status_code == 404
    assert requests.put(f"{API}/tutorial/checks/beginner", headers=h, json={"score": 6, "total": 5}).status_code == 400
    assert requests.put(f"{API}/tutorial/checks/beginner", headers=h, json={"score": -1, "total": 5}).status_code == 422
    assert requests.get(f"{API}/tutorial/progress").status_code in (401, 403)               # signed-in only


def test_level_check_keeps_best_and_pass(people):
    h = people["learner"]["h"]
    d = requests.put(f"{API}/tutorial/checks/beginner", headers=h, json={"score": 3, "total": 5}).json()
    assert d["result"]["passed"] is False and d["checks"]["beginner"]["passed"] is False
    d = requests.put(f"{API}/tutorial/checks/beginner", headers=h, json={"score": 4, "total": 5}).json()
    assert d["result"]["passed"] is True                                     # 80% passes
    d = requests.put(f"{API}/tutorial/checks/beginner", headers=h, json={"score": 2, "total": 5}).json()
    c = d["checks"]["beginner"]
    assert c["best"] == 4 and c["total"] == 5 and c["last"] == 2 and c["attempts"] == 3
    assert c["passed"] is True and c["passed_at"]                            # a pass is never taken away
    assert "welcome" in d["done"]                                            # a check doesn't touch lessons


def test_team_view_for_managers_only(sa, people):
    assert requests.get(f"{API}/tutorial/team", headers=people["other"]["h"]).status_code == 403
    d = requests.get(f"{API}/tutorial/team", headers=sa).json()
    row = next(p for p in d["people"] if p["id"] == people["learner"]["id"])
    assert row["done"] == 1 and row["levels_passed"] == ["beginner"] and row["last_active"]
    assert d["levels"] == ["beginner", "intermediate", "advanced", "expert"]


def test_start_over_clears_only_mine(people):
    requests.put(f"{API}/tutorial/progress/welcome", headers=people["other"]["h"], json={"done": True})
    assert requests.delete(f"{API}/tutorial/progress", headers=people["learner"]["h"]).json() == {"done": {}, "checks": {}, "updated_at": None}
    assert requests.get(f"{API}/tutorial/progress", headers=people["other"]["h"]).json()["done"].keys() == {"welcome"}


def test_progress_goes_with_a_deleted_login(sa):
    email = f"t39-gone-{TAG}@dotindot.in"
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T39 gone {TAG}", "email": email, "password": PASSWORD, "role": "employee"}).json()
    requests.put(f"{API}/tutorial/progress/welcome", headers=_login(email), json={"done": True})
    assert requests.delete(f"{API}/records/users/{u['id']}", headers=sa, params={"permanent": True}).status_code == 200
    rows = requests.get(f"{API}/tutorial/team", headers=sa).json()["people"]
    assert u["id"] not in [r["id"] for r in rows]
