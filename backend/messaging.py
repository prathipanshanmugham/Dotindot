"""v4.1 Messages: email (your own SMTP), WhatsApp (Meta's WhatsApp Cloud API), phone alerts (Web Push) and the
in-app inbox that sits in the bell.

Settings → Messages & payments (permission `integrations`): the SMTP login and the WhatsApp token are encrypted at
rest and never shown again (only "saved" and the last 4 characters). Every send is written to db.message_log.

Everything that tells people something goes through `notify()`: it puts the item in the person's bell (db.inbox)
and sends a phone alert to each device they switched alerts on for — if that kind of alert is on for them.
"""
import asyncio
import json
import logging
import os
import re
import smtplib
import ssl
import uuid
from datetime import datetime, timezone, timedelta
from html import escape
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import List, Optional, Iterable

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from auth import get_current_user, log_activity, encrypt_secret, decrypt_secret
from database import db
from permissions import branch_scope, has_permission
from plain import plain_error
import webpush

logger = logging.getLogger(__name__)
router = APIRouter()

WHATSAPP_API = (os.environ.get("WHATSAPP_API_BASE") or "https://graph.facebook.com").rstrip("/")

# What a person can switch phone alerts on / off for (Settings → Phone alerts)
ALERT_KINDS = {
    "approvals": "Approvals — leave, expenses and password views waiting for you, and answers to your requests",
    "leads": "Leads — a lead given to you, and follow-ups due today",
    "tasks": "Tasks — work given to you (projects and Team chat) and follow-ups when they're due",
    "money": "Money — invoices paid online, quotations signed, and AI credits that run low",
    "summary": "Morning summary (Location CEOs)",
    "infra": "Domains & hosting — sites that are down, renewals, SSL, backups and security",
    "chat": "Team chat — direct messages, @mentions and meetings (choose more or less in Team chat)",
    "whatsapp": "WhatsApp — a client or a new person waits for your answer",
}

DEFAULTS = {
    "email": {"enabled": False, "host": "", "port": 587, "security": "starttls", "username": "", "password_enc": "", "password_hint": "",
              "from_name": "Dotindot Creative", "from_email": "", "reply_to": ""},
    "whatsapp": {"enabled": False, "phone_number_id": "", "business_id": "", "token_enc": "", "token_hint": "", "api_version": "v25.0", "language": "en",
                 "templates": {"invoice_reminder": "", "new_invoice": "", "approval_request": "", "welcome_form": "", "lead_hello": "", "followup_reminder": ""}},
    "push": {"enabled": True, "subject": "mailto:hello@dotindot.in"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _need(user, write=False):
    if not has_permission(user, "integrations"):
        raise HTTPException(status_code=403, detail="Only people with Messages & payments access can do this")


async def get_settings() -> dict:
    d = await db.settings.find_one({"id": "messaging"}, {"_id": 0}) or {}
    out = {}
    for k, v in DEFAULTS.items():
        out[k] = {**v, **(d.get(k) or {})}
        if k == "whatsapp":
            out[k]["templates"] = {**v["templates"], **((d.get(k) or {}).get("templates") or {})}
    return out


def public_settings(s: dict) -> dict:
    e, w = dict(s["email"]), dict(s["whatsapp"])
    e["password_set"] = bool(e.pop("password_enc", ""))
    w["token_set"] = bool(w.pop("token_enc", ""))
    e["ready"] = bool(e["enabled"] and e["host"] and e["from_email"])
    w["ready"] = bool(w["enabled"] and w["phone_number_id"] and w["token_set"])
    return {"email": e, "whatsapp": w, "push": s["push"]}


# ───────────────────────────── email ─────────────────────────────
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(v: str) -> bool:
    return bool(v and EMAIL_RE.match(v.strip()))


def _wrap_html(title: str, body_html: str, company: str) -> str:
    title, company = escape(title), escape(company)              # names people typed; the body is ours
    return f"""<!doctype html><html><body style="margin:0;background:#f6f6f6;font-family:Arial,Helvetica,sans-serif;color:#1f2937">
<div style="max-width:560px;margin:0 auto;padding:24px 16px">
<div style="background:#ffffff;border:1px solid #eee;border-radius:14px;padding:24px">
<div style="font-size:18px;font-weight:700;color:#F26B21;margin-bottom:12px">{company}</div>
<div style="font-size:16px;font-weight:700;margin-bottom:10px">{title}</div>
<div style="font-size:14px;line-height:1.6">{body_html}</div>
</div>
<div style="font-size:11px;color:#9ca3af;text-align:center;margin-top:12px">Sent by {company} via dotindot</div>
</div></body></html>"""


def _smtp_send(cfg: dict, password: str, msg: EmailMessage):
    host, port = cfg["host"], int(cfg.get("port") or 587)
    ctx = ssl.create_default_context()
    if cfg.get("security") == "ssl":
        s = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=20)
        s.ehlo()
        if cfg.get("security") == "starttls":
            s.starttls(context=ctx)
            s.ehlo()
    try:
        if cfg.get("username"):
            s.login(cfg["username"], password)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


async def log_message(channel: str, to: str, status: str, kind: str, subject: str = "", error: str = "", ref_id: str = "", by: str = "", wamid: str = "") -> dict:
    """wamid: WhatsApp's own number for the message. Its later news (delivered, read, not delivered) is written to the entry with that number."""
    doc = {"id": str(uuid.uuid4()), "channel": channel, "to": to, "subject": subject[:200], "status": status, "error": error[:300],
           "kind": kind, "ref_id": ref_id, "by": by, "at": _now(), **({"wamid": wamid} if wamid else {})}
    await db.message_log.insert_one(dict(doc))
    return doc


async def send_email(to: str, subject: str, title: str, body_html: str, text: str, kind: str = "message", ref_id: str = "",
                     attachments: Optional[List[tuple]] = None, by: str = "", settings: dict = None) -> dict:
    """Send one email through the company's SMTP. Never raises: returns the log entry (status sent / failed / skipped)."""
    s = (settings or await get_settings())["email"]
    one_line = lambda t: " ".join(str(t or "").split())         # a line break inside a name would stop the whole email
    subject = one_line(subject)
    if not valid_email(to):
        return await log_message("email", to or "", "skipped", kind, subject, "No valid email address", ref_id, by)
    if not (s["enabled"] and s["host"] and s["from_email"]):
        return await log_message("email", to, "skipped", kind, subject, "Email sending isn't set up (Settings → Messages & payments)", ref_id, by)
    from routes_billing import company_profile
    co = await company_profile()
    company = co.get("trade_name") or co.get("legal_name") or s.get("from_name") or "Dotindot Creative"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((one_line(s.get("from_name") or company), s["from_email"]))
    msg["To"] = to.strip()
    msg["Message-ID"] = make_msgid(domain=(s["from_email"].split("@")[-1] or "dotindot.in"))
    if s.get("reply_to") and valid_email(s["reply_to"]):
        msg["Reply-To"] = s["reply_to"]
    msg.set_content(text)
    msg.add_alternative(_wrap_html(title, body_html, company), subtype="html")
    for name, data, mime in attachments or []:
        maintype, subtype = (mime.split("/", 1) + ["octet-stream"])[:2]
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    password = decrypt_secret(s["password_enc"]) if s.get("password_enc") else ""
    try:
        await asyncio.to_thread(_smtp_send, s, password, msg)
        return await log_message("email", to, "sent", kind, subject, "", ref_id, by)
    except Exception as e:  # wrong login, server down, blocked port…
        logger.warning(f"email to {to} failed: {e}")
        return await log_message("email", to, "failed", kind, subject, plain_error(e, "The mail server"), ref_id, by)


# ───────────────────────────── WhatsApp ─────────────────────────────
def wa_number(phone: str, default_cc: str = "91") -> str:
    """WhatsApp wants the number with country code and digits only. Ten digits are taken as an Indian mobile."""
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) == 10:
        d = default_cc + d
    return d if 11 <= len(d) <= 15 else ""


def wa_link(phone: str, text: str) -> str:
    from urllib.parse import quote
    n = wa_number(phone)
    return f"https://wa.me/{n}?text={quote(text)}" if n else f"https://wa.me/?text={quote(text)}"


def whatsapp_ready(s: dict) -> bool:
    w = s["whatsapp"]
    return bool(w["enabled"] and w["phone_number_id"] and w.get("token_enc"))


async def whatsapp_post(s: dict, body: dict) -> dict:
    """One call to our number's messages at Meta: {ok, wamid, error, code}. Never raises."""
    import httpx
    from meta_api import in_words
    w = s["whatsapp"]
    try:
        async with httpx.AsyncClient(timeout=20) as cx:
            r = await cx.post(f"{WHATSAPP_API}/{w.get('api_version') or 'v25.0'}/{w['phone_number_id']}/messages",
                              headers={"Authorization": f"Bearer {decrypt_secret(w['token_enc'])}"}, json={"messaging_product": "whatsapp", **body})
        try:
            d = r.json()
        except ValueError:
            d = {}
        if r.status_code >= 300:
            e = in_words((d or {}).get("error") if isinstance(d, dict) else None, r.status_code)
            return {"ok": False, "wamid": "", "error": e.text, "code": e.code}
        return {"ok": True, "wamid": str(((d.get("messages") or [{}])[0] or {}).get("id") or "") if isinstance(d, dict) else "", "error": "", "code": 0}
    except Exception as e:  # noqa: BLE001 — no connection, a bad key: the message just isn't sent
        logger.warning("WhatsApp message failed: %s", e)
        return {"ok": False, "wamid": "", "error": plain_error(e, "WhatsApp"), "code": 0}


async def send_whatsapp_template(phone: str, template: str, params: List[str], kind: str = "message", ref_id: str = "", by: str = "",
                                 settings: dict = None, language: str = "") -> dict:
    """Business-started WhatsApp messages must use a template Meta approved. Never raises."""
    ms = settings or await get_settings()
    s = ms["whatsapp"]
    to = wa_number(phone)
    if not to:
        return await log_message("whatsapp", phone or "", "skipped", kind, template, "No valid phone number", ref_id, by)
    if not whatsapp_ready(ms):
        return await log_message("whatsapp", to, "skipped", kind, template, "WhatsApp isn't set up (Settings → Messages & payments)", ref_id, by)
    if not template:
        return await log_message("whatsapp", to, "skipped", kind, template, "No approved template chosen for this message", ref_id, by)
    body = {"to": to, "type": "template", "template": {"name": template, "language": {"code": language or s.get("language") or "en"}}}
    if params:
        body["template"]["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(p)[:1000]} for p in params]}]
    r = await whatsapp_post(ms, body)
    return await log_message("whatsapp", to, "sent" if r["ok"] else "failed", kind, template, r["error"], ref_id, by, wamid=r["wamid"])


# ───────────────────────────── phone alerts (Web Push) ─────────────────────────────
async def push_keys() -> dict:
    k = await db.settings.find_one({"id": "push_keys"}, {"_id": 0})
    if not k:
        priv, pub = webpush.new_vapid_keys()
        k = {"id": "push_keys", "private_enc": encrypt_secret(priv), "public": pub, "created_at": _now()}
        try:
            await db.settings.insert_one(dict(k))
        except Exception:   # another worker made them first
            k = await db.settings.find_one({"id": "push_keys"}, {"_id": 0})
    return k


async def _push_one(sub: dict, payload: dict, keys: dict, subject: str) -> str:
    import httpx
    try:
        data = json.dumps(payload, separators=(",", ":")).encode()[:webpush.MAX_PAYLOAD]
        body = webpush.encrypt(data, sub["keys"]["p256dh"], sub["keys"]["auth"])
        auth = webpush.vapid_authorization(sub["endpoint"], decrypt_secret(keys["private_enc"]), keys["public"], subject)
        async with httpx.AsyncClient(timeout=15) as cx:
            r = await cx.post(sub["endpoint"], content=body, headers={"TTL": "86400", "Urgency": "normal", "Content-Encoding": "aes128gcm",
                                                                       "Content-Type": "application/octet-stream", "Authorization": auth})
        if r.status_code in (404, 410):            # the device unsubscribed or the app was removed
            await db.push_subscriptions.delete_one({"endpoint": sub["endpoint"]})
            return "gone"
        if r.status_code >= 300:
            await db.push_subscriptions.update_one({"endpoint": sub["endpoint"]}, {"$inc": {"fails": 1}, "$set": {"last_error": f"{r.status_code}"}})
            return "failed"
        await db.push_subscriptions.update_one({"endpoint": sub["endpoint"]}, {"$set": {"last_ok": _now(), "fails": 0}})
        return "sent"
    except Exception as e:
        await db.push_subscriptions.update_one({"endpoint": sub["endpoint"]}, {"$inc": {"fails": 1}, "$set": {"last_error": str(e)[:120]}})
        return "failed"


async def push_to(user_ids: Iterable[str], title: str, body: str, url: str = "/dashboard", tag: str = "", kind: str = "") -> int:
    """Send a phone alert to every device of these people who have this kind of alert on. Returns devices reached."""
    s = (await get_settings())["push"]
    ids = [u for u in dict.fromkeys(user_ids) if u]
    if not s.get("enabled", True) or not ids:
        return 0
    if kind:
        people = await db.users.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "alert_prefs": 1, "is_active": 1}).to_list(len(ids))
        ids = [p["id"] for p in people if p.get("is_active", True) and (p.get("alert_prefs") or {}).get(kind, True)]
    subs = await db.push_subscriptions.find({"user_id": {"$in": ids}}, {"_id": 0}).to_list(500)
    if not subs:
        return 0
    keys = await push_keys()
    payload = {"title": title[:120], "body": (body or "")[:300], "url": url if (url or "").startswith("/") else "/dashboard", "tag": tag[:60]}
    results = await asyncio.gather(*[_push_one(x, payload, keys, s.get("subject") or "mailto:hello@dotindot.in") for x in subs])
    return sum(1 for r in results if r == "sent")


def _kind_group(kind: str) -> str:
    return kind if kind in ALERT_KINDS else ""


async def notify(user_ids: Iterable[str], title: str, body: str = "", link: str = "/dashboard", kind: str = "", icon: str = "billing",
                 push: bool = True, background: bool = True, topic: str = "", urgent: bool = False) -> None:
    """Tell people something: an item in their bell (until they open it) and a phone alert if they want that kind.
    topic: a newer item replaces the person's older unread one with the same topic (yesterday's summary, say).
    urgent: shown at the top of the bell (a site is down)."""
    ids = [u for u in dict.fromkeys(user_ids) if u]
    if not ids:
        return
    now = _now()
    if topic:
        await db.inbox.update_many({"user_id": {"$in": ids}, "topic": topic, "read": False}, {"$set": {"read": True}})
    await db.inbox.insert_many([{"id": str(uuid.uuid4()), "user_id": u, "title": title[:160], "body": (body or "")[:300], "link": link or "/dashboard",
                                 "kind": icon, "group": _kind_group(kind), "topic": topic, "at": now, "read": False, **({"urgent": True} if urgent else {})} for u in ids])
    if push:
        coro = push_to(ids, title, body, link, kind=_kind_group(kind), tag=kind)
        if background:
            task = asyncio.create_task(coro)
            _BACKGROUND.add(task)
            task.add_done_callback(_BACKGROUND.discard)
        else:
            await coro


_BACKGROUND: set = set()


async def inbox_alerts(user: dict) -> list:
    """Unread inbox items from the last 30 days, for the bell."""
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    rows = await db.inbox.find({"user_id": user["id"], "read": False, "at": {"$gte": since}}, {"_id": 0}).sort("at", -1).to_list(30)
    return [{"kind": r.get("kind") or "billing", "title": r["title"], "sub": r.get("body") or "", "link": r.get("link") or "/dashboard",
             "date": r["at"][:10], "at": r["at"], "inbox_id": r["id"], **({"urgent": True} if r.get("urgent") else {})} for r in rows]


ANYWHERE = object()


async def users_with(perm: str, branch_id=ANYWHERE, roles_always=("super_admin",)) -> List[str]:
    """Active people who hold a permission and can open a record of that location. branch_id None: the record has no location, so it's only for people who
    see every location (scope.py). Nobody gets an alert about something they can't open."""
    out = []
    async for u in db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0}):
        if u.get("role") in roles_always or has_permission(u, perm):
            sc = branch_scope(u)
            if branch_id is not ANYWHERE and sc is not None and branch_id not in sc:
                continue
            out.append(u["id"])
    return out


async def bill_people(d: dict) -> set:
    """Who looks after this bill: Billing → manage, and its client is in their locations (routes_billing shows a bill without a client to all of them)."""
    if not d.get("client_id"):
        return set(await users_with("billing.manage"))
    c = await db.clients.find_one({"id": d["client_id"]}, {"_id": 0, "branch_id": 1}) or {}
    return set(await users_with("billing.manage", c.get("branch_id")))


# ───────────────────────────── API ─────────────────────────────
class EmailIn(BaseModel):
    enabled: bool = False
    host: str = ""
    port: int = Field(587, ge=1, le=65535)
    security: str = "starttls"          # starttls | ssl | none
    username: str = ""
    password: Optional[str] = None      # only when changing it
    from_name: str = ""
    from_email: str = ""
    reply_to: str = ""


class WhatsAppIn(BaseModel):
    enabled: bool = False
    phone_number_id: str = ""
    business_id: Optional[str] = None   # the WhatsApp Business Account's ID: needed to get messages, not to send them
    token: Optional[str] = None         # only when changing it
    api_version: str = "v25.0"
    language: str = "en"
    templates: dict = {}


class TestIn(BaseModel):
    to: str
    template: Optional[str] = ""


@router.get("/messaging/settings")
async def get_messaging(user: dict = Depends(get_current_user)):
    _need(user)
    s = public_settings(await get_settings())
    s["push"]["public_key"] = (await push_keys())["public"]
    s["push"]["devices"] = await db.push_subscriptions.count_documents({})
    return s


@router.put("/messaging/settings/email")
async def save_email(body: EmailIn, user: dict = Depends(get_current_user)):
    _need(user, True)
    if body.security not in ("starttls", "ssl", "none"):
        raise HTTPException(status_code=400, detail="Security is STARTTLS, SSL or none")
    if body.enabled and (not body.host.strip() or not valid_email(body.from_email)):
        raise HTTPException(status_code=400, detail="Add the mail server and a valid From email")
    if body.reply_to and not valid_email(body.reply_to):
        raise HTTPException(status_code=400, detail="Reply-to isn't a valid email")
    cur = (await get_settings())["email"]
    new = {"enabled": body.enabled, "host": body.host.strip()[:200], "port": body.port, "security": body.security, "username": body.username.strip()[:200],
           "from_name": body.from_name.strip()[:120], "from_email": body.from_email.strip()[:200], "reply_to": body.reply_to.strip()[:200],
           "password_enc": cur.get("password_enc", ""), "password_hint": cur.get("password_hint", "")}
    if body.password is not None:
        new["password_enc"] = encrypt_secret(body.password) if body.password else ""
        new["password_hint"] = "saved" if body.password else ""
    await db.settings.update_one({"id": "messaging"}, {"$set": {"id": "messaging", "email": new, "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "messaging_settings", "settings", "messaging", f"email {'on' if body.enabled else 'off'} · {new['host']}")
    return public_settings(await get_settings())


@router.put("/messaging/settings/whatsapp")
async def save_whatsapp(body: WhatsAppIn, user: dict = Depends(get_current_user)):
    _need(user, True)
    cur = (await get_settings())["whatsapp"]
    if body.phone_number_id and not re.fullmatch(r"\d{5,25}", body.phone_number_id.strip()):
        raise HTTPException(status_code=400, detail="The phone number ID is the long number Meta shows (digits only)")
    if not re.fullmatch(r"v\d{1,2}\.\d", body.api_version.strip()):
        raise HTTPException(status_code=400, detail="API version looks like v25.0")
    if body.business_id and not re.fullmatch(r"\d{5,25}", body.business_id.strip()):
        raise HTTPException(status_code=400, detail="The WhatsApp Business Account ID is a long number, shown next to the phone number ID (digits only)")
    tpl = {k: re.sub(r"[^a-z0-9_]", "", str(v or "").lower())[:100] for k, v in (body.templates or {}).items() if k in DEFAULTS["whatsapp"]["templates"]}
    new = {"enabled": body.enabled, "phone_number_id": body.phone_number_id.strip(), "api_version": body.api_version.strip(),
           "business_id": cur.get("business_id", "") if body.business_id is None else body.business_id.strip(),
           "language": re.sub(r"[^A-Za-z_]", "", body.language or "en")[:10] or "en", "templates": {**cur["templates"], **tpl},
           "token_enc": cur.get("token_enc", ""), "token_hint": cur.get("token_hint", "")}
    if body.token is not None:
        t = body.token.strip()
        new["token_enc"] = encrypt_secret(t) if t else ""
        new["token_hint"] = f"…{t[-4:]}" if len(t) > 8 else ""
    if body.enabled and not (new["phone_number_id"] and new["token_enc"]):
        raise HTTPException(status_code=400, detail="Add the phone number ID and the access token to switch WhatsApp on")
    await db.settings.update_one({"id": "messaging"}, {"$set": {"id": "messaging", "whatsapp": new, "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "messaging_settings", "settings", "messaging", f"WhatsApp {'on' if body.enabled else 'off'}")
    return public_settings(await get_settings())


@router.post("/messaging/test/email")
async def test_email(body: TestIn, user: dict = Depends(get_current_user)):
    _need(user)
    r = await send_email(body.to, "Test email from dotindot", "Email works", "<p>If you can read this, dotindot can send email from your address.</p>",
                         "If you can read this, dotindot can send email from your address.", kind="test", by=user["name"])
    if r["status"] != "sent":
        raise HTTPException(status_code=400, detail=r["error"] or "The email wasn't sent")
    return r


@router.post("/messaging/test/whatsapp")
async def test_whatsapp(body: TestIn, user: dict = Depends(get_current_user)):
    _need(user)
    r = await send_whatsapp_template(body.to, body.template or "hello_world", [], kind="test", by=user["name"],
                                     language="en_US" if not body.template else "")
    if r["status"] != "sent":
        raise HTTPException(status_code=400, detail=r["error"] or "The message wasn't sent")
    return r


@router.get("/messaging/log")
async def message_log(channel: Optional[str] = None, limit: int = 100, user: dict = Depends(get_current_user)):
    _need(user)
    q, limit = {"channel": channel} if channel else {}, max(1, min(limit, 500))
    rows = await db.message_log.find(q, {"_id": 0}).sort("at", -1).to_list(limit if branch_scope(user) is None else 3000)
    return (await _in_sight(user, rows))[:limit]


async def _in_sight(user: dict, rows: list) -> list:
    """Somebody who looks after some locations sees what went to the clients there, and what they sent themselves."""
    from scope import visible
    sees = await visible(user)
    if sees.everything:
        return rows
    ids, ok = list({r["ref_id"] for r in rows if r.get("ref_id")}), {user["id"]}
    for coll in ("clients", "projects", "welcome_forms", "billing_docs"):
        async for d in db[coll].find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "branch_id": 1, "client_id": 1, "project_id": 1}):
            if sees.client(d["id"]) if coll == "clients" else sees.project(d["id"]) if coll == "projects" else sees.client(d.get("client_id")) if d.get("client_id") else coll == "billing_docs":
                ok.add(d["id"])
    return [r for r in rows if r.get("ref_id") in ok or (r.get("by") and r["by"] == user["name"])]


# ---- phone alerts: any signed-in person, for their own devices ----
class SubIn(BaseModel):
    endpoint: str
    keys: dict
    device: Optional[str] = ""


class PrefsIn(BaseModel):
    prefs: dict


def _prefs(u: dict) -> dict:
    p = u.get("alert_prefs") or {}
    return {k: bool(p.get(k, True)) for k in ALERT_KINDS}


@router.get("/push/me")
async def push_me(user: dict = Depends(get_current_user)):
    keys = await push_keys()
    devices = await db.push_subscriptions.find({"user_id": user["id"]}, {"_id": 0, "endpoint": 1, "device": 1, "created_at": 1, "last_ok": 1}).to_list(20)
    for d in devices:
        d["endpoint_id"] = d.pop("endpoint")[-16:]
    return {"public_key": keys["public"], "enabled": (await get_settings())["push"].get("enabled", True), "devices": devices,
            "prefs": _prefs(user), "kinds": [{"key": k, "label": v} for k, v in ALERT_KINDS.items()]}


@router.post("/push/subscriptions")
async def subscribe(body: SubIn, request: Request, user: dict = Depends(get_current_user)):
    if not webpush.allowed_endpoint(body.endpoint):
        raise HTTPException(status_code=400, detail="This browser's push service isn't supported")
    p256dh, auth = str(body.keys.get("p256dh") or ""), str(body.keys.get("auth") or "")
    try:
        if len(webpush.b64u_dec(p256dh)) != 65 or len(webpush.b64u_dec(auth)) < 16:
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="This device's push keys aren't valid")
    device = (body.device or request.headers.get("user-agent") or "")[:160]
    await db.push_subscriptions.update_one({"endpoint": body.endpoint}, {"$set": {"endpoint": body.endpoint, "user_id": user["id"], "keys": {"p256dh": p256dh, "auth": auth},
                                                                                "device": device, "fails": 0},
                                                                       "$setOnInsert": {"id": str(uuid.uuid4()), "created_at": _now()}}, upsert=True)
    return {"ok": True, "devices": await db.push_subscriptions.count_documents({"user_id": user["id"]})}


@router.post("/push/subscriptions/remove")
async def unsubscribe(body: SubIn, user: dict = Depends(get_current_user)):
    await db.push_subscriptions.delete_one({"endpoint": body.endpoint, "user_id": user["id"]})
    return {"ok": True}


@router.put("/push/prefs")
async def save_prefs(body: PrefsIn, user: dict = Depends(get_current_user)):
    prefs = {k: bool(body.prefs.get(k, True)) for k in ALERT_KINDS}
    await db.users.update_one({"id": user["id"]}, {"$set": {"alert_prefs": prefs}})
    return {"prefs": prefs}


@router.post("/push/test")
async def push_test(user: dict = Depends(get_current_user)):
    n = await push_to([user["id"]], "Phone alerts work", "You'll get alerts like this for approvals, leads, tasks and money.", "/settings", tag="test")
    if not n:
        raise HTTPException(status_code=400, detail="No device got it. Turn alerts on for this phone first (on iPhone, install the app to the home screen).")
    return {"ok": True, "devices": n}


@router.post("/inbox/{iid}/read")
async def inbox_read(iid: str, user: dict = Depends(get_current_user)):
    await db.inbox.update_one({"id": iid, "user_id": user["id"]}, {"$set": {"read": True}})
    return {"ok": True}


@router.post("/inbox/read-all")
async def inbox_read_all(user: dict = Depends(get_current_user)):
    r = await db.inbox.update_many({"user_id": user["id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True, "count": r.modified_count}
