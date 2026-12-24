"""v4.1 Payment links on invoices — clients pay with one tap and the invoice marks itself paid.

  • UPI (no setup beyond the company's UPI ID in Settings → Company): the share link shows "Pay with a UPI app" on
    phones (upi://pay with the exact balance) and a QR code on computers. UPI can't tell us it was paid, so the
    team records those payments as before.
  • Razorpay (Settings → Messages & payments, permission `integrations`): "Pay online" opens a Razorpay payment
    link for the balance — UPI, cards, net banking, wallets. When the client pays, the payment is recorded on the
    invoice automatically, once: from Razorpay's webhook, or — if the webhook isn't set up — from the signed return
    to the share page, double-checked with Razorpay's API.

Keys are encrypted at rest; only the key ID and the last 4 characters of the secret are shown.
"""
import logging
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from auth import get_current_user, log_activity, encrypt_secret, decrypt_secret
from database import db
from permissions import has_permission

router = APIRouter()
logger = logging.getLogger(__name__)
RAZORPAY_API = (os.environ.get("RAZORPAY_API_BASE") or "https://api.razorpay.com/v1").rstrip("/")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_settings() -> dict:
    d = await db.settings.find_one({"id": "payments"}, {"_id": 0}) or {}
    rz = {"enabled": False, "key_id": "", "key_secret_enc": "", "secret_hint": "", "webhook_secret_enc": "", **(d.get("razorpay") or {})}
    return {"razorpay": rz, "upi_on_share": d.get("upi_on_share", True)}


def _public(s: dict, base: str = "") -> dict:
    rz = dict(s["razorpay"])
    rz["secret_set"] = bool(rz.pop("key_secret_enc", ""))
    rz["webhook_set"] = bool(rz.pop("webhook_secret_enc", ""))
    rz["mode"] = "live" if rz["key_id"].startswith("rzp_live_") else "test" if rz["key_id"].startswith("rzp_test_") else ""
    rz["ready"] = bool(rz["enabled"] and rz["key_id"] and rz["secret_set"])
    return {"razorpay": rz, "upi_on_share": s["upi_on_share"], "webhook_url": f"{base}/api/payments/razorpay/webhook" if base else "/api/payments/razorpay/webhook"}


async def razorpay_ready() -> Optional[dict]:
    rz = (await get_settings())["razorpay"]
    return rz if (rz["enabled"] and rz["key_id"] and rz["key_secret_enc"]) else None


def _auth(rz: dict):
    return (rz["key_id"], decrypt_secret(rz["key_secret_enc"]))


async def _rz(method: str, path: str, rz: dict, json: dict = None, timeout: float = 20) -> dict:
    import httpx
    try:
        async with httpx.AsyncClient(timeout=timeout) as cx:
            r = await cx.request(method, f"{RAZORPAY_API}{path}", auth=_auth(rz), json=json)
    except Exception:
        raise HTTPException(status_code=502, detail="Razorpay didn't answer. Try again in a minute.")
    if r.status_code >= 300:
        msg = ""
        try:
            msg = (r.json().get("error") or {}).get("description", "")
        except Exception:
            pass
        if r.status_code == 401:
            msg = "Razorpay didn't accept the key ID and secret"
        raise HTTPException(status_code=400 if r.status_code < 500 else 502, detail=msg or f"Razorpay said {r.status_code}")
    return r.json()


# ───────────────────────────── settings ─────────────────────────────
class RazorpayIn(BaseModel):
    enabled: bool = False
    key_id: str = ""
    key_secret: Optional[str] = None       # only when changing it
    webhook_secret: Optional[str] = None   # only when changing it
    upi_on_share: bool = True


def _need(user):
    if not has_permission(user, "integrations"):
        raise HTTPException(status_code=403, detail="Only people with Messages & payments access can do this")


@router.get("/payments/settings")
async def payments_settings(request: Request, user: dict = Depends(get_current_user)):
    _need(user)
    from ai_connector import base_url
    return _public(await get_settings(), await base_url(request))


@router.put("/payments/settings")
async def save_payments(body: RazorpayIn, request: Request, user: dict = Depends(get_current_user)):
    _need(user)
    cur = (await get_settings())["razorpay"]
    kid = body.key_id.strip()
    if kid and not re.fullmatch(r"rzp_(test|live)_[A-Za-z0-9]{6,40}", kid):
        raise HTTPException(status_code=400, detail="The key ID starts with rzp_live_ or rzp_test_")
    new = {"enabled": body.enabled, "key_id": kid, "key_secret_enc": cur.get("key_secret_enc", ""), "secret_hint": cur.get("secret_hint", ""),
           "webhook_secret_enc": cur.get("webhook_secret_enc", "")}
    if body.key_secret is not None:
        k = body.key_secret.strip()
        new["key_secret_enc"] = encrypt_secret(k) if k else ""
        new["secret_hint"] = f"…{k[-4:]}" if len(k) > 8 else ""
    if body.webhook_secret is not None:
        w = body.webhook_secret.strip()
        new["webhook_secret_enc"] = encrypt_secret(w) if w else ""
    if body.enabled and not (new["key_id"] and new["key_secret_enc"]):
        raise HTTPException(status_code=400, detail="Add the key ID and key secret to switch online payments on")
    await db.settings.update_one({"id": "payments"}, {"$set": {"id": "payments", "razorpay": new, "upi_on_share": body.upi_on_share,
                                                               "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "payments_settings", "settings", "payments", f"Razorpay {'on' if body.enabled else 'off'} · {kid[:12]}")
    from ai_connector import base_url
    return _public(await get_settings(), await base_url(request))


@router.post("/payments/test")
async def test_razorpay(user: dict = Depends(get_current_user)):
    _need(user)
    rz = (await get_settings())["razorpay"]
    if not (rz["key_id"] and rz["key_secret_enc"]):
        raise HTTPException(status_code=400, detail="Save the key ID and secret first")
    await _rz("GET", "/payment_links?count=1", rz)
    return {"ok": True, "mode": "live" if rz["key_id"].startswith("rzp_live_") else "test"}


# ───────────────────────────── recording a payment (shared, idempotent) ─────────────────────────────
async def record_online_payment(doc_id: str, payment_id: str, amount: float, method: str, source: str) -> Optional[dict]:
    """Add one online payment to an invoice / proforma unless it's already there. Returns the updated doc or None."""
    from routes_billing import _r2, _today
    from settling import carries, left_to_pay, settle
    d = await db.billing_docs.find_one({"id": doc_id}, {"_id": 0})
    if not d or not payment_id or amount <= 0:
        return None
    d = await carries(d)                                     # a proforma that became an invoice: the money belongs there
    doc_id = d["id"]
    if any(p.get("reference") == payment_id for p in d.get("payments") or []):
        return None                                          # already recorded (webhook and return both arrived)
    came, amount = amount, _r2(min(amount, 0 if d["status"] == "cancelled" else max(left_to_pay(d), 0)))   # never more than the balance
    if came - amount > 0.005:
        await _paid_too_much(d, payment_id, _r2(came - amount))
    if amount <= 0:
        return None
    p = {"id": str(uuid.uuid4()), "date": _today(), "amount": amount, "method": "upi" if method == "upi" else "card" if method == "card" else "other",
         "reference": payment_id[:80], "note": f"Paid online (Razorpay, {method or 'online'})", "inr_amount": amount, "by": "Razorpay", "at": _now(),
         "online": True, "source": source}
    claimed = await db.billing_docs.update_one({"id": doc_id, "payments.reference": {"$ne": payment_id}},
                                               {"$push": {"payments": p, "history": {"at": _now(), "by": "Razorpay", "event": f"paid online {d['currency']} {amount:,.2f} ({payment_id})"}}})
    if not claimed.modified_count:
        return None   # already recorded (webhook and return both arrived)
    await db.billing_docs.update_one({"id": doc_id}, {"$set": {"updated_at": _now()}})
    d = await settle(doc_id)
    await log_activity({"id": "razorpay", "name": "Razorpay", "role": "system"}, "billing_payment_online", "billing_doc", doc_id,
                       f"{d['number']} · {d['currency']} {amount:,.2f} · {payment_id}")
    try:   # tell the people who look after money
        from messaging import notify, users_with
        who = set(await users_with("billing.manage", d.get("branch_id")))
        if d.get("created_by"):
            who.add(d["created_by"])
        await notify(who, f"Paid online: {d['number']}", f"{d.get('client_name') or (d.get('bill_to') or {}).get('company') or ''} paid ₹{amount:,.0f}",
                     f"/finance/billing/{doc_id}", kind="money", icon="billing")
    except Exception:  # noqa: BLE001 — the payment is saved; only the message failed
        logger.exception("Not sent: the alert about an online payment")
    return d


async def _paid_too_much(d: dict, payment_id: str, extra: float) -> None:
    """More came in online than was due (paid by hand and online, say): nobody should have to find that out from Razorpay's statement. Told once."""
    first = await db.billing_docs.update_one({"id": d["id"], "paid_extra.reference": {"$ne": payment_id}},
                                             {"$push": {"paid_extra": {"reference": payment_id, "amount": extra, "at": _now()},
                                                        "history": {"at": _now(), "by": "Razorpay", "event": f"{d['currency']} {extra:,.2f} more than was due came in online ({payment_id})"}}})
    if not first.modified_count:
        return
    await log_activity({"id": "razorpay", "name": "Razorpay", "role": "system"}, "billing_paid_too_much", "billing_doc", d["id"], f"{d['number']} · {d['currency']} {extra:,.2f} · {payment_id}")
    try:
        from messaging import notify, users_with
        who = set(await users_with("billing.manage", d.get("branch_id"))) | ({d["created_by"]} if d.get("created_by") else set())
        await notify(who, f"Paid more than was due: {d['number']}", f"₹{extra:,.0f} extra came in online ({payment_id}). Refund it in Razorpay, or agree with the client what it's for.",
                     f"/finance/billing/{d['id']}", kind="money", icon="billing")
    except Exception:  # noqa: BLE001 — it's in the document's history
        logger.exception("Not sent: the alert about money that came in twice")


# ───────────────────────────── payment links ─────────────────────────────
async def close_link(d: dict) -> None:
    """The amount changed, or there's nothing to pay here any more: the open Razorpay link must not take the old amount."""
    cur = d.get("pay_link") or {}
    if not cur.get("id") or cur.get("status") != "created":
        return
    rz = await razorpay_ready()
    if rz:
        try:
            await _rz("POST", f"/payment_links/{cur['id']}/cancel", rz, timeout=6)
        except HTTPException as e:       # paid this very moment, or Razorpay is away: what comes in is still recorded on the right document
            logger.warning("Payment link %s of %s stays open: %s", cur["id"], d.get("number"), e.detail)
            return
    await db.billing_docs.update_one({"id": d["id"], "pay_link.id": cur["id"]}, {"$set": {"pay_link.status": "cancelled"}})


async def payment_link_for(d: dict, request: Request) -> dict:
    """The Razorpay link for this document's current balance: reuse the open one, else make a new one."""
    from settling import became, left_to_pay
    from ai_connector import base_url
    rz = await razorpay_ready()
    if not rz:
        raise HTTPException(status_code=400, detail="Online payments aren't switched on")
    if d["type"] not in ("invoice", "proforma") or d["status"] in ("draft", "cancelled") or d.get("currency") != "INR":
        raise HTTPException(status_code=400, detail="Online payment links are for sent invoices and proforma invoices in rupees")
    now_on = await became(d)
    if now_on:
        raise HTTPException(status_code=400, detail=f"This became {now_on['number']}. Pay that one instead.")
    balance = left_to_pay(d)
    if balance <= 0:
        raise HTTPException(status_code=400, detail="Nothing is left to pay on this document")
    paise = int(round(balance * 100))
    cur = d.get("pay_link") or {}
    if cur.get("id") and cur.get("amount") == paise and cur.get("status") == "created":
        return cur
    if cur.get("id") and cur.get("status") == "created":
        try:
            await _rz("POST", f"/payment_links/{cur['id']}/cancel", rz)
        except HTTPException:
            pass
    bt = d.get("bill_to") or {}
    customer = {k: v for k, v in {"name": (bt.get("company") or bt.get("name") or d.get("client_name") or "")[:50],
                                  "email": (bt.get("email") or "").strip(), "contact": re.sub(r"[^\d+]", "", bt.get("phone") or "")}.items() if v}
    base = await base_url(request)
    body = {"amount": paise, "currency": "INR", "accept_partial": False, "reference_id": f"{d['number']}-{secrets.token_hex(2)}"[:40],
            "description": f"{d.get('type_label') or 'Invoice'} {d['number']}"[:2048], "customer": customer,
            "notify": {"sms": False, "email": False}, "reminder_enable": False, "notes": {"doc_id": d["id"], "number": d["number"]},
            "callback_url": f"{base}/app/share/{d['share_token']}?paid=1", "callback_method": "get"}
    r = await _rz("POST", "/payment_links", rz, json=body)
    link = {"id": r["id"], "short_url": r.get("short_url"), "amount": paise, "status": r.get("status", "created"), "reference_id": body["reference_id"], "created_at": _now()}
    await db.billing_docs.update_one({"id": d["id"]}, {"$set": {"pay_link": link}})
    return link


@router.post("/billing/docs/{did}/payment-link")
async def staff_payment_link(did: str, request: Request, user: dict = Depends(get_current_user)):
    if not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="You need billing access to do this")
    from routes_billing import _get
    d = await _get(user, did)
    link = await payment_link_for(d, request)
    await log_activity(user, "payment_link_created", "billing_doc", did, f"{d['number']} · ₹{link['amount'] / 100:,.2f}")
    return link


@router.post("/share/billing/{token}/pay")
async def share_pay(token: str, request: Request):
    from routes_billing import _by_token
    d = await _by_token(token)
    link = await payment_link_for(d, request)
    return {"short_url": link["short_url"]}


class ConfirmIn(BaseModel):
    razorpay_payment_id: str
    razorpay_payment_link_id: str
    razorpay_payment_link_reference_id: str = ""
    razorpay_payment_link_status: str
    razorpay_signature: str


@router.post("/share/billing/{token}/pay/confirm")
async def share_pay_confirm(token: str, body: ConfirmIn):
    """The client came back from Razorpay. Check the signature, then ask Razorpay what was really paid."""
    from routes_billing import _by_token, _share_view
    d = await _by_token(token)
    rz = await razorpay_ready()
    if not rz:
        raise HTTPException(status_code=400, detail="Online payments aren't switched on")
    msg = f"{body.razorpay_payment_link_id}|{body.razorpay_payment_link_reference_id}|{body.razorpay_payment_link_status}|{body.razorpay_payment_id}"
    good = hmac.new(decrypt_secret(rz["key_secret_enc"]).encode(), msg.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, body.razorpay_signature or ""):
        raise HTTPException(status_code=400, detail="This payment confirmation isn't genuine")
    if (d.get("pay_link") or {}).get("id") != body.razorpay_payment_link_id:
        raise HTTPException(status_code=400, detail="This payment is for a different link")
    link = await _rz("GET", f"/payment_links/{body.razorpay_payment_link_id}", rz)
    for p in link.get("payments") or []:
        if p.get("status") == "captured" and p.get("payment_id") == body.razorpay_payment_id:
            await record_online_payment(d["id"], p["payment_id"], (p.get("amount") or 0) / 100, p.get("method") or "", "return")
    await db.billing_docs.update_one({"id": d["id"]}, {"$set": {"pay_link.status": link.get("status", "created")}})
    d = await db.billing_docs.find_one({"id": d["id"]}, {"_id": 0})
    return {"doc": _share_view(d)}


@router.post("/payments/razorpay/webhook", include_in_schema=False)
async def razorpay_webhook(request: Request):
    raw = await request.body()
    rz = (await get_settings())["razorpay"]
    if not rz.get("webhook_secret_enc"):
        raise HTTPException(status_code=400, detail="Webhook secret not set")
    good = hmac.new(decrypt_secret(rz["webhook_secret_enc"]).encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, request.headers.get("x-razorpay-signature", "")):
        raise HTTPException(status_code=400, detail="Bad signature")
    import json
    ev = json.loads(raw or b"{}")
    if ev.get("event") not in ("payment_link.paid", "payment_link.partially_paid"):
        return {"ok": True, "ignored": ev.get("event")}
    plink = ((ev.get("payload") or {}).get("payment_link") or {}).get("entity") or {}
    pay = ((ev.get("payload") or {}).get("payment") or {}).get("entity") or {}
    doc_id = (plink.get("notes") or {}).get("doc_id")
    d = await db.billing_docs.find_one({"id": doc_id}, {"_id": 0, "id": 1}) if doc_id else None      # also for a link that a newer one replaced
    if not d:
        d = await db.billing_docs.find_one({"pay_link.id": plink.get("id")}, {"_id": 0, "id": 1})
    if not d:
        return {"ok": True, "ignored": "unknown link"}
    await record_online_payment(d["id"], pay.get("id") or "", (pay.get("amount") or 0) / 100, pay.get("method") or "", "webhook")
    await db.billing_docs.update_one({"id": d["id"], "pay_link.id": plink.get("id")}, {"$set": {"pay_link.status": plink.get("status") or "paid"}})
    return {"ok": True}


# ───────────────────────────── UPI on the share link ─────────────────────────────
def upi_uri(upi_id: str, payee: str, amount: float, note: str) -> str:
    from urllib.parse import quote
    return f"upi://pay?pa={quote(upi_id)}&pn={quote(payee[:40])}&am={amount:.2f}&cu=INR&tn={quote(note[:60])}"


@router.get("/share/billing/{token}/pay-options")
async def share_pay_options(token: str):
    from routes_billing import _by_token, company_profile
    from settling import became, left_to_pay
    d = await _by_token(token)
    s = await get_settings()
    balance = left_to_pay(d) if d["type"] in ("invoice", "proforma") else 0
    open_ = d["type"] in ("invoice", "proforma") and d["status"] not in ("draft", "cancelled") and balance > 0 and d.get("currency") == "INR" and not await became(d)
    co = await company_profile()
    upi = (co.get("upi_id") or "").strip() if s["upi_on_share"] else ""
    return {"balance": balance if open_ else 0, "currency": d.get("currency"), "can_pay": open_,
            "upi": upi_uri(upi, co.get("trade_name") or co.get("legal_name") or "Dotindot", balance, d["number"]) if (open_ and upi) else "",
            "upi_id": upi if open_ else "", "online": bool(open_ and await razorpay_ready())}


@router.get("/share/billing/{token}/upi.svg")
async def share_upi_qr(token: str):
    from qrsvg import qr_svg
    o = await share_pay_options(token)
    if not o["upi"]:
        raise HTTPException(status_code=404, detail="No UPI payment for this document")
    return Response(qr_svg(o["upi"]), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


# ───────────────────────────── signed quotations (esign.py) ─────────────────────────────
class QuotesIn(BaseModel):
    auto_project: bool = True
    require_signature: bool = True


@router.get("/payments/quotes")
async def quotes_settings(user: dict = Depends(get_current_user)):
    _need(user)
    from esign import quote_settings
    return await quote_settings()


@router.put("/payments/quotes")
async def save_quotes_settings(body: QuotesIn, user: dict = Depends(get_current_user)):
    _need(user)
    from esign import quote_settings
    await db.settings.update_one({"id": "quotes"}, {"$set": {"id": "quotes", **body.model_dump(), "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "quote_settings", "settings", "quotes", f"auto project {'on' if body.auto_project else 'off'} · signature {'required' if body.require_signature else 'optional'}")
    return await quote_settings()
