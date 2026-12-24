"""v4.1 — email, WhatsApp, phone alerts, payment links (UPI + Razorpay) and automatic reminders.
Runs against the local test server, whose /stub/* routes stand in for WhatsApp, Razorpay, push services and SMTP."""
import base64
import hashlib
import hmac
import json
import os
import uuid
from datetime import date, timedelta

import pytest
import requests
import time

# the tests also import a few backend modules (pure functions); they need these to import, not to run the server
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
RZ_SECRET = f"rzpsecret{TAG}abcdef"
WH_SECRET = f"whsecret{TAG}xyz"


def _login(email, password=PW):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


def _stub(kind):
    return requests.get(f"{STUB}/_inbox", params={"kind": kind}).json()


@pytest.fixture(scope="module")
def channels(sa):
    """Email through the rig's SMTP sink, WhatsApp through the stub Graph API, Razorpay through the stub API."""
    r = requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": True, "host": "127.0.0.1", "port": 8025, "security": "none",
                                                                          "username": "", "password": "", "from_name": "Dotindot Creative",
                                                                          "from_email": "accounts@dotindot.in", "reply_to": "hello@dotindot.in"})
    assert r.status_code == 200, r.text
    r = requests.put(f"{API}/messaging/settings/whatsapp", headers=sa, json={"enabled": True, "phone_number_id": "106540352242922", "token": f"EAAGtest{TAG}tok9876",
                                                                             "api_version": "v23.0", "language": "en", "templates": {"invoice_reminder": "payment_reminder"}})
    assert r.status_code == 200, r.text
    r = requests.put(f"{API}/payments/settings", headers=sa, json={"enabled": True, "key_id": f"rzp_test_{TAG}abc123", "key_secret": RZ_SECRET,
                                                                   "webhook_secret": WH_SECRET, "upi_on_share": True})
    assert r.status_code == 200, r.text
    yield True
    requests.put(f"{API}/payments/settings", headers=sa, json={"enabled": False, "key_id": "", "key_secret": "", "webhook_secret": "", "upi_on_share": True})
    requests.put(f"{API}/messaging/settings/whatsapp", headers=sa, json={"enabled": False, "phone_number_id": "", "token": "", "api_version": "v23.0", "templates": {}})
    requests.put(f"{API}/messaging/settings/email", headers=sa, json={"enabled": False, "host": "", "port": 587, "security": "starttls", "from_email": ""})


def _invoice(sa, due_in=10, total=100000, email="billing@client-co.in", phone="9876543210", typ="invoice", gstin=""):
    body = {"type": typ, "title": f"T41 {TAG}", "bill_to": {"name": "Asha Rao", "company": f"T41 Client {TAG}", "email": email, "phone": phone,
                                                          "state_code": "33", "country": "India", "gstin": gstin},
            "items": [{"description": "Website build", "sac": "998314", "qty": 1, "unit_price": total, "tax_rate": 18}], "tax_mode": "gst_intra",
            "due_date": (date.today() + timedelta(days=due_in)).isoformat() if typ == "invoice" else None, "round_off": True}
    d = requests.post(f"{API}/billing/docs", headers=sa, json=body)
    assert d.status_code == 200, d.text
    d = d.json()
    r = requests.post(f"{API}/billing/docs/{d['id']}/status", headers=sa, json={"status": "sent"})
    assert r.status_code == 200, r.text
    full = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    return full, full["share_url_path"].split("/share/")[1]


# ───────────── settings never give secrets back ─────────────
def test_settings_are_masked(sa, channels):
    s = requests.get(f"{API}/messaging/settings", headers=sa).json()
    blob = json.dumps(s)
    assert f"EAAGtest{TAG}" not in blob and "password_enc" not in blob and "token_enc" not in blob
    assert s["whatsapp"]["token_set"] and s["whatsapp"]["token_hint"] == "…9876" and s["email"]["ready"] and s["push"]["public_key"]
    p = requests.get(f"{API}/payments/settings", headers=sa).json()
    assert RZ_SECRET not in json.dumps(p) and p["razorpay"]["secret_set"] and p["razorpay"]["webhook_set"] and p["razorpay"]["mode"] == "test"
    assert p["webhook_url"].endswith("/api/payments/razorpay/webhook")
    assert requests.put(f"{API}/payments/settings", headers=sa, json={"enabled": True, "key_id": "not-a-key"}).status_code == 400
    emp = _login("employee@dotindot.in")
    for path in ("/messaging/settings", "/payments/settings", "/reminders/settings"):
        assert requests.get(f"{API}{path}", headers=emp).status_code == 403


def test_test_email_and_whatsapp(sa, channels):
    requests.delete(f"{STUB}/_inbox", params={"kind": "email,whatsapp"})
    r = requests.post(f"{API}/messaging/test/email", headers=sa, json={"to": "owner@dotindot.in"})
    assert r.status_code == 200 and r.json()["status"] == "sent", r.text
    mails = _stub("email")
    assert mails and "owner@dotindot.in" in mails[-1]["to"][0] and "Test email from dotindot" in mails[-1]["data"]
    r = requests.post(f"{API}/messaging/test/whatsapp", headers=sa, json={"to": "98765 43210"})
    assert r.status_code == 200, r.text
    wa = _stub("whatsapp")[-1]
    assert wa["body"]["to"] == "919876543210" and wa["body"]["template"]["name"] == "hello_world" and wa["auth"] == f"Bearer EAAGtest{TAG}tok9876"
    bad = requests.post(f"{API}/messaging/test/whatsapp", headers=sa, json={"to": "+91 00000 00000"})
    assert bad.status_code == 400 and "allowed list" in bad.json()["detail"]
    log = requests.get(f"{API}/messaging/log", headers=sa).json()
    assert {"sent", "failed"} <= {x["status"] for x in log}


# ───────────── phone alerts ─────────────
def _device():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    return key, b64(pub), b64(auth)


def test_phone_alerts_reach_the_device_encrypted(sa):
    import webpush
    from cryptography.hazmat.primitives.asymmetric import ec
    import jwt
    requests.delete(f"{STUB}/_inbox", params={"name": f"dev-{TAG}"})
    key, p256, auth = _device()
    ep = f"{STUB}/push/dev-{TAG}"
    assert requests.post(f"{API}/push/subscriptions", headers=sa, json={"endpoint": ep, "keys": {"p256dh": p256, "auth": auth}}).status_code == 200
    me = requests.get(f"{API}/push/me", headers=sa).json()
    assert any(ep.endswith(d["endpoint_id"]) for d in me["devices"]) and me["prefs"]["approvals"] is True
    assert requests.post(f"{API}/push/test", headers=sa).status_code == 200
    got = [x for x in _stub("push") if x["name"] == f"dev-{TAG}"]
    assert got, "the push service got nothing"
    body = base64.b64decode(got[-1]["body_b64"])
    msg = json.loads(webpush.decrypt(body, key, auth))
    assert msg["title"] == "Phone alerts work" and msg["url"] == "/settings"
    h = got[-1]["headers"]
    assert h["content-encoding"] == "aes128gcm" and h["ttl"] == "86400"
    t = h["authorization"].split("t=")[1].split(",")[0]
    k = h["authorization"].split("k=")[1]
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.b64u_dec(k))
    assert jwt.decode(t, pub, algorithms=["ES256"], audience=BASE_URL)["sub"].startswith("mailto:")
    requests.post(f"{API}/push/subscriptions/remove", headers=sa, json={"endpoint": ep, "keys": {}})


def test_gone_devices_are_dropped_and_bad_keys_refused(sa):
    key, p256, auth = _device()
    ep = f"{STUB}/push/gone-{TAG}"
    requests.post(f"{API}/push/subscriptions", headers=sa, json={"endpoint": ep, "keys": {"p256dh": p256, "auth": auth}})
    requests.post(f"{API}/push/test", headers=sa)
    me = requests.get(f"{API}/push/me", headers=sa).json()
    assert not any(ep.endswith(d["endpoint_id"]) for d in me["devices"])
    assert requests.post(f"{API}/push/subscriptions", headers=sa, json={"endpoint": f"{STUB}/push/x", "keys": {"p256dh": "abc", "auth": "x"}}).status_code == 400


def test_only_real_push_services_outside_the_rig():
    import webpush
    os.environ.pop("DOT_PUSH_ANY_HOST", None)
    assert webpush.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert webpush.allowed_endpoint("https://web.push.apple.com/QGx")
    assert not webpush.allowed_endpoint("http://fcm.googleapis.com/fcm/send/abc")
    assert not webpush.allowed_endpoint("https://127.0.0.1:27017/x")
    assert not webpush.allowed_endpoint("https://evil.example.com/fcm.googleapis.com")


def test_alert_choices_and_the_bell(sa):
    """Alerts of a kind someone switched off still land in their bell, just not on their phone."""
    key, p256, auth = _device()
    ep = f"{STUB}/push/pref-{TAG}"
    requests.post(f"{API}/push/subscriptions", headers=sa, json={"endpoint": ep, "keys": {"p256dh": p256, "auth": auth}})
    assert requests.put(f"{API}/push/prefs", headers=sa, json={"prefs": {"approvals": False, "infra": False}}).json()["prefs"]["approvals"] is False
    u = requests.post(f"{API}/users", headers=sa, json={"name": f"T41 Asker {TAG}", "email": f"t41-asker-{TAG}@dotindot.in", "password": PW, "role": "pm"}).json()
    uh = _login(u["email"])
    try:
        requests.delete(f"{STUB}/_inbox", params={"name": f"pref-{TAG}"})
        start = (date.today() + timedelta(days=30)).isoformat()
        end = (date.today() + timedelta(days=36)).isoformat()
        r1 = requests.post(f"{API}/leave/requests", headers=uh, json={"type": "casual", "from": start, "to": end, "reason": "family"})
        assert r1.status_code == 200, r1.text
        time.sleep(1.0)
        assert not [x for x in _stub("push") if x["name"] == f"pref-{TAG}"]          # approvals are off for this person
        bell = requests.get(f"{API}/notifications", headers=sa).json()["items"]
        item = next(i for i in bell if i["title"] == f"T41 Asker {TAG} asked for leave")
        assert item["link"] == "/leave?tab=approve" and item["inbox_id"]
        assert requests.post(f"{API}/inbox/{item['inbox_id']}/read", headers=sa).status_code == 200
        bell = requests.get(f"{API}/notifications", headers=sa).json()["items"]
        assert not any(i.get("inbox_id") == item["inbox_id"] for i in bell)
        requests.put(f"{API}/push/prefs", headers=sa, json={"prefs": {"infra": False}})  # back on
        requests.post(f"{API}/leave/requests/{r1.json()['id']}/cancel", headers=uh)
        r2 = requests.post(f"{API}/leave/requests", headers=uh, json={"type": "casual", "from": start, "to": end})
        assert r2.status_code == 200, r2.text
        for _ in range(20):
            if [x for x in _stub("push") if x["name"] == f"pref-{TAG}"]:
                break
            time.sleep(0.2)
        import webpush
        got = [x for x in _stub("push") if x["name"] == f"pref-{TAG}"]
        assert got and json.loads(webpush.decrypt(base64.b64decode(got[-1]["body_b64"]), key, auth))["url"] == "/leave?tab=approve"
        requests.post(f"{API}/leave/requests/{r2.json()['id']}/cancel", headers=uh)
    finally:
        requests.put(f"{API}/push/prefs", headers=sa, json={"prefs": {}})
        requests.post(f"{API}/push/subscriptions/remove", headers=sa, json={"endpoint": ep, "keys": {}})
        requests.delete(f"{API}/records/users/{u['id']}", headers=sa, params={"permanent": True})


def test_ai_connections_stay_out_of_the_new_settings():
    from ai_connector import refusal, AREAS
    conn = {"access": "full", "manage_access": True, "read_secrets": True}
    for path, method in (("/api/messaging/settings", "GET"), ("/api/payments/settings", "PUT"), ("/api/push/subscriptions", "POST"),
                         ("/api/security/settings", "PUT"), ("/api/auth/2fa/setup", "POST"), ("/api/users/abc/2fa/reset", "POST"),
                         ("/api/calendar/feed", "POST"), ("/api/billing/docs/abc/remind", "POST"), ("/api/billing/docs/abc/payment-link", "POST"),
                         ("/api/reminders/run", "POST")):
        assert refusal(path, method, conn), f"{method} {path} should be refused"
    assert refusal("/api/leave/requests", "GET", conn) is None and refusal("/api/gst/returns", "GET", conn) is None
    for seg in ("messaging", "push", "inbox", "payments", "security", "calendar"):
        assert AREAS[seg] is None
    assert AREAS["leave"] and AREAS["gst"]


# ───────────── payment links ─────────────
def _sig(secret, msg):
    return hmac.new(secret.encode(), msg.encode() if isinstance(msg, str) else msg, hashlib.sha256).hexdigest()


def test_pay_online_and_mark_paid_once(sa, channels):
    requests.delete(f"{STUB}/_inbox", params={"kind": "email,whatsapp"})
    d, tok = _invoice(sa)
    o = requests.get(f"{API}/share/billing/{tok}/pay-options").json()
    assert o["can_pay"] and o["online"] and o["balance"] == d["total"]
    if o["upi"]:
        assert o["upi"].startswith("upi://pay?pa=") and f"am={d['total']:.2f}" in o["upi"]
        svg = requests.get(f"{API}/share/billing/{tok}/upi.svg")
        assert svg.status_code == 200 and svg.text.startswith("<svg")
    r1 = requests.post(f"{API}/share/billing/{tok}/pay").json()
    r2 = requests.post(f"{API}/share/billing/{tok}/pay").json()
    assert r1["short_url"].startswith("https://rzp.io/") and r1 == r2          # the open link is reused
    made = _stub("razorpay")
    assert len(made) == 1 and made[0]["body"]["amount"] == int(round(d["total"] * 100)) and made[0]["body"]["currency"] == "INR"
    assert made[0]["auth"].startswith("Basic ") and base64.b64decode(made[0]["auth"][6:]).decode().startswith("rzp_test_")
    assert made[0]["body"]["notes"]["doc_id"] == d["id"] and made[0]["body"]["callback_url"].endswith(f"/app/share/{tok}?paid=1")
    doc = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    plink = doc["pay_link"]["id"]
    # the client pays; Razorpay sends them back with a signed confirmation
    requests.post(f"{STUB}/_pay/{plink}", json={"payment_id": f"pay_{TAG}A"})
    params = {"razorpay_payment_id": f"pay_{TAG}A", "razorpay_payment_link_id": plink, "razorpay_payment_link_reference_id": doc["pay_link"]["reference_id"],
              "razorpay_payment_link_status": "paid"}
    bad = requests.post(f"{API}/share/billing/{tok}/pay/confirm", json={**params, "razorpay_signature": "0" * 64})
    assert bad.status_code == 400
    sig = _sig(RZ_SECRET, f"{plink}|{params['razorpay_payment_link_reference_id']}|paid|pay_{TAG}A")
    ok = requests.post(f"{API}/share/billing/{tok}/pay/confirm", json={**params, "razorpay_signature": sig})
    assert ok.status_code == 200 and ok.json()["doc"]["status"] == "paid", ok.text
    again = requests.post(f"{API}/share/billing/{tok}/pay/confirm", json={**params, "razorpay_signature": sig})
    assert again.status_code == 200
    doc = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    online = [p for p in doc["payments"] if p.get("online")]
    assert len(online) == 1 and online[0]["reference"] == f"pay_{TAG}A" and online[0]["amount"] == d["total"] and doc["status"] == "paid"
    assert requests.post(f"{API}/share/billing/{tok}/pay").status_code == 400        # nothing left to pay


def test_webhook_records_once_and_checks_the_signature(sa, channels):
    d, tok = _invoice(sa, total=50000)
    requests.post(f"{API}/billing/docs/{d['id']}/payment-link", headers=sa)
    doc = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    ev = {"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"id": doc["pay_link"]["id"], "status": "paid", "notes": {"doc_id": d["id"]}}},
                                                    "payment": {"entity": {"id": f"pay_{TAG}W", "amount": int(d["total"] * 100), "method": "card"}}}}
    raw = json.dumps(ev).encode()
    assert requests.post(f"{API}/payments/razorpay/webhook", data=raw, headers={"x-razorpay-signature": "nope", "content-type": "application/json"}).status_code == 400
    for _ in range(2):
        r = requests.post(f"{API}/payments/razorpay/webhook", data=raw, headers={"x-razorpay-signature": _sig(WH_SECRET, raw), "content-type": "application/json"})
        assert r.status_code == 200, r.text
    doc = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    assert doc["status"] == "paid" and sum(1 for p in doc["payments"] if p.get("reference") == f"pay_{TAG}W") == 1
    bell = requests.get(f"{API}/notifications", headers=sa).json()["items"]
    assert any(i["title"] == f"Paid online: {d['number']}" and i.get("inbox_id") for i in bell)


# ───────────── reminders ─────────────
def test_invoice_reminders_email_whatsapp_once_a_day(sa, channels):
    requests.delete(f"{STUB}/_inbox", params={"kind": "email,whatsapp"})
    d, tok = _invoice(sa, due_in=3, email=f"pay-{TAG}@client-co.in", phone="9123456780")
    off, _ = _invoice(sa, due_in=3, email=f"off-{TAG}@client-co.in")
    assert requests.put(f"{API}/billing/docs/{off['id']}/reminders", headers=sa, json={"off": True}).json()["reminders_off"] is True
    today = requests.get(f"{API}/reminders/today", headers=sa).json()
    mine = next(x for x in today["items"] if x["id"] == d["id"])
    assert mine["stage"] == "before" and mine["scheduled"] and mine["wa_link"].startswith("https://wa.me/919123456780?text=")
    run = requests.post(f"{API}/reminders/run", headers=sa).json()
    assert any(x["number"] == d["number"] and x["stage"] == "before" and x["sent"] == 2 for x in run["invoices"]["invoices"])
    assert not any(x["number"] == off["number"] for x in run["invoices"]["invoices"])
    mails = [m for m in _stub("email") if f"pay-{TAG}@client-co.in" in m["to"][0]]
    assert len(mails) == 1 and "Reminder: " in mails[0]["data"] and "application/pdf" in mails[0]["data"] and f"/app/share/{tok}" in mails[0]["data"].replace("=\n", "")
    wa = [w for w in _stub("whatsapp") if w["body"]["to"] == "919123456780"]
    assert len(wa) == 1 and wa[0]["body"]["template"]["name"] == "payment_reminder"
    params = [p["text"] for p in wa[0]["body"]["template"]["components"][0]["parameters"]]
    assert params[1] == d["number"] and params[2].startswith("₹") and params[4].endswith(f"/app/share/{tok}")
    run2 = requests.post(f"{API}/reminders/run", headers=sa).json()                 # same day: nothing twice
    assert not any(x["number"] == d["number"] for x in run2["invoices"]["invoices"])
    doc = requests.get(f"{API}/billing/docs/{d['id']}", headers=sa).json()
    assert {r["channel"] for r in doc["reminders"] if r["status"] == "sent"} == {"email", "whatsapp"}
    # sending one now from the invoice page
    now = requests.post(f"{API}/billing/docs/{d['id']}/remind", headers=sa, json={"channels": ["email"]}).json()
    assert now["sent"] == 1 and now["wa_link"].startswith("https://wa.me/")
    prev = requests.get(f"{API}/billing/docs/{d['id']}/reminder", headers=sa).json()
    assert prev["email_ready"] and prev["whatsapp_ready"] and len(prev["reminders"]) >= 3


def test_followup_reminders_go_to_the_lead_owner(sa, channels):
    requests.delete(f"{STUB}/_inbox", params={"kind": "email,whatsapp"})
    owner = requests.post(f"{API}/users", headers=sa, json={"name": f"T41 Owner {TAG}", "email": f"t41-owner-{TAG}@dotindot.in", "password": PW, "role": "sales"}).json()
    try:
        lead = requests.post(f"{API}/sales/leads", headers=sa, json={"name": f"T41 Lead {TAG}", "company": f"T41 Leadco {TAG}", "owner_id": owner["id"],
                                                                     "estimated_value": 50000, "source": "website"})
        assert lead.status_code == 200, lead.text
        lid = lead.json()["id"]
        requests.put(f"{API}/sales/leads/{lid}", headers=sa, json={"follow_up_date": date.today().isoformat()})
        run = requests.post(f"{API}/reminders/run", headers=sa).json()
        assert run["followups"]["people"] >= 1
        oh = _login(owner["email"])
        bell = requests.get(f"{API}/notifications", headers=oh).json()["items"]
        assert any("follow-up" in i["title"] and i.get("inbox_id") for i in bell)
        assert any(f"t41-owner-{TAG}@dotindot.in" in m["to"][0] and f"T41 Leadco {TAG}" in m["data"] for m in _stub("email"))
        requests.delete(f"{API}/sales/leads/{lid}", headers=sa)
    finally:
        requests.delete(f"{API}/records/users/{owner['id']}", headers=sa, params={"permanent": True})
