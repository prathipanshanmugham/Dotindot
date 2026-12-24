"""v4.1 E-signature on quotations — the client signs on the share link (or in the client portal) and the signed
quotation becomes a project.

  • The client types their name, signs with a finger or mouse (or types their signature), ticks "I accept" and
    signs. Kept with the quotation: the signature image, name, email, designation, time, IP address, device and a
    SHA-256 fingerprint of what they signed (number, date, lines, totals, terms) — shown on the PDF too.
    This is a simple electronic signature (acceptance record), not an Aadhaar eSign.
  • Signing makes the client (from the lead or the billing details) if there isn't one yet, marks the lead won, and
    creates a project for the quotation's value — unless Settings → Messages & payments says not to.
"""
import logging
import base64
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request

from auth import client_ip, log_activity
from database import db

logger = logging.getLogger(__name__)

MAX_SIG_BYTES = 150_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def fingerprint(d: dict) -> str:
    what = {"number": d.get("number"), "date": d.get("date"), "currency": d.get("currency"), "total": d.get("total"),
            "bill_to": {k: (d.get("bill_to") or {}).get(k) for k in ("name", "company", "gstin")},
            "items": [{k: it.get(k) for k in ("description", "details", "sac", "qty", "unit_price", "discount_pct", "tax_rate")} for it in d.get("items") or []],
            "terms": [t.get("text") for t in d.get("terms") or []]}
    return hashlib.sha256(json.dumps(what, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def clean_signature(data_url: Optional[str]) -> str:
    if not data_url or not data_url.startswith("data:image/png;base64,"):
        raise HTTPException(status_code=400, detail="Sign in the box first")
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="That signature couldn't be read — try again")
    if not raw.startswith(b"\x89PNG") or len(raw) > MAX_SIG_BYTES or len(raw) < 200:
        raise HTTPException(status_code=400, detail="That signature couldn't be read — try again")
    return data_url


async def quote_settings() -> dict:
    d = await db.settings.find_one({"id": "quotes"}, {"_id": 0}) or {}
    return {"auto_project": d.get("auto_project", True), "require_signature": d.get("require_signature", True)}


async def sign_quote(d: dict, name: str, email: str, designation: str, signature: Optional[str], method: str, via: str, request: Optional[Request],
                     note: str = "") -> dict:
    """Record the acceptance once (atomically). Returns the updated quotation."""
    if d["type"] != "quotation":
        raise HTTPException(status_code=400, detail="Only quotations can be signed")
    if d["status"] == "accepted":
        return d
    if d["status"] != "sent":
        raise HTTPException(status_code=400, detail="This quotation is no longer open")
    name = (name or "").strip()[:80]
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Type your full name")
    cfg = await quote_settings()
    sig = clean_signature(signature) if (signature or cfg["require_signature"]) else ""
    who = name + (f" <{email.strip()[:120]}>" if email else "")
    record = {"name": name, "email": (email or "").strip()[:120], "designation": (designation or "").strip()[:80], "image": sig,
              "method": method if method in ("drawn", "typed") else "drawn", "signed_at": _now(), "via": via,
              "ip": client_ip(request) if request else "", "device": ((request.headers.get("user-agent") if request else "") or "")[:200],
              "fingerprint": fingerprint(d)}
    sets = {"status": "accepted", "accepted_at": record["signed_at"], "accepted_by": who, "accepted_ip": record["ip"], "signature": record}
    hist = {"at": record["signed_at"], "by": who, "event": f"signed electronically ({'share link' if via == 'share' else 'client portal'})", "note": (note or "")[:300]}
    claimed = await db.billing_docs.find_one_and_update({"id": d["id"], "status": "sent"}, {"$set": sets, "$push": {"history": hist}})
    if not claimed:
        fresh = await db.billing_docs.find_one({"id": d["id"]}, {"_id": 0})
        if fresh and fresh["status"] == "accepted":
            return fresh
        raise HTTPException(status_code=400, detail="This quotation is no longer open")
    d = {**d, **sets}
    await db.notifications_outbox.insert_one({"id": str(uuid.uuid4()), "kind": "billing", "title": f"{d['number']} signed by {who}", "doc_id": d["id"], "at": _now(), "seen": False})
    project = None
    if cfg["auto_project"]:
        try:
            project = await project_from_quote(d, name)
        except Exception as e:   # a project problem must never lose the signature
            await db.billing_docs.update_one({"id": d["id"]}, {"$push": {"history": {"at": _now(), "by": "dotindot", "event": f"project not created: {str(e)[:120]}"}}})
    try:
        from messaging import notify, users_with
        who_ids = set(await users_with("billing.manage", d.get("branch_id")))
        if d.get("created_by"):
            who_ids.add(d["created_by"])
        await notify(who_ids, f"Quotation signed: {d['number']}", f"{name} accepted {d.get('currency', 'INR')} {(d.get('total') or 0):,.0f}" +
                     (" — project created" if project else ""), f"/finance/billing/{d['id']}", kind="money", icon="billing")
    except Exception:  # noqa: BLE001 — the work is saved; only the message failed
        logger.exception("Not sent: the alert that a quotation was signed")
    return await db.billing_docs.find_one({"id": d["id"]}, {"_id": 0})


async def _client_for(d: dict) -> dict:
    """The quotation's client, or a new one made from the lead / billing details."""
    from locations_util import valid_branch
    from routes_clients import normalize_client
    if d.get("client_id"):
        c = await db.clients.find_one({"id": d["client_id"]}, {"_id": 0})
        if c:
            return c
    lead = await db.leads.find_one({"id": d["lead_id"]}, {"_id": 0}) if d.get("lead_id") else None
    if lead and lead.get("converted_client_id") and lead["converted_client_id"] != "__converting__":
        c = await db.clients.find_one({"id": lead["converted_client_id"]}, {"_id": 0})
        if c:
            return c
    bt = d.get("bill_to") or {}
    company = (bt.get("company") or (lead or {}).get("company") or bt.get("name") or (lead or {}).get("name") or "").strip()
    if len(company) < 2:
        raise ValueError("no company name on the quotation")
    contact = {"name": bt.get("name") or (lead or {}).get("name") or company, "email": bt.get("email") or (lead or {}).get("contact_email", ""),
               "phone": bt.get("phone") or (lead or {}).get("contact_phone", ""), "role": "Main contact"}
    now = _now()
    cdoc = normalize_client({"name": company, "company": company, "industry": "other", "service_type": "web_dev", "size": "small", "status": "active",
                             "retainer": False, "region": "", "state": "", "city": bt.get("city") or (lead or {}).get("city", ""), "google_drive_link": "",
                             "contacts": [contact], "domain_hosting": None, "contracts": [], "credentials": [], "currency": d.get("currency") or "INR",
                             "notes": f"Created when {d['number']} was signed."})
    cdoc["branch_id"] = await valid_branch(d.get("branch_id")) or (lead or {}).get("branch_id") or None
    cdoc.update({"id": str(uuid.uuid4()), "created_at": now, "updated_at": now, "created_by": d.get("created_by")})
    await db.clients.insert_one(dict(cdoc))
    if lead:
        await db.leads.update_one({"id": lead["id"]}, {"$set": {"converted_client_id": cdoc["id"], "converted_at": now}})
    return cdoc


async def project_from_quote(d: dict, signer: str) -> Optional[dict]:
    from revenue import SERVICES, billing_summary, infer_service
    from routes_projects import _set_location_text
    if d.get("project_id") and await db.projects.find_one({"id": d["project_id"]}, {"_id": 0, "id": 1}):
        return None
    client = await _client_for(d)
    now = _now()
    first = next((it.get("description") for it in d.get("items") or [] if it.get("description")), "")
    name = (d.get("title") or "").strip() or f"{client['name']} — {first or 'project'}"
    service = next((s for s in d.get("service_tags") or [] if s in SERVICES), "") or infer_service(name, first)
    value = float(d.get("taxable") or d.get("subtotal") or 0) * float(d.get("fx_rate") or 1) if d.get("currency") != "INR" else float(d.get("taxable") or d.get("subtotal") or 0)
    p = {"id": str(uuid.uuid4()), "kind": "client", "client_id": client["id"], "branch_id": client.get("branch_id") or d.get("branch_id") or None,
         "name": name[:160], "description": f"From quotation {d['number']}, signed by {signer} on {now[:10]}.", "status": "kickoff",
         "start_date": now[:10], "end_date": None, "budget": round(value, 2), "currency": "INR", "milestones": [],
         "deliverables": [{"id": str(uuid.uuid4()), "item": (it.get("description") or "")[:200], "done": False} for it in (d.get("items") or [])[:20] if it.get("description")],
         "team_member_ids": [d["created_by"]] if d.get("created_by") else [], "location": "", "cost_allocation": 0, "service": service,
         "billing_type": "one_time", "recurring_amount": 0, "billing_cycle": "monthly", "source_quote_id": d["id"], "source_quote_number": d["number"],
         "created_at": now, "updated_at": now, "created_by": d.get("created_by")}
    await _set_location_text(p)
    await db.projects.insert_one(dict(p))
    await db.billing_docs.update_one({"id": d["id"]}, {"$set": {"project_id": p["id"], "client_id": client["id"], "client_name": client["name"]},
                                                        "$push": {"history": {"at": now, "by": "dotindot", "event": f"project created: {p['name']}"}}})
    if d.get("lead_id"):
        lead = await db.leads.find_one({"id": d["lead_id"]}, {"_id": 0, "stage": 1})
        if lead and lead.get("stage") not in ("won", "lost"):
            await db.leads.update_one({"id": d["lead_id"]}, {"$set": {"stage": "won", "updated_at": now},
                                                             "$push": {"stage_history": {"stage": "won", "at": now, "by": "client e-signature"}}})
    await log_activity({"id": "esign", "name": "Client e-signature", "role": "system"}, "project_created", "project", p["id"], f"{p['name']} (from {d['number']})")
    return {**p, **billing_summary(p)}
