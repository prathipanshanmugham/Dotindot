"""v4.8 — Stages and payments: the client's yes finishes a stage and makes its bill exactly once, extra work only starts (and only changes the
project) after a yes, what a stage carries survives every other form, and nobody can answer, see or change what isn't theirs."""
import json
import os
import threading
import uuid
from datetime import date, timedelta

import pytest
import requests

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


def _client(sa, name, email="", **kw):
    return _ok(requests.post(f"{API}/clients", headers=sa, json={"name": f"{name} {TAG} {uuid.uuid4().hex[:3]}", "city": "Erode", "state": "Tamil Nadu", "contacts": [{"name": "Kavin R", "email": email, "phone": ""}], **kw}))


def _project(sa, c, **kw):
    return _ok(requests.post(f"{API}/projects", headers=sa, json={"client_id": c["id"], "name": f"Shop ERP {TAG}", "service": "software", "budget": 50000, "start_date": day(-3), "end_date": day(60), **kw}))


PLAN = [{"title": "Advance to start", "amount": 20000, "needs_ok": False, "bill_now": True}, {"title": "Design approved", "amount": 15000, "details": "Home page and two inside pages", "due_date": day(10)},
        {"title": "Ready to go live", "amount": 15000, "due_date": day(50)}]


def _save(h, pid, stages, bills="draft", code=200):
    return _ok(requests.put(f"{API}/projects/{pid}/stages", headers=h, json={"stages": stages, "bills": bills}), code)


def _get(h, pid):
    return _ok(requests.get(f"{API}/projects/{pid}/stages", headers=h))


def _bill(sa, bid):
    return _ok(requests.get(f"{API}/billing/docs/{bid}", headers=sa))


def _token(d, i=None, extra=None):
    row = d["stages"][i]["approval"] if extra is None else next(x for x in d["extras"] if x["id"] == extra)
    return row["path"].split("/")[-1]


def _ask(sa, pid, sid, **kw):
    return _ok(requests.post(f"{API}/projects/{pid}/stages/{sid}/ask", headers=sa, json={"channels": [], **kw}))


def _answer(token, answer="yes", name="Kavin R", comment="", code=200):
    return _ok(requests.post(f"{API}/share/approval/{token}", json={"answer": answer, "name": name, "comment": comment}), code)


def _mail(sa, on=True):
    _ok(requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": on, "host": "127.0.0.1", "port": 8025, "security": "none", "username": "", "password": "",
                                                                          "from_name": "Dotindot Creative", "from_email": "accounts@dotindot.in", "reply_to": ""}))


@pytest.fixture()
def job(sa):
    c = _client(sa, "Stage Foods")
    p = _project(sa, c)
    return {"c": c, "p": p, "d": _save(sa, p["id"], PLAN)}


# ───────────── the plan ─────────────
def test_the_advance_is_billed_when_the_plan_is_saved(sa, job):
    d = job["d"]
    assert [s["amount"] for s in d["stages"]] == [20000, 15000, 15000] and d["planned"] == d["value"] == 50000 and d["bills"] == "draft"
    a = d["stages"][0]
    assert a["done"] and not a["needs_ok"] and a["bill"]["number"].startswith("INV/") and d["made"][0]["number"] == a["bill"]["number"]
    b = _bill(sa, a["bill"]["id"])
    assert b["subtotal"] == 20000 and b["status"] == "draft" and b["client_id"] == job["c"]["id"] and b["project_id"] == job["p"]["id"] and "Advance to start" in b["title"]
    assert [s["bill"] for s in d["stages"][1:]] == [None, None] and [s["state"] for s in d["stages"]] == ["done", "planned", "planned"]
    again = _save(sa, job["p"]["id"], [{**s, "bill_now": i == 0} for i, s in enumerate(d["stages"])])       # saved again with the same tick: still one bill
    assert again["stages"][0]["bill"]["id"] == a["bill"]["id"] and again["made"] == []


def test_what_is_billed_or_agreed_stays(sa, job):
    pid, s = job["p"]["id"], job["d"]["stages"]
    r = requests.put(f"{API}/projects/{pid}/stages", headers=sa, json={"stages": [{**s[0], "amount": 1}, *s[1:]]})
    assert r.status_code == 400 and "already billed" in r.json()["detail"]
    r = requests.put(f"{API}/projects/{pid}/stages", headers=sa, json={"stages": s[1:]})
    assert r.status_code == 400 and "can't be removed" in r.json()["detail"]
    _ask(sa, pid, s[1]["id"])
    r = requests.put(f"{API}/projects/{pid}/stages", headers=sa, json={"stages": [s[0], {**s[1], "amount": 9}, s[2]]})
    assert r.status_code == 400 and "waiting for the client" in r.json()["detail"]
    # the project's own form sends only names, dates and ticks: amounts, the question and the bill survive it
    p = _ok(requests.get(f"{API}/projects/{pid}", headers=sa))
    _ok(requests.put(f"{API}/projects/{pid}", headers=sa, json={"milestones": [{"id": m["id"], "title": m["title"], "due_date": day(5), "done": m["done"]} for m in p["milestones"]] + [{"title": "Training"}]}))
    d = _get(sa, pid)
    assert [x["amount"] for x in d["stages"]] == [20000, 15000, 15000, 0] and d["stages"][1]["state"] == "asked" and d["stages"][0]["bill"] and d["stages"][1]["due_date"] == day(5)
    r = requests.put(f"{API}/projects/{pid}", headers=sa, json={"milestones": []})
    assert r.status_code == 400 and "can't be removed" in r.json()["detail"]
    for m in d["stages"][:2]:
        assert requests.delete(f"{API}/records/projects/{pid}/items/milestones/{m['id']}", headers=sa).status_code == 400
    assert len(_get(sa, pid)["stages"]) == 4


@pytest.mark.parametrize("stage,why", [({"title": "x", "amount": -1}, None), ({"title": "x", "link": "javascript:alert(1)"}, "link"), ({"title": "x", "due_date": "soon"}, "2026-11-30"), ({"title": "x", "amount": 1e12}, None)])
def test_what_a_stage_may_hold(sa, stage, why):
    p = _project(sa, _client(sa, "Odd Foods"))
    r = requests.put(f"{API}/projects/{p['id']}/stages", headers=sa, json={"stages": [stage]})
    assert r.status_code in (400, 422) and (why is None or why in r.json()["detail"]), r.text


# ───────────── the client's yes ─────────────
def test_a_yes_on_the_link_finishes_the_stage_and_bills_it_once(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][1]["id"]
    d = _ask(sa, pid, sid, message="Please look at the colours", link="preview.example.com/shop")
    t = _token(d, 1)
    page = _ok(requests.get(f"{API}/share/approval/{t}"))
    assert page["title"] == "Design approved" and page["amount"] == 15000 and page["message"] == "Please look at the colours" and page["link"] == "https://preview.example.com/shop" and page["status"] == "asked"
    assert page["client"] == job["c"]["name"] and not ({"id", "project_id", "client_id", "ip"} & set(page))
    assert requests.post(f"{API}/share/approval/{t}", json={"answer": "yes", "name": ""}).status_code == 400
    out = []
    ts = [threading.Thread(target=lambda: out.append(requests.post(f"{API}/share/approval/{t}", json={"answer": "yes", "name": "Kavin R"}).status_code)) for _ in range(5)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert out == [200] * 5
    d = _get(sa, pid)
    s = d["stages"][1]
    assert s["state"] == "approved" and s["done"] and s["approval"]["name"] == "Kavin R" and s["approval"]["via"] == "link" and s["bill"]["status"] == "draft"
    made = [b for b in _ok(requests.get(f"{API}/billing/docs", headers=sa, params={"client_id": job["c"]["id"]})) if b.get("stage_id") == sid]
    assert len(made) == 1 and made[0]["subtotal"] == 15000
    page = _answer(t, "changes", comment="wait")                                                   # too late: the first answer counts
    assert page["status"] == "approved" and page["bill"] is None                                   # a draft isn't shown to the client
    _ok(requests.post(f"{API}/billing/docs/{s['bill']['id']}/status", headers=sa, json={"status": "sent"}))
    page = _ok(requests.get(f"{API}/share/approval/{t}"))
    assert page["bill"]["number"] == s["bill"]["number"] and _ok(requests.get(f"{API}/share/billing/{page['bill']['path'].split('/')[-1]}"))["doc"]["number"] == s["bill"]["number"]
    r = requests.patch(f"{API}/projects/{pid}/toggle", headers=sa, json={"kind": "milestone", "item_id": sid})
    assert r.status_code == 400 and "stays done" in r.json()["detail"]


def test_changes_wanted_then_yes(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][1]["id"]
    t = _token(_ask(sa, pid, sid), 1)
    assert requests.post(f"{API}/share/approval/{t}", json={"answer": "changes", "name": "Kavin R"}).status_code == 400          # say what
    assert requests.post(f"{API}/share/approval/{t}", json={"answer": "maybe", "name": "Kavin R"}).status_code == 400
    assert _answer(t, "changes", comment="Make the logo bigger")["status"] == "changes"
    s = _get(sa, pid)["stages"][1]
    assert s["state"] == "changes" and s["approval"]["comment"] == "Make the logo bigger" and not s["done"] and s["bill"] is None
    assert requests.post(f"{API}/share/approval/{t}", json={"answer": "yes", "name": "Kavin R"}).status_code == 400               # not asked again yet
    assert requests.post(f"{API}/projects/{pid}/stages/{sid}/bill", headers=sa).status_code == 400
    assert _token(_ask(sa, pid, sid, message="Bigger now"), 1) == t                                                              # the same link goes on working
    assert _answer(t)["status"] == "approved" and _get(sa, pid)["stages"][1]["bill"]


def test_the_bill_goes_to_the_client_by_itself(sa):
    _mail(sa, True)
    mail = f"stage.{TAG}@example.com"
    p = _project(sa, _client(sa, "Send Foods", email=mail))
    d = _save(sa, p["id"], [{"title": "Go live", "amount": 30000}], bills="send")
    d = _ok(requests.post(f"{API}/projects/{p['id']}/stages/{d['stages'][0]['id']}/ask", headers=sa, json={"message": "Ready"}))
    assert d["ask"]["sent"] and d["ask"]["to"] == [mail] and d["ask"]["wa_link"].startswith("https://wa.me/")
    got = [m for m in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if mail in json.dumps(m)]
    assert len(got) == 1 and "/app/approve/" in json.dumps(got[0])
    page = _answer(_token(d, 0))
    assert page["bill"]["status"] == "sent" and page["bill"]["total"] >= 30000
    assert len([m for m in requests.get(f"{STUB}/_inbox", params={"kind": "email"}).json() if mail in json.dumps(m)]) == 2
    _mail(sa, False)


def test_a_yes_by_phone_is_written_down(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][2]["id"]
    d = _ok(requests.post(f"{API}/projects/{pid}/stages/{sid}/approve", headers=sa, json={"name": "Kavin R", "comment": "On the phone"}))
    s = d["stages"][2]
    assert s["state"] == "approved" and s["approval"]["via"] == "team" and s["bill"] and d["made"][0]["number"] == s["bill"]["number"]
    r = requests.post(f"{API}/projects/{pid}/stages/{sid}/reopen", headers=sa)
    assert r.status_code == 400 and "Cancel its bill" in r.json()["detail"]
    _ok(requests.post(f"{API}/billing/docs/{s['bill']['id']}/status", headers=sa, json={"status": "cancelled"}))
    s = _ok(requests.post(f"{API}/projects/{pid}/stages/{sid}/reopen", headers=sa))["stages"][2]
    assert s["state"] == "planned" and not s["done"] and s["bill"] is None
    # the client's own yes can't be taken back by us
    t = _token(_ask(sa, pid, sid), 2)
    _answer(t)
    bill = _get(sa, pid)["stages"][2]["bill"]["id"]
    _ok(requests.post(f"{API}/billing/docs/{bill}/status", headers=sa, json={"status": "cancelled"}))
    assert "themselves" in requests.post(f"{API}/projects/{pid}/stages/{sid}/reopen", headers=sa).json()["detail"]
    d = _ok(requests.post(f"{API}/projects/{pid}/stages/{sid}/bill", headers=sa))                   # its cancelled bill can be made again
    assert d["stages"][2]["bill"]["id"] != bill and requests.post(f"{API}/projects/{pid}/stages/{sid}/bill", headers=sa).status_code == 400


def test_a_question_can_be_taken_back(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][1]["id"]
    t = _token(_ask(sa, pid, sid), 1)
    s = _ok(requests.post(f"{API}/projects/{pid}/stages/{sid}/withdraw", headers=sa))["stages"][1]
    assert s["state"] == "planned"
    assert requests.post(f"{API}/share/approval/{t}", json={"answer": "yes", "name": "Kavin R"}).status_code == 400
    assert requests.post(f"{API}/projects/{pid}/stages/{sid}/withdraw", headers=sa).status_code == 400
    assert requests.get(f"{API}/share/approval/not-a-real-token-at-all").status_code == 404 and requests.get(f"{API}/share/approval/x").status_code == 404


def test_a_yes_counts_even_when_the_bill_cant_be_made(sa):
    c = _client(sa, "Broken Foods")
    p = _project(sa, c)
    d = _save(sa, p["id"], [{"title": "Design", "amount": 5000}])
    _ok(requests.put(f"{API}/workspace/clients/{c['id']}", headers=sa, json={"billing": {"company": "Broken Foods", "gstin": "NOT-A-GSTIN"}}))
    t = _token(_ask(sa, p["id"], d["stages"][0]["id"]), 0)
    assert _answer(t)["status"] == "approved"
    s = _get(sa, p["id"])["stages"][0]
    assert s["state"] == "approved" and s["bill"] is None and "GSTIN" in s["problem"]
    _ok(requests.put(f"{API}/workspace/clients/{c['id']}", headers=sa, json={"billing": {"company": "Broken Foods"}}))
    s = _ok(requests.post(f"{API}/projects/{p['id']}/stages/{s['id']}/bill", headers=sa))["stages"][0]
    assert s["bill"] and s["problem"] == ""


# ───────────── extra work ─────────────
def _extra(sa, pid, **kw):
    d = _ok(requests.post(f"{API}/projects/{pid}/extras", headers=sa, json={"title": "Tamil version", "details": "All pages", "price": 12000, "days": 7, **kw}))
    return d["extra_id"]


def test_an_extra_starts_only_after_a_yes(sa, job):
    pid = job["p"]["id"]
    eid = _extra(sa, pid)
    x = next(x for x in _get(sa, pid)["extras"] if x["id"] == eid)
    assert x["status"] == "draft" and x["path"] is None and _ok(requests.get(f"{API}/projects/{pid}", headers=sa))["budget"] == 50000
    d = _ok(requests.post(f"{API}/projects/{pid}/extras/{eid}/ask", headers=sa, json={"channels": []}))
    t = _token(d, extra=eid)
    page = _ok(requests.get(f"{API}/share/approval/{t}"))
    assert page["kind"] == "extra" and page["amount"] == 12000 and page["days"] == 7
    assert requests.put(f"{API}/projects/{pid}/extras/{eid}", headers=sa, json={"title": "Tamil version", "price": 1}).status_code == 400         # not while the client looks at it
    out = []
    ts = [threading.Thread(target=lambda: out.append(requests.post(f"{API}/share/approval/{t}", json={"answer": "yes", "name": "Kavin R"}).status_code)) for _ in range(4)]
    [y.start() for y in ts]
    [y.join() for y in ts]
    assert out == [200] * 4
    p, d = _ok(requests.get(f"{API}/projects/{pid}", headers=sa)), _get(sa, pid)
    assert p["budget"] == 62000 and p["end_date"] == day(67) and [s["title"] for s in d["stages"]].count("Tamil version") == 1
    s = d["stages"][-1]
    assert s["amount"] == 12000 and s["extra"] and s["needs_ok"] and s["bill"] is None and s["due_date"] == day(67) and d["planned"] == d["value"]
    assert requests.delete(f"{API}/projects/{pid}/extras/{eid}", headers=sa).status_code == 400


def test_an_extra_billed_with_the_yes_and_one_declined(sa, job):
    pid = job["p"]["id"]
    eid = _extra(sa, pid, bill_when="yes", days=0, title="Extra page", price=4000)
    d = _ok(requests.post(f"{API}/projects/{pid}/extras/{eid}/ask", headers=sa, json={"channels": []}))
    _answer(_token(d, extra=eid))
    s = _get(sa, pid)["stages"][-1]
    assert s["title"] == "Extra page" and s["bill"] and _bill(sa, s["bill"]["id"])["subtotal"] == 4000 and _ok(requests.get(f"{API}/projects/{pid}", headers=sa))["end_date"] == day(60)
    no = _extra(sa, pid, title="Mobile app", price=90000)
    d = _ok(requests.post(f"{API}/projects/{pid}/extras/{no}/ask", headers=sa, json={"channels": []}))
    assert _answer(_token(d, extra=no), "no", comment="Later")["status"] == "declined"
    x = next(x for x in _get(sa, pid)["extras"] if x["id"] == no)
    assert x["comment"] == "Later" and _ok(requests.get(f"{API}/projects/{pid}", headers=sa))["budget"] == 54000
    d = _ok(requests.put(f"{API}/projects/{pid}/extras/{no}", headers=sa, json={"title": "Mobile app", "price": 60000}))          # a better price, asked again
    assert next(x for x in d["extras"] if x["id"] == no)["status"] == "draft"
    d = _ok(requests.post(f"{API}/projects/{pid}/extras/{no}/answer", headers=sa, json={"yes": True, "name": "Kavin R"}))         # yes on the phone
    assert next(x for x in d["extras"] if x["id"] == no)["status"] == "approved" and _ok(requests.get(f"{API}/projects/{pid}", headers=sa))["budget"] == 114000


# ───────────── in the client's login ─────────────
def _portal(sa, c, who="Kavin R"):
    mail = f"portal.{uuid.uuid4().hex[:8]}@example.com"
    _ok(requests.post(f"{API}/clients/{c['id']}/portal-users", headers=sa, json={"name": who, "email": mail, "password": "Client@2026"}))
    return {"Authorization": f"Bearer {_ok(requests.post(f'{API}/portal/login', json={'email': mail, 'password': 'Client@2026'}))['access_token']}", "Content-Type": "application/json"}


def test_steps_from_before_keep_their_tick(sa):
    """A step can come without an id (made through the API, or long ago): it gets one, and what is done stays done when amounts are added."""
    p = _project(sa, _client(sa, "Older Foods"), milestones=[{"id": "", "title": "Design", "done": True}, {"id": "", "title": "Go live"}], deliverables=[{"id": "", "item": "Home page"}])
    ids = [m["id"] for m in p["milestones"]]
    assert all(ids) and len(set(ids)) == 2 and p["deliverables"][0]["id"]
    d = _save(sa, p["id"], [{"id": s["id"], "title": s["title"], "amount": 25000, "needs_ok": s["title"] == "Go live"} for s in _get(sa, p["id"])["stages"]])
    assert [(s["title"], s["done"], s["amount"]) for s in d["stages"]] == [("Design", True, 25000), ("Go live", False, 25000)]


def _dot_says(sa, client_id, question):
    """Dot's answer for this client. While another test file has an AI connected, the stand-in for the AI answers: then what it was told about the client."""
    ask = f"{question} ({uuid.uuid4().hex[:6]})"
    r = _ok(requests.post(f"{API}/client-assistant/try", headers=sa, json={"client_id": client_id, "text": ask}))
    if r["mode"] != "ai":
        return r["answer"]["text"]
    sent = requests.get(f"{STUB}/_inbox", params={"kind": "assistant"}).json()
    return next(json.dumps(x["body"], ensure_ascii=False) for x in reversed(sent) if ask in str(x["body"]["messages"][-1]["content"]))


def test_in_the_client_login(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][1]["id"]
    h, other = _portal(sa, job["c"]), _portal(sa, _client(sa, "Other Foods"))
    assert _ok(requests.get(f"{API}/portal/approvals", headers=h))["waiting"] == []
    _ask(sa, pid, sid, message="Have a look")
    got = _ok(requests.get(f"{API}/portal/approvals", headers=h))
    assert [w["title"] for w in got["waiting"]] == ["Design approved"] and pid in [p["id"] for p in got["projects"]]
    assert _ok(requests.get(f"{API}/portal/approvals", headers=other)) == {"waiting": [], "requested": [], "projects": [], "gst": got["gst"]}
    t = got["waiting"][0]["token"]
    assert requests.post(f"{API}/portal/approvals/{t}", headers=other, json={"answer": "yes"}).status_code == 404
    _ok(requests.post(f"{API}/portal/assistant/messages", headers=h, json={"text": "How is my project going?"}))
    assert "Design approved" in _dot_says(sa, job["c"]["id"], "How is my project going?")
    assert _ok(requests.post(f"{API}/portal/approvals/{t}", headers=h, json={"answer": "yes"}))["name"] == "Kavin R"
    assert _get(sa, pid)["stages"][1]["approval"]["via"] == "portal" and _ok(requests.get(f"{API}/portal/approvals", headers=h))["waiting"] == []
    # they can ask for something extra; it gets a price before anything starts
    assert requests.post(f"{API}/portal/extras", headers=other, json={"project_id": pid, "title": "A free thing"}).status_code == 404
    _ok(requests.post(f"{API}/portal/extras", headers=h, json={"project_id": pid, "title": "Add a blog", "details": "Like the one we saw"}))
    x = _get(sa, pid)["extras"][0]
    assert x["status"] == "requested" and x["from_client"] and x["requested_by"] == "Kavin R"
    _ok(requests.put(f"{API}/projects/{pid}/extras/{x['id']}", headers=sa, json={"title": "Add a blog", "details": "Like the one we saw", "price": 8000, "days": 3}))
    _ok(requests.post(f"{API}/projects/{pid}/extras/{x['id']}/ask", headers=sa, json={"channels": []}))
    w = _ok(requests.get(f"{API}/portal/approvals", headers=h))["waiting"][0]
    assert w["kind"] == "extra" and w["amount"] == 8000 and _ok(requests.post(f"{API}/portal/approvals/{w['token']}", headers=h, json={"answer": "yes"}))["status"] == "approved"


# ───────────── who may ─────────────
def _person(sa, role, branches=None):
    mail = f"{role}.{uuid.uuid4().hex[:6]}@example.com"
    u = _ok(requests.post(f"{API}/users", headers=sa, json={"name": f"{role.title()} {uuid.uuid4().hex[:4]}", "email": mail, "password": PW, "role": role}))
    if branches:
        _ok(requests.put(f"{API}/access/users/{u['id']}/branches", headers=sa, json={"assignments": [{"branch_id": b, "branch_role": "manager"} for b in branches]}))
    return _login(mail), u


def test_the_private_link_stays_with_those_who_may_ask(sa, job):
    pid, sid = job["p"]["id"], job["d"]["stages"][1]["id"]
    t = _token(_ask(sa, pid, sid), 1)
    emp, u = _person(sa, "employee")
    _ok(requests.put(f"{API}/projects/{pid}", headers=sa, json={"team_member_ids": [u["id"]]}))
    d = _get(emp, pid)
    assert d["money"] is False and not d["can_edit"] and [s["title"] for s in d["stages"]] == [s["title"] for s in job["d"]["stages"]]
    everything = json.dumps([d, _ok(requests.get(f"{API}/projects/{pid}", headers=emp)), _ok(requests.get(f"{API}/projects", headers=emp)), _ok(requests.get(f"{API}/projects/{pid}", headers=sa)), _ok(requests.get(f"{API}/projects", headers=sa))])
    assert t not in everything and "INV/" not in json.dumps(d)
    assert requests.put(f"{API}/projects/{pid}/stages", headers=emp, json={"stages": []}).status_code == 403
    for call in ("ask", "approve", "withdraw", "reopen", "bill"):
        assert requests.post(f"{API}/projects/{pid}/stages/{sid}/{call}", headers=emp, json={"name": "Me"}).status_code == 403, call
    stranger, _ = _person(sa, "employee")
    assert requests.get(f"{API}/projects/{pid}/stages", headers=stranger).status_code == 403


def test_another_location_and_people_without_billing(sa):
    b = [_ok(requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"{n} {uuid.uuid4().hex[:4]}", "city": "Salem", "state": "Tamil Nadu", "status": "active"}))["id"] for n in ("Here", "There")]
    p = _project(sa, _client(sa, "There Foods", branch_id=b[1]))
    here, _ = _person(sa, "pm", [b[0]])
    assert requests.get(f"{API}/projects/{p['id']}/stages", headers=here).status_code == 403 and requests.put(f"{API}/projects/{p['id']}/stages", headers=here, json={"stages": [{"title": "x"}]}).status_code == 403
    pm, _ = _person(sa, "pm", [b[1]])
    r = requests.put(f"{API}/projects/{p['id']}/stages", headers=pm, json={"stages": [{"title": "Advance", "amount": 100, "bill_now": True}]})
    assert r.status_code == 403 and "Billing" in r.json()["detail"]
    d = _save(pm, p["id"], [{"title": "Design", "amount": 100}])
    assert requests.post(f"{API}/projects/{p['id']}/stages/{d['stages'][0]['id']}/bill", headers=pm).status_code == 403
    assert _answer(_token(_ask(pm, p["id"], d["stages"][0]["id"]), 0))["status"] == "approved" and _get(sa, p["id"])["stages"][0]["bill"]       # the client's yes still makes the bill
    inside = _ok(requests.post(f"{API}/projects", headers=sa, json={"kind": "internal", "name": f"Our site {TAG}"}))
    assert requests.put(f"{API}/projects/{inside['id']}/stages", headers=sa, json={"stages": [{"title": "x"}]}).status_code == 400
    assert requests.get(f"{API}/projects/{p['id']}/stages").status_code == 401


def test_a_deleted_project_takes_its_questions_with_it(sa):
    c = _client(sa, "Gone Foods")
    p = _project(sa, c)
    eid = _extra(sa, p["id"])
    t = _token(_ok(requests.post(f"{API}/projects/{p['id']}/extras/{eid}/ask", headers=sa, json={"channels": []})), extra=eid)
    _ok(requests.delete(f"{API}/records/projects/{p['id']}", headers=sa))
    assert requests.get(f"{API}/share/approval/{t}").status_code == 404


def test_not_for_a_connected_ai():
    os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
    os.environ.setdefault("DB_NAME", "unused")
    os.environ.setdefault("JWT_SECRET", "test-only")
    from cryptography.fernet import Fernet
    os.environ.setdefault("CRED_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from ai_connector import refusal
    full = {"access": "full", "manage_access": True, "read_secrets": True}
    for path in ("/api/projects/p1/stages/s1/ask", "/api/projects/p1/stages/s1/approve", "/api/projects/p1/extras/e1/answer", "/api/billing/docs/d1/send"):
        assert refusal(path, "POST", full), path
    assert refusal("/api/projects/p1/stages", "PUT", full) is None and refusal("/api/projects/p1/stages", "GET", full) is None
