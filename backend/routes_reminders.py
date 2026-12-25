"""v4.1 Automatic reminders.

  • Invoices: every morning (10:00 India time) clients with an unpaid invoice get a polite reminder — a few days
    before it's due, on the due date, then every N days while it's overdue (up to a limit). By email (with the PDF
    and a "View & pay" link) and/or WhatsApp (an approved template). Each invoice can be switched off, and the team
    can send one now from the invoice page. Without WhatsApp set up, the team gets a one-tap WhatsApp message instead.
  • Follow-ups: every morning (09:00 India time) each lead owner gets one alert with their follow-ups due today and
    any that are overdue — on their phone and by email.

Settings → Messages & payments → Reminders (permission `integrations`).
"""
import logging
import os
import re
from datetime import date, datetime, timezone
from html import escape
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from auth import get_current_user, log_activity
from database import db
from clock import ist_today
from permissions import has_permission
from settling import left_to_pay

router = APIRouter()
logger = logging.getLogger(__name__)

DEFAULTS = {"invoices": {"enabled": True, "before_due_days": 3, "on_due": True, "overdue_every_days": 7, "max_overdue": 4,
                         "email": True, "whatsapp": True, "attach_pdf": True},
            "followups": {"enabled": True, "email": True, "push": True}}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def nice_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso[:10]).strftime("%-d %b %Y")
    except Exception:
        return iso or ""


def inr(v: float, currency: str = "INR") -> str:
    from routes_billing import _money, CURRENCIES
    if currency and currency != "INR":
        return f"{CURRENCIES.get(currency, {}).get('symbol', currency)} {_money(v, currency)}"
    return "₹" + _money(v, "INR")


async def get_settings() -> dict:
    d = await db.settings.find_one({"id": "reminders"}, {"_id": 0}) or {}
    return {k: {**v, **(d.get(k) or {})} for k, v in DEFAULTS.items()}


async def public_base() -> str:
    """The address links in messages point to: PUBLIC_BASE_URL, else the address the app was last used at."""
    from ai_connector import clean_public_url
    env = clean_public_url(os.environ.get("PUBLIC_BASE_URL"))
    if env:
        return env
    s = await db.settings.find_one({"id": "public_url"}, {"_id": 0}) or {}
    return s.get("url") or "https://dotindot.in"


async def remember_base(request: Request):
    """Called from signed-in requests so scheduled messages know the public address (only a real, public https host)."""
    from ai_connector import base_url, is_local_host
    try:
        b = await base_url(request)
        host = b.split("://", 1)[-1].split("/")[0].split(":")[0]
        if b.startswith("https://") and not is_local_host(host):
            await db.settings.update_one({"id": "public_url"}, {"$set": {"id": "public_url", "url": b}}, upsert=True)
    except Exception:  # noqa: BLE001
        logger.exception("The public address wasn't saved")


# ───────────────────────────── invoice reminders ─────────────────────────────
def reminder_stage(d: dict, cfg: dict, today: date) -> Optional[str]:
    """before | due | overdue — or None when today isn't a reminder day for this invoice."""
    if d.get("type") != "invoice" or d.get("status") not in ("sent", "part_paid", "overdue") or d.get("reminders_off"):
        return None
    if not d.get("due_date") or left_to_pay(d) <= 0:
        return None
    if (d.get("last_reminder_on") or "") == today.isoformat():
        return None
    due = date.fromisoformat(d["due_date"])
    days = (due - today).days
    if days > 0:
        return "before" if days == int(cfg.get("before_due_days") or 0) else None
    if days == 0:
        return "due" if cfg.get("on_due", True) else None
    late = -days
    every = max(1, int(cfg.get("overdue_every_days") or 7))
    sent_overdue = sum(1 for r in d.get("reminders") or [] if r.get("stage") == "overdue" and r.get("status") == "sent")
    if late % every == 0 and sent_overdue < int(cfg.get("max_overdue") or 0):
        return "overdue"
    return None


async def reminder_message(d: dict, stage: str) -> dict:
    from routes_billing import company_profile
    co = await company_profile()
    company = co.get("trade_name") or co.get("legal_name") or "Dotindot Creative"
    bt = d.get("bill_to") or {}
    name = (bt.get("name") or bt.get("company") or d.get("client_name") or "there").split(" ")[0] if bt.get("name") else (bt.get("company") or d.get("client_name") or "there")
    bal = left_to_pay(d)
    amt = inr(bal, d.get("currency") or "INR")
    link = f"{await public_base()}/app/share/{d['share_token']}"
    due = nice_date(d.get("due_date") or "")
    if stage == "new":
        what = "proforma invoice" if d.get("type") == "proforma" else "invoice"
        subject, lead = f"{what.capitalize()} {d['number']} from {company}: {amt}", f"{what} {d['number']} for {amt}{' (' + d['title'] + ')' if d.get('title') else ''}. It's due on {due}."
    elif stage == "before":
        subject, lead = f"Reminder: {d['number']} — {amt} due on {due}", f"a friendly reminder that invoice {d['number']} for {amt} is due on {due}."
    elif stage == "due":
        subject, lead = f"Due today: {d['number']} — {amt}", f"invoice {d['number']} for {amt} is due today ({due})."
    else:
        late = (ist_today() - date.fromisoformat(d["due_date"])).days
        subject, lead = f"Overdue: {d['number']} — {amt} ({late} days)", f"invoice {d['number']} for {amt} was due on {due} and is now {late} days overdue."
    first = "Here is" if stage == "new" else "This is"
    after = ("If anything on it isn't right, just reply to this message." if stage == "new" else
             "If you've already paid, thank you — please ignore this message or reply with the payment reference.")
    text = f"Hello {name},\n\n{first} {lead}\n\nView and pay: {link}\n\n{after}\n\nRegards,\n{company}"
    html = (f"<p>Hello {escape(name)},</p><p>{first} {escape(lead)}</p>"
            f"<p><a href=\"{link}\" style=\"display:inline-block;background:#F26B21;color:#fff;text-decoration:none;padding:10px 18px;border-radius:10px;font-weight:700\">View &amp; pay {amt}</a></p>"
            f"<p style=\"color:#6b7280\">{after}</p><p>Regards,<br>{escape(company)}</p>")
    wa_text = f"Hello {name}, {first.lower()} {lead} View and pay: {link} — {company}"
    return {"subject": subject, "title": {"new": "Your invoice", "overdue": "Payment overdue"}.get(stage, "Payment reminder"), "text": text, "html": html,
            "wa_text": wa_text, "wa_params": [name, d["number"], amt, due, link], "link": link, "email": (bt.get("email") or "").strip(),
            "phone": bt.get("phone") or "", "balance": bal}


async def _client_contacts(d: dict) -> dict:
    """The invoice's own email / phone, else the client's main contact."""
    bt = dict(d.get("bill_to") or {})
    if (not bt.get("email") or not bt.get("phone")) and d.get("client_id"):
        c = await db.clients.find_one({"id": d["client_id"]}, {"_id": 0, "contacts": 1}) or {}
        for ct in c.get("contacts") or []:
            bt["email"] = bt.get("email") or ct.get("email") or ""
            bt["phone"] = bt.get("phone") or ct.get("phone") or ""
    return bt


async def send_invoice_reminder(d: dict, stage: str, channels: List[str], by: str = "Reminders") -> dict:
    from messaging import send_email, send_whatsapp_template, get_settings as msg_settings, wa_link
    from routes_billing import build_doc_pdf, company_profile
    d = {**d, "bill_to": await _client_contacts(d)}
    m = await reminder_message(d, stage)
    ms = await msg_settings()
    cfg = (await get_settings())["invoices"]
    results = []
    if "email" in channels:
        att = None
        if cfg.get("attach_pdf", True):
            try:
                att = [(f"{d['number'].replace('/', '-')}.pdf", build_doc_pdf(d, await company_profile()), "application/pdf")]
            except Exception:
                att = None
        results.append(await send_email(m["email"], m["subject"], m["title"], m["html"], m["text"], kind="invoice_reminder", ref_id=d["id"],
                                         attachments=att, by=by, settings=ms))
    if "whatsapp" in channels:
        results.append(await send_whatsapp_template(m["phone"], ms["whatsapp"]["templates"].get("invoice_reminder") or "", m["wa_params"],
                                                    kind="invoice_reminder", ref_id=d["id"], by=by, settings=ms))
    sent = [r for r in results if r["status"] == "sent"]
    entries = [{"at": _now(), "stage": stage, "channel": r["channel"], "to": r["to"], "status": r["status"], "error": r.get("error", ""), "by": by} for r in results]
    sets = {"reminders": (d.get("reminders") or []) + entries}
    if sent:
        sets["last_reminder_on"] = ist_today().isoformat()
    hist = [{"at": _now(), "by": by, "event": f"reminder sent by {r['channel']} to {r['to']}"} for r in sent]
    await db.billing_docs.update_one({"id": d["id"]}, {"$set": sets, "$push": {"history": {"$each": hist}}} if hist else {"$set": sets})
    return {"results": results, "sent": len(sent), "wa_link": wa_link(m["phone"], m["wa_text"]), "message": m}


async def run_invoice_reminders(trigger: str = "scheduled") -> dict:
    today = ist_today()
    if trigger == "scheduled":
        claimed = await db.job_runs.update_one({"id": f"invoice_reminders:{today}"}, {"$setOnInsert": {"id": f"invoice_reminders:{today}", "at": _now()}}, upsert=True)
        if not claimed.upserted_id:
            return {"skipped": "already ran today"}
    cfg = (await get_settings())["invoices"]
    if not cfg["enabled"]:
        return {"sent": 0, "off": True}
    from messaging import get_settings as msg_settings
    ms = await msg_settings()
    ready = {"email": bool(ms["email"]["enabled"] and ms["email"]["host"] and ms["email"]["from_email"]),
             "whatsapp": bool(ms["whatsapp"]["enabled"] and ms["whatsapp"].get("token_enc") and ms["whatsapp"]["templates"].get("invoice_reminder"))}
    channels = [c for c in ("email", "whatsapp") if cfg.get(c) and ready[c]]
    if not channels:   # nothing set up yet: don't fill invoices with "skipped" entries every morning
        return {"sent": 0, "not_set_up": True}
    out = {"checked": 0, "sent": 0, "invoices": []}
    async for d in db.billing_docs.find({"type": "invoice", "status": {"$in": ["sent", "part_paid", "overdue"]}, "reminders_off": {"$ne": True}}, {"_id": 0}):
        out["checked"] += 1
        stage = reminder_stage(d, cfg, today)
        if not stage:
            continue
        r = await send_invoice_reminder(d, stage, channels)
        out["sent"] += r["sent"]
        out["invoices"].append({"number": d["number"], "stage": stage, "sent": r["sent"]})
    return out


# ───────────────────────────── follow-up reminders (to our own team) ─────────────────────────────
OPEN_STAGES = ["new", "contacted", "qualified", "proposal", "negotiation"]


async def run_followup_reminders(trigger: str = "scheduled") -> dict:
    from messaging import notify, send_email, get_settings as msg_settings
    today = ist_today().isoformat()
    if trigger == "scheduled":
        claimed = await db.job_runs.update_one({"id": f"followup_reminders:{today}"}, {"$setOnInsert": {"id": f"followup_reminders:{today}", "at": _now()}}, upsert=True)
        if not claimed.upserted_id:
            return {"skipped": "already ran today"}
    cfg = (await get_settings())["followups"]
    if not cfg["enabled"]:
        return {"people": 0, "off": True}
    by_owner = {}
    async for l in db.leads.find({"stage": {"$in": OPEN_STAGES}, "follow_up_date": {"$ne": None, "$lte": today}, "owner_id": {"$nin": [None, ""]}},
                                 {"_id": 0, "id": 1, "name": 1, "company": 1, "follow_up_date": 1, "owner_id": 1, "contact_phone": 1}):
        by_owner.setdefault(l["owner_id"], []).append(l)
    ms = await msg_settings()
    base = await public_base()
    people = 0
    for owner, leads in by_owner.items():
        u = await db.users.find_one({"id": owner, "is_active": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1, "email": 1})
        if not u:
            continue
        leads.sort(key=lambda x: x["follow_up_date"])
        due = [l for l in leads if l["follow_up_date"] == today]
        late = [l for l in leads if l["follow_up_date"] < today]
        title = f"{len(leads)} follow-up{'s' if len(leads) > 1 else ''} today" + (f" ({len(late)} overdue)" if late else "")
        body = ", ".join((l.get("company") or l["name"]) for l in leads[:4]) + (" …" if len(leads) > 4 else "")
        link = f"/sales/leads/{leads[0]['id']}" if len(leads) == 1 else "/sales?tab=followups"
        if cfg.get("push", True):
            await notify([owner], title, body, link, kind="leads", icon="followup", background=False, topic="followups")
        if cfg.get("email", True) and ms["email"]["enabled"]:
            rows = "".join(f"<li><a href=\"{base}/app/sales/leads/{l['id']}\">{escape(l.get('company') or l['name'])}</a> — "
                           f"{'due today' if l['follow_up_date'] == today else 'was due ' + nice_date(l['follow_up_date'])}</li>" for l in leads)
            text = "\n".join(f"- {l.get('company') or l['name']}: {'due today' if l['follow_up_date'] == today else 'was due ' + nice_date(l['follow_up_date'])}" for l in leads)
            await send_email(u.get("email") or "", title, "Your follow-ups", f"<p>Good morning {escape(u['name'].split(' ')[0])},</p><ul>{rows}</ul>",
                             f"Good morning {u['name'].split(' ')[0]},\n\n{text}\n\n{base}/app/sales", kind="followup_digest", ref_id=owner, settings=ms)
        people += 1
    return {"people": people, "leads": sum(len(v) for v in by_owner.values())}


# ───────────────────────────── API ─────────────────────────────
class InvoiceCfg(BaseModel):
    enabled: bool = True
    before_due_days: int = Field(3, ge=0, le=30)
    on_due: bool = True
    overdue_every_days: int = Field(7, ge=1, le=60)
    max_overdue: int = Field(4, ge=0, le=20)
    email: bool = True
    whatsapp: bool = True
    attach_pdf: bool = True


class FollowupCfg(BaseModel):
    enabled: bool = True
    email: bool = True
    push: bool = True


class ReminderSettingsIn(BaseModel):
    invoices: InvoiceCfg
    followups: FollowupCfg


class RemindIn(BaseModel):
    channels: List[str] = ["email", "whatsapp"]


class OffIn(BaseModel):
    off: bool


def _need(user):
    if not has_permission(user, "integrations"):
        raise HTTPException(status_code=403, detail="Only people with Messages & payments access can do this")


@router.get("/reminders/settings")
async def reminder_settings(user: dict = Depends(get_current_user)):
    _need(user)
    return await get_settings()


@router.put("/reminders/settings")
async def save_reminder_settings(body: ReminderSettingsIn, request: Request, user: dict = Depends(get_current_user)):
    _need(user)
    data = body.model_dump()
    await db.settings.update_one({"id": "reminders"}, {"$set": {"id": "reminders", **data, "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await remember_base(request)
    await log_activity(user, "reminder_settings", "settings", "reminders",
                       f"invoices {'on' if data['invoices']['enabled'] else 'off'} · follow-ups {'on' if data['followups']['enabled'] else 'off'}")
    return await get_settings()


@router.get("/reminders/today")
async def reminders_today(request: Request, user: dict = Depends(get_current_user)):
    """Invoices that get a reminder today, with a one-tap WhatsApp message for each (handy when WhatsApp isn't connected)."""
    if not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="You need billing access to see this")
    await remember_base(request)
    from messaging import wa_link
    from permissions import scoped_client_ids
    cfg = (await get_settings())["invoices"]
    scope = await scoped_client_ids(user)
    today = ist_today()
    out = []
    async for d in db.billing_docs.find({"type": "invoice", "status": {"$in": ["sent", "part_paid", "overdue"]}}, {"_id": 0}):
        if scope is not None and d.get("client_id") and d["client_id"] not in scope:
            continue
        stage = reminder_stage({**d, "last_reminder_on": None}, cfg, today)
        if not stage and not (d.get("due_date") and d["due_date"] < today.isoformat() and left_to_pay(d) > 0 and not d.get("reminders_off")):
            continue
        d2 = {**d, "bill_to": await _client_contacts(d)}
        m = await reminder_message(d2, stage or "overdue")
        out.append({"id": d["id"], "number": d["number"], "client_name": d.get("client_name") or (d.get("bill_to") or {}).get("company") or "",
                    "balance": m["balance"], "due_date": d.get("due_date"), "stage": stage or "overdue", "scheduled": bool(stage),
                    "sent_today": d.get("last_reminder_on") == today.isoformat(), "email": m["email"], "phone": m["phone"],
                    "wa_link": wa_link(m["phone"], m["wa_text"])})
    out.sort(key=lambda r: r["due_date"] or "")
    return {"items": out, "settings": cfg}


@router.get("/billing/docs/{did}/reminder")
async def reminder_preview(did: str, request: Request, user: dict = Depends(get_current_user)):
    if not has_permission(user, "billing"):
        raise HTTPException(status_code=403, detail="You need billing access to see this")
    from routes_billing import _get
    from messaging import wa_link, get_settings as msg_settings
    await remember_base(request)
    d = await _get(user, did)
    if d["type"] != "invoice":
        raise HTTPException(status_code=400, detail="Reminders are for invoices")
    d2 = {**d, "bill_to": await _client_contacts(d)}
    stage = "before" if (d.get("due_date") or "9999") > ist_today().isoformat() else "due" if d.get("due_date") == ist_today().isoformat() else "overdue"
    m = await reminder_message(d2, stage)
    ms = await msg_settings()
    return {"stage": stage, "subject": m["subject"], "text": m["text"], "email": m["email"], "phone": m["phone"], "wa_link": wa_link(m["phone"], m["wa_text"]),
            "email_ready": bool(ms["email"]["enabled"] and ms["email"]["host"] and ms["email"]["from_email"]),
            "whatsapp_ready": bool(ms["whatsapp"]["enabled"] and ms["whatsapp"].get("token_enc") and ms["whatsapp"]["templates"].get("invoice_reminder")),
            "reminders": d.get("reminders") or [], "reminders_off": bool(d.get("reminders_off")), "balance": m["balance"]}


@router.post("/billing/docs/{did}/remind")
async def remind_now(did: str, body: RemindIn, request: Request, user: dict = Depends(get_current_user)):
    if not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="You need billing access to do this")
    from routes_billing import _get
    await remember_base(request)
    d = await _get(user, did)
    if d["type"] != "invoice" or d["status"] in ("draft", "cancelled", "paid") or left_to_pay(d) <= 0:
        raise HTTPException(status_code=400, detail="Reminders go out for sent invoices with something left to pay")
    channels = [c for c in body.channels if c in ("email", "whatsapp")]
    if not channels:
        raise HTTPException(status_code=400, detail="Choose email, WhatsApp or both")
    stage = "before" if (d.get("due_date") or "9999") > ist_today().isoformat() else "due" if d.get("due_date") == ist_today().isoformat() else "overdue"
    r = await send_invoice_reminder(d, stage, channels, by=user["name"])
    await log_activity(user, "invoice_reminder_sent", "billing_doc", did, f"{d['number']} · {', '.join(x['channel'] + ' ' + x['status'] for x in r['results'])}")
    return {"results": r["results"], "sent": r["sent"], "wa_link": r["wa_link"]}


@router.put("/billing/docs/{did}/reminders")
async def reminders_switch(did: str, body: OffIn, user: dict = Depends(get_current_user)):
    if not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="You need billing access to do this")
    from routes_billing import _get
    d = await _get(user, did)
    await db.billing_docs.update_one({"id": did}, {"$set": {"reminders_off": body.off},
                                                   "$push": {"history": {"at": _now(), "by": user["name"], "event": "automatic reminders " + ("off" if body.off else "on")}}})
    await log_activity(user, "invoice_reminders_switch", "billing_doc", did, f"{d['number']} · {'off' if body.off else 'on'}")
    return {"reminders_off": body.off}


@router.post("/reminders/run")
async def run_now(user: dict = Depends(get_current_user)):
    """Super admins can run today's reminders now (the scheduled run still happens once a day)."""
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can run reminders by hand")
    from plans import run_plans
    from routes_digest import run_daily_summaries
    return {"plans": await run_plans("manual"), "invoices": await run_invoice_reminders("manual"), "followups": await run_followup_reminders("manual"),
            "summaries": await run_daily_summaries("manual")}
