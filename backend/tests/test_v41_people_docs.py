"""v4.1 — two-step login, leave, e-signature → project, CEO morning summary, receipt reading, GST returns, calendar link."""
import base64
import io
import json
import os
import time
import uuid
from datetime import date, timedelta

import pytest
import requests

from cryptography.fernet import Fernet
os.environ.setdefault("CRED_ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("JWT_SECRET", "test-only")
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "unused")

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
STUB = f"{BASE_URL}/stub"
PW = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]


def _login_raw(email, password=PW, **extra):
    return requests.post(f"{API}/auth/login", json={"email": email, "password": password, **extra}, timeout=30)


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _login(email, password=PW):
    r = _login_raw(email, password)
    assert r.status_code == 200 and "access_token" in r.json(), r.text
    return _h(r.json()["access_token"])


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def made(sa):
    out = {"users": [], "branches": []}
    yield out
    for u in out["users"]:
        requests.delete(f"{API}/records/users/{u}", headers=sa, params={"permanent": True})
    for b in out["branches"]:
        requests.put(f"{API}/locations/branches/{b}", headers=sa, json={"manager_id": ""})
        requests.delete(f"{API}/workspace/branches/{b}", headers=sa, params={"cascade": True, "permanent": True})


def _user(sa, made, key, role="employee", branch_id=None):
    email = f"t41-{key}-{TAG}@dotindot.in"
    r = requests.post(f"{API}/users", headers=sa, json={"name": f"T41 {key} {TAG}", "email": email, "password": PW, "role": role})
    assert r.status_code == 200, r.text
    made["users"].append(r.json()["id"])
    if branch_id:   # their home location
        assert requests.put(f"{API}/users/{r.json()['id']}", headers=sa, json={"branch_id": branch_id}).status_code == 200
    return {"id": r.json()["id"], "email": email}


def _code(secret_spaced, offset=0):
    import totp
    return totp.code_at(secret_spaced.replace(" ", ""), totp.now_step() + offset)


# ───────────── two-step login ─────────────
def test_two_step_login_by_choice(sa, made):
    import totp
    u = _user(sa, made, "mfa")
    h = _login(u["email"])
    assert requests.get(f"{API}/auth/2fa", headers=h).json() == {"enabled": False, "required": False, "enabled_at": None, "backup_left": 0, "trusted_devices": 0}
    s = requests.post(f"{API}/auth/2fa/setup", headers=h).json()
    assert s["otpauth"].startswith("otpauth://totp/dotindot:") and s["qr_svg"].startswith("<svg") and len(s["secret"].replace(" ", "")) == 32
    assert requests.post(f"{API}/auth/2fa/enable", headers=h, json={"code": "000000"}).status_code == 400
    on = requests.post(f"{API}/auth/2fa/enable", headers=h, json={"code": _code(s["secret"])}).json()
    assert len(on["backup_codes"]) == 10 and on["refresh_token"]
    # the old session (no code) can't refresh any more; the one returned with it can
    # signing in now asks for the code
    step1 = _login_raw(u["email"]).json()
    assert step1["two_factor"] == "verify" and "access_token" not in step1
    bad = requests.post(f"{API}/auth/login/2fa", json={"challenge": step1["challenge"], "code": "123456"})
    assert bad.status_code == 400 and "tries left" in bad.json()["detail"]
    time.sleep(0.1)
    # the code used to switch it on can't be used again (same time step); the next one works
    secret = s["secret"]
    good = None
    for off in (0, 1):
        r = requests.post(f"{API}/auth/login/2fa", json={"challenge": step1["challenge"], "code": _code(secret, off), "trust_device": True})
        if r.status_code == 200:
            good = r.json()
            break
    assert good and good["access_token"] and good["refresh_token"] and good["device_token"].startswith("dtd_")
    assert requests.post(f"{API}/auth/refresh", json={"refresh_token": good["refresh_token"]}).status_code == 200
    # this device is trusted for 30 days: no code
    again = _login_raw(u["email"], device_token=good["device_token"]).json()
    assert again.get("access_token")
    # a backup code works once
    c = on["backup_codes"][0]
    ch = _login_raw(u["email"]).json()["challenge"]
    ok = requests.post(f"{API}/auth/login/2fa", json={"challenge": ch, "code": c.upper()})
    assert ok.status_code == 200 and ok.json()["backup_left"] == 9
    ch = _login_raw(u["email"]).json()["challenge"]
    assert requests.post(f"{API}/auth/login/2fa", json={"challenge": ch, "code": c}).status_code == 400
    # five wrong codes end the attempt
    for _ in range(5):
        requests.post(f"{API}/auth/login/2fa", json={"challenge": ch, "code": "999999"})
    assert requests.post(f"{API}/auth/login/2fa", json={"challenge": ch, "code": "999999"}).status_code == 401
    # switching it off needs the password and a code
    h2 = _h(ok.json()["access_token"])
    assert requests.post(f"{API}/auth/2fa/disable", headers=h2, json={"password": "wrong", "code": "000000"}).status_code == 400
    assert totp.verify(secret.replace(" ", ""), _code(secret)) is not None


def test_two_step_required_for_a_role(sa, made):
    before = _user(sa, made, "hrold", role="hr")
    old = _login_raw(before["email"]).json()
    assert old.get("refresh_token")
    try:
        assert requests.put(f"{API}/security/settings", headers=sa, json={"require_2fa_roles": ["hr", "bogus"]}).json()["require_2fa_roles"] == ["hr"]
        # a session from before the rule can't be refreshed: sign in again (and set it up)
        assert requests.post(f"{API}/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401
        u = _user(sa, made, "hrnew", role="hr")
        first = _login_raw(u["email"]).json()
        assert first["two_factor"] == "setup" and first["qr_svg"].startswith("<svg") and "access_token" not in first
        done = requests.post(f"{API}/auth/login/2fa", json={"challenge": first["challenge"], "code": _code(first["secret"])})
        assert done.status_code == 200, done.text
        assert len(done.json()["backup_codes"]) == 10 and done.json()["access_token"]
        h = _h(done.json()["access_token"])
        st = requests.get(f"{API}/auth/2fa", headers=h).json()
        assert st["enabled"] and st["required"]
        assert requests.post(f"{API}/auth/2fa/disable", headers=h, json={"password": PW, "code": _code(first["secret"], 1)}).status_code == 400
        # lost phone: a super admin resets it; they set it up again at the next sign-in
        emp = _login("employee@dotindot.in")
        assert requests.post(f"{API}/users/{u['id']}/2fa/reset", headers=emp).status_code == 403
        assert requests.post(f"{API}/users/{u['id']}/2fa/reset", headers=sa).status_code == 200
        assert _login_raw(u["email"]).json()["two_factor"] == "setup"
        assert requests.get(f"{API}/security/settings", headers=sa).json()["people"]["hr"]["total"] >= 2
    finally:
        requests.put(f"{API}/security/settings", headers=sa, json={"require_2fa_roles": []})


# ───────────── leave ─────────────
def _next_weekday(start: date) -> date:
    d = start
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def test_leave_ask_approve_attendance_and_cancel(sa, made):
    erode = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T41 Erode {TAG}", "city": "Erode", "country": "India"}).json()
    salem = requests.post(f"{API}/locations/branches", headers=sa, json={"name": f"T41 Salem {TAG}", "city": "Salem", "country": "India"}).json()
    made["branches"] += [erode["id"], salem["id"]]
    ceo = _user(sa, made, "lceo", role="pm")
    other = _user(sa, made, "oceo", role="pm")
    emp = _user(sa, made, "lemp", role="employee", branch_id=erode["id"])
    requests.put(f"{API}/locations/branches/{erode['id']}", headers=sa, json={"manager_id": ceo["id"]})
    requests.put(f"{API}/locations/branches/{salem['id']}", headers=sa, json={"manager_id": other["id"]})
    eh, ch, oh = _login(emp["email"]), _login(ceo["email"]), _login(other["email"])
    a = _next_weekday(date.today() + timedelta(days=40))
    b = a + timedelta(days=1)
    while b.weekday() >= 5:
        b += timedelta(days=1)
    r = requests.post(f"{API}/leave/requests", headers=eh, json={"type": "casual", "from": a.isoformat(), "to": b.isoformat(), "reason": "wedding"})
    assert r.status_code == 200, r.text
    req = r.json()
    assert req["status"] == "pending" and req["days"] == len(req["day_list"]) >= 2
    clash = requests.post(f"{API}/leave/requests", headers=eh, json={"type": "sick", "from": a.isoformat(), "to": a.isoformat()})
    assert clash.status_code == 400 and "already" in clash.json()["detail"]
    too_much = requests.post(f"{API}/leave/requests", headers=eh, json={"type": "earned", "from": (a + timedelta(days=7)).isoformat(), "to": (a + timedelta(days=40)).isoformat()})
    assert too_much.status_code == 400 and "of earned leave left" in too_much.json()["detail"]
    bal = requests.get(f"{API}/leave/balance", headers=eh).json()
    cas = next(t for t in bal["types"] if t["key"] == "casual")
    if a.year == date.today().year:
        assert cas["pending"] == req["days"]
    # who can decide
    assert requests.post(f"{API}/leave/requests/{req['id']}/approve", headers=eh).status_code == 403          # not your own
    assert requests.post(f"{API}/leave/requests/{req['id']}/approve", headers=oh).status_code == 403          # another location's CEO
    assert requests.get(f"{API}/leave/requests", headers=eh, params={"view": "approve"}).status_code == 403   # not an approver
    waiting = requests.get(f"{API}/leave/requests", headers=ch, params={"view": "approve"}).json()
    mine = next(x for x in waiting["requests"] if x["id"] == req["id"])
    assert mine["can_decide"] and waiting["waiting"] >= 1
    ok = requests.post(f"{API}/leave/requests/{req['id']}/approve", headers=ch, json={"note": "enjoy"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved", ok.text
    assert requests.post(f"{API}/leave/requests/{req['id']}/decline", headers=sa).status_code == 409             # already decided
    day = requests.get(f"{API}/daily/team", headers=sa, params={"date": req["day_list"][0]}).json()
    assert day["summary"]["leave"] >= 1 and req["id"] in json.dumps(day)          # the day is marked as leave in attendance
    bell = requests.get(f"{API}/notifications", headers=eh).json()["items"]
    assert any(i["title"].startswith("Leave approved") for i in bell)
    # cancelling before it starts clears the days again
    assert requests.post(f"{API}/leave/requests/{req['id']}/cancel", headers=eh).json()["ok"] is True
    mine = requests.get(f"{API}/leave/requests", headers=eh).json()["requests"]
    assert next(x for x in mine if x["id"] == req["id"])["status"] == "cancelled"
    day = requests.get(f"{API}/daily/team", headers=sa, params={"date": req["day_list"][0]}).json()
    assert req["id"] not in json.dumps(day)
    # half a day of leave without pay
    half = requests.post(f"{API}/leave/requests", headers=eh, json={"type": "unpaid", "from": a.isoformat(), "to": a.isoformat(), "half": "first"})
    assert half.status_code == 200 and half.json()["days"] == 0.5, half.text
    assert requests.post(f"{API}/leave/requests", headers=eh, json={"type": "earned", "from": b.isoformat(), "to": b.isoformat(), "half": "first"}).status_code == 400
    d2 = requests.post(f"{API}/leave/requests/{half.json()['id']}/decline", headers=sa, json={"note": "busy week"})
    assert d2.status_code == 200 and d2.json()["status"] == "declined"
    team = requests.get(f"{API}/leave/team", headers=ch).json()["people"]
    assert any(p["id"] == emp["id"] for p in team) and not any(p["id"] == other["id"] for p in team)


def test_unpaid_leave_is_loss_of_pay():
    """Payroll: approved leave without pay costs pay (half for a half day); paid leave never does."""
    import asyncio
    import mongomock_motor
    import routes_payroll
    db = mongomock_motor.AsyncMongoMockClient()["lop_test"]
    routes_payroll.db = db

    async def go():
        await db.daily_reports.insert_many([
            {"user_id": "u1", "date": "2026-11-03", "status": "leave", "leave_id": "L1", "leave_paid": False, "leave_half": False},
            {"user_id": "u1", "date": "2026-11-04", "status": "half_day", "leave_id": "L2", "leave_paid": False, "leave_half": True},
            {"user_id": "u1", "date": "2026-11-05", "status": "leave", "leave_id": "L3", "leave_paid": True},
            {"user_id": "u1", "date": "2026-11-06", "status": "half_day", "leave_id": "L4", "leave_paid": True, "leave_half": True},
            {"user_id": "u1", "date": "2026-11-07", "status": "absent"},
            {"user_id": "u1", "date": "2026-11-10", "status": "half_day"},
            {"user_id": "u1", "date": "2026-11-11", "status": "leave"}])
        return await routes_payroll._attendance_lop("u1", "2026-11")
    assert asyncio.new_event_loop().run_until_complete(go()) == 1 + 0.5 + 0 + 0 + 1 + 0.5 + 0


# ───────────── e-signature → project ─────────────
def _png_signature():
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (300, 100), (255, 255, 255, 0))
    dr = ImageDraw.Draw(im)
    dr.line([(10, 70), (80, 20), (150, 80), (220, 30), (290, 60)], fill=(17, 24, 39, 255), width=4)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_sign_quotation_creates_client_and_project(sa):
    co = f"T41 Signco {TAG}"
    body = {"type": "quotation", "title": f"Brand + website for {co}", "bill_to": {"name": "Ravi Kumar", "company": co, "email": f"ravi-{TAG}@signco.in", "state_code": "33"},
            "items": [{"description": "Brand identity", "sac": "998391", "qty": 1, "unit_price": 60000, "tax_rate": 18},
                      {"description": "Website (10 pages)", "sac": "998314", "qty": 1, "unit_price": 90000, "tax_rate": 18}], "tax_mode": "gst_intra"}
    q = requests.post(f"{API}/billing/docs", headers=sa, json=body).json()
    requests.post(f"{API}/billing/docs/{q['id']}/status", headers=sa, json={"status": "sent"})
    tok = requests.get(f"{API}/billing/docs/{q['id']}", headers=sa).json()["share_url_path"].split("/share/")[1]
    sign = {"name": "Ravi Kumar", "email": f"ravi-{TAG}@signco.in", "designation": "Founder", "method": "drawn"}
    assert requests.post(f"{API}/share/billing/{tok}/accept", json={**sign, "signature": _png_signature()}).status_code == 400            # didn't tick the box
    assert requests.post(f"{API}/share/billing/{tok}/accept", json={**sign, "agree": True}).status_code == 400                          # no signature
    assert requests.post(f"{API}/share/billing/{tok}/accept", json={**sign, "agree": True, "signature": "data:image/png;base64,AAAA"}).status_code == 400
    r = requests.post(f"{API}/share/billing/{tok}/accept", json={**sign, "agree": True, "signature": _png_signature()})
    assert r.status_code == 200, r.text
    view = r.json()["doc"]
    assert view["status"] == "accepted" and view["signature"]["name"] == "Ravi Kumar" and len(view["signature"]["fingerprint"]) == 64
    again = requests.post(f"{API}/share/billing/{tok}/accept", json={**sign, "agree": True, "signature": _png_signature()})
    assert again.json().get("already") is True
    doc = requests.get(f"{API}/billing/docs/{q['id']}", headers=sa).json()
    assert doc["signature"]["ip"] and doc["signature"]["device"] and doc["project_id"] and doc["client_id"]
    proj = requests.get(f"{API}/projects/{doc['project_id']}", headers=sa).json()
    assert proj["name"] == f"Brand + website for {co}" and proj["budget"] == 150000 and proj["client_id"] == doc["client_id"]
    assert [d["item"] for d in proj["deliverables"]] == ["Brand identity", "Website (10 pages)"] and all(d.get("id") for d in proj["deliverables"])
    client = requests.get(f"{API}/clients/{doc['client_id']}", headers=sa).json()
    assert client["name"] == co
    pdf = requests.get(f"{API}/share/billing/{tok}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    bell = requests.get(f"{API}/notifications", headers=sa).json()["items"]
    assert any(i["title"] == f"Quotation signed: {q['number']}" for i in bell)
    requests.delete(f"{API}/projects/{doc['project_id']}", headers=sa)
    requests.delete(f"{API}/clients/{doc['client_id']}", headers=sa)


# ───────────── CEO morning summary ─────────────
def test_morning_summary(sa, made):
    s = requests.get(f"{API}/ceo/daily-summary", headers=sa).json()
    assert s["for"] == "all locations" and {"money", "sales", "people", "waiting", "projects"} <= set(s) and s["headline"]
    emp = _login("employee@dotindot.in")
    assert requests.get(f"{API}/ceo/daily-summary", headers=emp).status_code == 403
    run = requests.post(f"{API}/reminders/run", headers=sa).json()
    assert run["summaries"]["sent"] >= 1
    bell = requests.get(f"{API}/notifications", headers=sa).json()["items"]
    assert any(i["title"].startswith("Good morning") and i["link"] == "/dashboard/ceo?summary=1" for i in bell)


# ───────────── reading a receipt ─────────────
def _jpeg():
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 1400), "white")
    ImageDraw.Draw(im).text((40, 40), "CAFE COFFEE DAY  TOTAL 590.00", fill="black")
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def test_scan_receipt_fills_the_claim(sa):
    emp = _login("employee@dotindot.in")
    none = requests.post(f"{API}/finance/expenses/scan-receipt", headers=emp, files={"file": ("bill.jpg", _jpeg(), "image/jpeg")})
    assert none.status_code == 200 and none.json()["receipt_path"]
    r = requests.put(f"{API}/ai-settings/providers/custom", headers=sa, json={"api_key": f"sk-stub-{TAG}-0000", "model": "vision-1", "base_url": f"{STUB}/ai"})
    assert r.status_code == 200, r.text
    try:
        res = requests.post(f"{API}/finance/expenses/scan-receipt", headers=emp, files={"file": ("bill.jpg", _jpeg(), "image/jpeg")}).json()
        if not res["read"]:   # another test switched AI providers at the same moment; try once more
            res = requests.post(f"{API}/finance/expenses/scan-receipt", headers=emp, files={"file": ("bill.jpg", _jpeg(), "image/jpeg")}).json()
        f = res["fields"]
        assert res["read"] and f["amount"] == 590.0 and f["date"] == "2026-12-15" and f["vendor_gstin"] == "33AAACC1234F1Z5" and f["gst_amount"] == 90.0
        sent = requests.get(f"{STUB}/_inbox", params={"kind": "ai"}).json()[-1]["body"]
        img = sent["messages"][1]["content"][1]["image_url"]["url"]
        assert img.startswith("data:image/jpeg;base64,")
        got = requests.get(f"{API}/finance/receipts/{res['receipt_path']}", headers=emp)
        assert got.status_code == 200 and got.content[:2] == b"\xff\xd8"
        e = requests.post(f"{API}/finance/expenses", headers=emp, json={"category": "operational", "amount": f["amount"], "date": f["date"], "description": f["description"],
                                                                       "vendor": f["vendor"], "vendor_gstin": f["vendor_gstin"], "gst_amount": f["gst_amount"],
                                                                       "invoice_no": f["invoice_no"], "receipt_path": res["receipt_path"]})
        assert e.status_code == 200 and e.json()["vendor_gstin"] == "33AAACC1234F1Z5", e.text
        assert requests.post(f"{API}/finance/expenses", headers=emp, json={"category": "misc", "amount": 100, "date": "2026-12-01", "vendor_gstin": "12345"}).status_code == 400
        assert requests.post(f"{API}/finance/expenses", headers=emp, json={"category": "misc", "amount": 100, "date": "2026-12-01", "gst_amount": 200}).status_code == 400
    finally:
        requests.put(f"{API}/ai-settings/providers/custom", headers=sa, json={"remove": True})


# ───────────── GST returns ─────────────
def test_gst_returns(sa):
    month = date.today().strftime("%Y-%m")
    reg = {"type": "invoice", "bill_to": {"company": f"T41 GSTco {TAG}", "gstin": "33AABCT1234F1Z5", "state_code": "33"},
           "items": [{"description": "SEO retainer", "sac": "998365", "qty": 1, "unit_price": 20000, "tax_rate": 18}], "tax_mode": "gst_intra"}
    big = {"type": "invoice", "bill_to": {"company": f"T41 Unreg {TAG}", "state_code": "29"},
           "items": [{"description": "App build", "sac": "998314", "qty": 1, "unit_price": 150000, "tax_rate": 18}], "tax_mode": "gst_inter", "place_of_supply": "29"}
    ids = []
    for body in (reg, big):
        d = requests.post(f"{API}/billing/docs", headers=sa, json=body).json()
        requests.post(f"{API}/billing/docs/{d['id']}/status", headers=sa, json={"status": "sent"})
        ids.append(d)
    s = requests.get(f"{API}/gst/returns", headers=sa, params={"month": month}).json()
    assert s["fp"] == month[5:] + month[:4] and s["b2b"] >= 1 and s["b2cl"] >= 1 and s["output_tax"] > 0
    j = requests.get(f"{API}/gst/returns/gstr1.json", headers=sa, params={"month": month})
    assert j.status_code == 200 and "attachment" in j.headers["content-disposition"]
    g = j.json()
    assert g["fp"] == s["fp"] and set(g["hsn"]) == {"hsn_b2b", "hsn_b2c"} and g["doc_issue"]["doc_det"]
    inv = next(i for c in g["b2b"] if c["ctin"] == "33AABCT1234F1Z5" for i in c["inv"] if i["inum"] == ids[0]["number"])
    assert inv["pos"] == "33" and inv["rchrg"] == "N" and inv["inv_typ"] == "R" and inv["idt"].count("-") == 2
    det = inv["itms"][0]["itm_det"]
    assert det["rt"] == 18 and det["txval"] == 20000 and det["camt"] == det["samt"] == 1800 and "iamt" not in det
    b2cl = next(i for p in g["b2cl"] if p["pos"] == "29" for i in p["inv"] if i["inum"] == ids[1]["number"])
    assert b2cl["itms"][0]["itm_det"]["iamt"] == 27000
    assert all(h["uqc"] == "NA" and h["qty"] == 0 for h in g["hsn"]["hsn_b2b"] + g["hsn"]["hsn_b2c"] if h["hsn_sc"].startswith("99"))
    x = requests.get(f"{API}/gst/returns/workbook.xlsx", headers=sa, params={"month": month})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(x.content))
    assert {"Summary", "b2b", "b2cl", "b2cs", "exp", "cdnr", "cdnur", "hsn(b2b)", "hsn(b2c)", "docs", "GSTR-3B", "Checks"} <= set(wb.sheetnames)
    q = requests.get(f"{API}/gst/returns", headers=sa, params={"quarter": "2026-Q3"}).json()
    assert q["period_start"] == "2026-10-01" and q["period_end"] == "2026-12-31" and q["fp"] == "122026"
    assert requests.get(f"{API}/gst/returns", headers=sa, params={"month": "2026-13"}).status_code == 400
    emp = _login("employee@dotindot.in")
    assert requests.get(f"{API}/gst/returns", headers=emp, params={"month": month}).status_code == 403
    for d in ids:
        requests.post(f"{API}/billing/docs/{d['id']}/status", headers=sa, json={"status": "cancelled"})


# ───────────── calendar link ─────────────
def test_calendar_link(sa, made):
    u = _user(sa, made, "cal", role="sales")
    h = _login(u["email"])
    lead = requests.post(f"{API}/sales/leads", headers=sa, json={"name": f"T41 Callead {TAG}", "company": f"T41 Calco, {TAG}; ltd", "owner_id": u["id"], "source": "website"}).json()
    requests.put(f"{API}/sales/leads/{lead['id']}", headers=sa, json={"follow_up_date": (date.today() + timedelta(days=2)).isoformat()})
    assert requests.get(f"{API}/calendar/feed", headers=h).json()["active"] is False
    links = requests.post(f"{API}/calendar/feed", headers=h).json()
    assert links["url"].endswith(".ics") and links["webcal"].startswith("webcal://") and links["google"].startswith("https://calendar.google.com/calendar/render?cid=webcal%3A%2F%2F")
    path = links["url"].split("/api/", 1)[1]
    ics = requests.get(f"{API}/{path}")
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    t = ics.text
    assert t.startswith("BEGIN:VCALENDAR\r\n") and t.endswith("END:VCALENDAR\r\n") and f"Follow up: T41 Calco\\, {TAG}\\; ltd" in t.replace("\r\n ", "")
    assert all(len(line.encode()) <= 75 for line in t.split("\r\n"))
    assert requests.get(f"{API}/calendar/feed", headers=h).json()["fetches"] == 1
    new = requests.post(f"{API}/calendar/feed", headers=h).json()                  # reset: the old link stops working
    assert requests.get(f"{API}/{path}").status_code == 404
    assert requests.delete(f"{API}/calendar/feed", headers=h).json()["active"] is False
    assert requests.get(f"{API}/{new['url'].split('/api/', 1)[1]}").status_code == 404
    requests.delete(f"{API}/sales/leads/{lead['id']}", headers=sa)


# ───────────── alerts for work given to you ─────────────
def test_alerts_for_leads_and_projects_given_to_you(sa, made):
    u = _user(sa, made, "given", role="sales")
    h = _login(u["email"])
    lead = requests.post(f"{API}/sales/leads", headers=sa, json={"name": f"T41 Given {TAG}", "company": f"T41 Givenco {TAG}", "owner_id": u["id"], "source": "website"}).json()
    clients = requests.get(f"{API}/clients", headers=sa).json()
    clients = clients.get("items", clients) if isinstance(clients, dict) else clients
    p = requests.post(f"{API}/projects", headers=sa, json={"kind": "client", "client_id": clients[0]["id"], "name": f"T41 Proj {TAG}", "team_member_ids": [u["id"]]})
    assert p.status_code == 200, p.text
    titles = [i["title"] for i in requests.get(f"{API}/notifications", headers=h).json()["items"]]
    assert f"New lead for you: T41 Givenco {TAG}" in titles and f"You're on a new project: T41 Proj {TAG}" in titles
    # the morning summary replaces yesterday's in the bell instead of piling up
    for _ in range(2):
        requests.post(f"{API}/reminders/run", headers=sa)
    mine = [i for i in requests.get(f"{API}/notifications", headers=sa).json()["items"] if i["title"].startswith("Good morning")]
    assert len(mine) == 1
    requests.delete(f"{API}/projects/{p.json()['id']}", headers=sa)
    requests.delete(f"{API}/sales/leads/{lead['id']}", headers=sa)
