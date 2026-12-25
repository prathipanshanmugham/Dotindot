"""Stages of a project (v4.8) — what the client pays when, their yes to each step, and extra work with a price.

A stage is a project's milestone with more on it (projects.milestones[]):
  amount      what is billed for it, before GST (0 = nothing)
  details     what the client gets, in their words; link: where they can look at it
  needs_ok    the client is asked; without it the team ticks the stage off itself
  approval    {status: asked | changes | approved, token, asked_at, asked_by, message, answered_at, name, comment, via, ip, device, rounds: […]}
  bill        {id, number, at, why}: the invoice made for it (`why`: it couldn't be sent and waits as a draft)
When the client says yes the stage is done and its bill is made: a draft for us to check, or sent straight away (projects.stage_bills).

An extra (db.project_extras) is work that wasn't agreed at the start. It gets a price and, if needed, more days; the client says yes or no. After a yes
it becomes a stage of its own and the project's value and end date grow with it. Nothing starts without the yes.

The client answers in their login or on a private link without signing in (/app/approve/<token>); a yes given by phone can be written down by the team.
"""
import logging
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Dict, List, Optional

from fastapi import HTTPException, Request
from pymongo import ReturnDocument

from billing_auto import party_for, robot, rs, send_bill, tax_mode_for
from clock import ist_today
from database import db, ensure_index
from revenue import SERVICE_TAG

logger = logging.getLogger(__name__)
BY = "Stage payments"
STAGE_FIELDS = ("amount", "details", "link", "needs_ok", "approval", "bill", "extra_id")       # what a stage has besides title, date and done


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def ensure_indexes() -> None:
    await ensure_index("project_extras", "id", unique=True)
    await ensure_index("project_extras", "project_id")
    await ensure_index("project_extras", "client_id")
    await ensure_index("project_extras", "token", unique=True, sparse=True)
    await ensure_index("projects", "milestones.approval.token", sparse=True)
    await ensure_index("billing_docs", "stage_id")


# ───────────────────────────── keeping what a stage carries ─────────────────────────────
def settled(m: dict) -> str:
    """Why this stage can't be taken away any more, or nothing."""
    if (m.get("bill") or {}).get("id"):
        return "has a bill"
    if (m.get("approval") or {}).get("status") == "approved":
        return "is approved by the client"
    if (m.get("approval") or {}).get("status") == "asked":
        return "is waiting for the client"
    return ""


def without_secrets(p: dict) -> dict:
    """A project as it leaves the server: the client's private link, address and device stay here (the stages page gives the link to those who may ask)."""
    p["milestones"] = [{**m, **({"approval": {k: m["approval"].get(k) for k in ("status", "asked_at", "answered_at", "name")}} if m.get("approval") else {})} for m in p.get("milestones") or []]
    return p


def merge_stages(old: List[dict], new: List[dict]) -> List[dict]:
    """The project's own form sends titles, dates and ticks. What else a stage carries (its amount, the client's yes, its bill) is kept,
    and a stage with a yes or a bill can't disappear by the way."""
    had, out = {m.get("id"): m for m in old or []}, []
    for m in new or []:
        keep = {k: v for k, v in (had.get(m.get("id")) or {}).items() if k in STAGE_FIELDS}
        out.append({**keep, **{k: v for k, v in m.items() if k not in STAGE_FIELDS}})
    left = {m.get("id") for m in out}
    for m in old or []:
        if m.get("id") not in left and settled(m):
            raise HTTPException(status_code=400, detail=f"“{m.get('title')}” {settled(m)}, so it can't be removed")
    return out


async def bills_of(project_ids: List[str]) -> Dict[str, dict]:
    """The invoices made for stages, by their id, with today's status."""
    from routes_billing import _public
    from settling import keep_status
    rows = await db.billing_docs.find({"project_id": {"$in": project_ids}, "stage_id": {"$nin": [None, ""]}}, {"_id": 0}).to_list(5000)
    return {d["id"]: _public(await keep_status(d)) for d in rows}


def live_bill(m: dict, bills: Dict[str, dict]) -> Optional[dict]:
    b = bills.get((m.get("bill") or {}).get("id"))
    return b if b and b["status"] != "cancelled" else None


def stage_view(m: dict, bills: Dict[str, dict]) -> dict:
    """A stage for the team."""
    a, b = m.get("approval") or {}, live_bill(m, bills)
    return {"id": m.get("id"), "title": m.get("title") or "", "due_date": m.get("due_date"), "done": bool(m.get("done")), "amount": float(m.get("amount") or 0), "details": m.get("details") or "",
            "link": m.get("link") or "", "needs_ok": bool(m.get("needs_ok")), "extra": bool(m.get("extra_id")), "state": a.get("status") or ("done" if m.get("done") else "planned"),
            "approval": {k: a.get(k) for k in ("status", "asked_at", "asked_by", "message", "answered_at", "name", "comment", "via")} | {"path": f"/approve/{a['token']}" if a.get("token") else None} if a else None,
            "bill": {"id": b["id"], "number": b["number"], "status": b["status"], "total": b["total"], "balance": b["balance"], "due_date": b.get("due_date"), "why": (m.get("bill") or {}).get("why") or ""} if b else None,
            "problem": (m.get("bill") or {}).get("problem") or "", "fixed": settled(m) if b or a else ""}


def extra_view(x: dict) -> dict:
    return {**{k: x.get(k) for k in ("id", "title", "details", "link", "price", "days", "bill_when", "status", "asked_at", "asked_by", "message", "answered_at", "name", "comment", "via", "stage_id", "from_client",
                                     "requested_by", "created_at", "created_by_name")}, "path": f"/approve/{x['token']}" if x.get("token") and x.get("asked_at") else None}


# ───────────────────────────── the bill of a stage ─────────────────────────────
async def bill_stage(project: dict, sid: str, by: str = BY, send: Optional[bool] = None) -> dict:
    """Make the invoice for a stage, once. → {"bill", "sent", "why"}, {"problem"} or {"skipped"}."""
    from routes_billing import DocIn, LineIn, SERVICE_TAGS, company_profile, save_new
    stage = next((m for m in project.get("milestones") or [] if m.get("id") == sid), None)
    if not stage or float(stage.get("amount") or 0) <= 0:
        return {"skipped": "nothing to bill"}
    old = stage.get("bill") or {}
    if old.get("id"):
        there = await db.billing_docs.find_one({"id": old["id"], "status": {"$ne": "cancelled"}}, {"_id": 0, "number": 1})
        if there:
            return {"skipped": f"already billed ({there['number']})"}
    if old.get("making") and old["making"] > (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat():
        return {"skipped": "being made"}
    claim = {"making": _now()}
    r = await db.projects.update_one({"id": project["id"], "milestones": {"$elemMatch": {"id": sid, "bill": stage.get("bill")}}}, {"$set": {"milestones.$.bill": claim}})
    if not r.modified_count:
        return {"skipped": "being made"}
    try:
        client = await db.clients.find_one({"id": project.get("client_id")}, {"_id": 0, "credentials": 0})
        if not client:
            raise ValueError("The client isn't there any more")
        co = await company_profile()
        party, today = party_for(client), ist_today()
        what = f"{project['name']} — {stage['title']}"
        doc = await save_new(DocIn(
            type="invoice", client_id=client["id"], project_id=project["id"], title=what[:160], bill_to=party, date=today.isoformat(),
            due_date=(today + timedelta(days=int(co["defaults"]["due_days"]))).isoformat(), tax_mode=tax_mode_for(co, party),
            service_tags=[t for t in [SERVICE_TAG.get(project.get("service") or "other", "all")] if t in SERVICE_TAGS],
            items=[LineIn(description=what[:200], details=(stage.get("details") or "")[:800], qty=1, unit="service", unit_price=float(stage["amount"]))], notes=co["defaults"]["notes"]),
            robot(by), {"stage_id": sid, "stage_title": stage["title"]})
    except Exception as e:  # noqa: BLE001 — the yes counts; the bill can be made again
        why = str(getattr(e, "detail", "") or e) or "Something went wrong on our side"
        if not getattr(e, "status_code", None) and not isinstance(e, ValueError):
            logger.exception("Stage %s of %s: no bill", sid, project["id"])
            why = "Something went wrong on our side. Try again."
        await _set(project["id"], sid, {"bill": {"problem": why[:300], "at": _now()}})
        return {"problem": why}
    out = {"bill": doc, "sent": False, "why": ""}
    if (project.get("stage_bills") == "send") if send is None else send:
        r = await send_bill(doc["id"], by)
        out.update(sent=r["sent"], why=r["why"])
    await _set(project["id"], sid, {"bill": {"id": doc["id"], "number": doc["number"], "at": _now(), "why": out["why"]}})
    return out


async def _set(project_id: str, sid: str, fields: dict) -> None:
    await db.projects.update_one({"id": project_id, "milestones.id": sid}, {"$set": {**{f"milestones.$.{k}": v for k, v in fields.items()}, "updated_at": _now()}})


# ───────────────────────────── the client's answer ─────────────────────────────
def _who(request: Optional[Request]) -> dict:
    from auth import client_ip
    return {"ip": client_ip(request) if request else "", "device": ((request.headers.get("user-agent") if request else "") or "")[:200]}


def _name(name: str) -> str:
    name = " ".join((name or "").split())[:80]
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Type your name")
    return name


async def answer_stage(project: dict, sid: str, yes: bool, name: str, comment: str, via: str, request: Optional[Request] = None, by: str = "") -> dict:
    """The client says yes, or what should change. A yes finishes the stage and makes its bill. The first answer counts."""
    stage = next((m for m in project.get("milestones") or [] if m.get("id") == sid), None)
    if not stage:
        raise HTTPException(status_code=404, detail="This link isn't valid any more")
    a, name, comment = stage.get("approval") or {}, _name(name), (comment or "").strip()[:1500]
    if a.get("status") == "approved":
        return {"already": True, "status": "approved"}
    if via != "team" and a.get("status") != "asked":
        raise HTTPException(status_code=400, detail="We have your answer already. We'll ask again when it's ready.")
    if not yes and not comment:
        raise HTTPException(status_code=400, detail="Tell us what should change")
    answer = {"status": "approved" if yes else "changes", "answered_at": _now(), "name": name, "comment": comment, "via": via, **({"written_by": by} if by else {}), **_who(request)}
    new = {**{k: a.get(k) for k in ("token", "asked_at", "asked_by", "message")}, "token": a.get("token") or secrets.token_urlsafe(18), "rounds": (a.get("rounds") or [])[-19:] + [{**answer, "asked_at": a.get("asked_at")}], **answer}
    same = {"approval.status": a["status"]} if a.get("status") else {"approval": stage.get("approval")}
    r = await db.projects.find_one_and_update({"id": project["id"], "milestones": {"$elemMatch": {"id": sid, **same}}},
                                              {"$set": {"milestones.$.approval": new, **({"milestones.$.done": True} if yes else {}), "updated_at": _now()}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not r:
        return {"already": True, "status": "approved"}
    bill = await bill_stage(r, sid) if yes else {}
    await _log(project, stage["title"], "stage_approved" if yes else "stage_changes_wanted", name, via, by)
    await _tell_team(project, f"{'Approved' if yes else 'Changes wanted'}: {stage['title']}", _news(name, comment, bill, yes), but=by if via == "team" else "", money=bool(bill.get("bill") or bill.get("problem")))
    return {"status": answer["status"], "bill": bill}


async def answer_extra(x: dict, yes: bool, name: str, comment: str, via: str, request: Optional[Request] = None, by: str = "") -> dict:
    """The client says yes or no to extra work. After a yes it's a stage of the project, and its value and end date grow."""
    name, comment = _name(name), (comment or "").strip()[:1500]
    if x.get("status") in ("approved", "declined"):
        return {"already": True, "status": x["status"]}
    if x.get("status") != "asked" and via != "team":
        raise HTTPException(status_code=400, detail="This isn't open any more")
    project = await db.projects.find_one({"id": x["project_id"]}, {"_id": 0})
    if not project:
        raise HTTPException(status_code=404, detail="This link isn't valid any more")
    sid = str(uuid.uuid4())
    sets = {"status": "approved" if yes else "declined", "answered_at": _now(), "name": name, "comment": comment, "via": via, "updated_at": _now(), **({"written_by": by} if by else {}), **({"stage_id": sid} if yes else {}), **_who(request)}
    r = await db.project_extras.update_one({"id": x["id"], "status": x["status"]}, {"$set": sets})
    if not r.modified_count:
        fresh = await db.project_extras.find_one({"id": x["id"]}, {"_id": 0, "status": 1}) or {}
        return {"already": True, "status": fresh.get("status")}
    bill = {}
    if yes:
        price, days = float(x.get("price") or 0), int(x.get("days") or 0)
        ends = project.get("end_date")
        later = (date.fromisoformat(ends[:10]) + timedelta(days=days)).isoformat() if ends and days else ends
        stage = {"id": sid, "title": x["title"], "due_date": later if days else None, "done": False, "amount": price, "details": x.get("details") or "", "link": "", "needs_ok": x.get("bill_when") != "yes", "extra_id": x["id"]}
        project = await db.projects.find_one_and_update({"id": project["id"]}, {"$push": {"milestones": stage}, "$inc": {"budget": price}, "$set": {"updated_at": _now(), **({"end_date": later} if later != ends else {})}},
                                                        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if x.get("bill_when") == "yes" and price > 0:
            bill = await bill_stage(project, sid)
    await _log(project, x["title"], "extra_approved" if yes else "extra_declined", name, via, by)
    await _tell_team(project, f"{'Yes to the extra' if yes else 'No to the extra'}: {x['title']}", _news(name, comment, bill, yes), but=by if via == "team" else "", money=bool(bill.get("bill") or bill.get("problem")))
    return {"status": sets["status"], "bill": bill}


def _news(name: str, comment: str, bill: dict, yes: bool) -> str:
    said = f"{name}: {comment[:140]}" if comment else f"{name} said {'yes' if yes else 'no'}"
    b = bill.get("bill")
    if b:
        said += f". {b['number']} for {rs(b['total'])} " + ("was sent to the client" if bill["sent"] else "is a draft to check and send")
    elif bill.get("problem"):
        said += f". No bill yet: {bill['problem']}"
    return said


async def _log(project: dict, title: str, action: str, name: str, via: str, by: str) -> None:
    from auth import log_activity
    where = {"link": "on the link", "portal": "in the client login", "team": f"written down by {by}"}.get(via, via)
    await log_activity(robot(by or name), action, "project", project["id"], f"{project['name']} · {title} · {name} {where}"[:300])


async def _tell_team(project: dict, title: str, body: str, but: str = "", money: bool = False) -> None:
    """The people who work on it; when there is a bill, also those who do the billing."""
    from messaging import notify, users_with
    from routes_projects import project_branch
    try:
        ids = set(project.get("team_member_ids") or []) | {project.get("created_by")}
        branch = await project_branch(project)
        if money or not ids - {None}:
            ids |= set(await users_with("billing.manage", branch))
        skip = {u["id"] async for u in db.users.find({"$or": [{"name": but}, {"is_active": False}]}, {"_id": 0, "id": 1})} if but else set()
        await notify([i for i in ids if i and i not in skip], title, f"{project['name']} · {body}", f"/projects/{project['id']}", kind="approvals", icon="billing")
    except Exception:  # noqa: BLE001 — the answer is saved; only the message failed
        logger.exception("Not sent: the alert about a client's answer")


# ───────────────────────────── asking ─────────────────────────────
async def ask_message(project: dict, client: dict, title: str, message: str, price: float, extra: bool, token: str) -> dict:
    from routes_billing import company_profile
    from routes_reminders import public_base
    co = await company_profile()
    company = co.get("trade_name") or co.get("legal_name") or "Dotindot Creative"
    party = party_for(client)
    name = (party.name or "").split(" ")[0] or party.company or "there"
    link = f"{await public_base()}/app/approve/{token}"
    cost = f"{rs(price)}{' + GST' if co.get('gstin') else ''}" if price > 0 else ""
    if extra:
        subject = f"Your yes, please: {title}"
        lead = f"here is the extra work we talked about for {project['name']}: {title}" + (f", for {cost}." if cost else ".") + " We start when you say yes."
    else:
        subject = f"Please have a look: {title}"
        lead = f"“{title}” of {project['name']} is ready for you to check." + (f" When you approve it, the bill for {cost} follows." if cost else "")
    note = f"\n\n{message}" if message else ""
    text = f"Hello {name},\n\n{lead[0].upper() + lead[1:]}{note}\n\nSee it and answer: {link}\n\nRegards,\n{company}"
    html = (f"<p>Hello {escape(name)},</p><p>{escape(lead[0].upper() + lead[1:])}</p>" + (f"<p>{escape(message).replace(chr(10), '<br>')}</p>" if message else "") +
            f"<p><a href=\"{link}\" style=\"display:inline-block;background:#F26B21;color:#fff;text-decoration:none;padding:10px 18px;border-radius:10px;font-weight:700\">See it and answer</a></p>"
            f"<p style=\"color:#6b7280\">No login needed. You can also just reply to this message.</p><p>Regards,<br>{escape(company)}</p>")
    return {"subject": subject, "title": "Extra work" if extra else "Ready for your approval", "text": text, "html": html, "wa_text": f"Hello {name}, {lead}{note} See it and answer: {link} — {company}",
            "wa_params": [name, title, project["name"], link], "link": link, "email": party.email or "", "phone": party.phone or ""}


async def send_ask(m: dict, by: str, ref_id: str, channels: List[str]) -> dict:
    """Send the question by email and, with an approved template, by WhatsApp. The link can always be shared by hand."""
    from messaging import get_settings as msg_settings, send_email, send_whatsapp_template, wa_link
    ms, results = await msg_settings(), []
    mail_ready = bool(ms["email"]["enabled"] and ms["email"]["host"] and ms["email"]["from_email"])
    template = ms["whatsapp"]["templates"].get("approval_request") or ""
    if "email" in channels and m["email"] and mail_ready:
        results.append(await send_email(m["email"], m["subject"], m["title"], m["html"], m["text"], kind="approval", ref_id=ref_id, by=by, settings=ms))
    if "whatsapp" in channels and m["phone"] and template and ms["whatsapp"]["enabled"]:
        results.append(await send_whatsapp_template(m["phone"], template, m["wa_params"], kind="approval", ref_id=ref_id, by=by, settings=ms))
    sent = [r["to"] for r in results if r["status"] == "sent"]
    why = "" if sent else next((r["error"] for r in results if r.get("error")), "") or ("This client has no email address yet" if mail_ready and not m["email"] else "Sending by itself isn't set up")
    return {"sent": bool(sent), "to": sent, "why": why, "link": m["link"], "wa_link": wa_link(m["phone"], m["wa_text"]), "text": m["wa_text"]}


# ───────────────────────────── what waits for the client ─────────────────────────────
async def waiting_for(client_id: str) -> List[dict]:
    """The stages and extras this client is asked about now."""
    out = []
    async for p in db.projects.find({"client_id": client_id, "milestones.approval.status": "asked"}, {"_id": 0}):
        for m in p.get("milestones") or []:
            if (m.get("approval") or {}).get("status") == "asked":
                out.append(public_stage(p, m))
    names = {p["id"]: p["name"] for p in await db.projects.find({"client_id": client_id}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    async for x in db.project_extras.find({"client_id": client_id, "status": "asked"}, {"_id": 0}):
        if x["project_id"] in names:
            out.append(public_extra(names[x["project_id"]], x))
    return sorted(out, key=lambda r: r["asked_at"] or "")


def public_stage(p: dict, m: dict) -> dict:
    """What the client sees of a stage: never our notes, the team's names or other links."""
    a = m.get("approval") or {}
    return {"kind": "stage", "token": a.get("token"), "project": p["name"], "title": m.get("title"), "details": m.get("details") or "", "link": m.get("link") or "", "message": a.get("message") or "",
            "amount": float(m.get("amount") or 0), "days": 0, "status": a.get("status") or "", "asked_at": a.get("asked_at"), "answered_at": a.get("answered_at"), "name": a.get("name"), "comment": a.get("comment") or ""}


def public_extra(project: str, x: dict) -> dict:
    return {"kind": "extra", "token": x.get("token"), "project": project, "title": x["title"], "details": x.get("details") or "", "link": x.get("link") or "", "message": x.get("message") or "",
            "amount": float(x.get("price") or 0), "days": int(x.get("days") or 0), "status": x["status"], "asked_at": x.get("asked_at"), "answered_at": x.get("answered_at"), "name": x.get("name"), "comment": x.get("comment") or "",
            "bill_when": x.get("bill_when") or "approval"}


async def by_token(token: str):
    """(project, stage or None, extra or None) of a private link."""
    if not token or len(token) < 16:
        raise HTTPException(status_code=404, detail="This link isn't valid any more")
    p = await db.projects.find_one({"milestones.approval.token": token}, {"_id": 0})
    if p:
        return p, next(m for m in p["milestones"] if (m.get("approval") or {}).get("token") == token), None
    x = await db.project_extras.find_one({"token": token}, {"_id": 0})
    p = await db.projects.find_one({"id": x["project_id"]}, {"_id": 0}) if x else None
    if not p or x["status"] in ("draft", "requested", "withdrawn"):
        raise HTTPException(status_code=404, detail="This link isn't valid any more")
    return p, None, x


async def nudge_team() -> int:
    """Once a day: a question that has waited 3 or 7 days for the client's answer. Somebody should call."""
    today = ist_today()
    if not (await db.job_runs.update_one({"id": f"stage_nudges:{today}"}, {"$setOnInsert": {"id": f"stage_nudges:{today}", "at": _now()}}, upsert=True)).upserted_id:
        return 0
    from clock import ist_day
    from messaging import notify
    n = 0

    async def tell(p, title, asked):
        nonlocal n
        days = (today - date.fromisoformat(ist_day(asked))).days
        ids = [u for u in {*(p.get("team_member_ids") or []), p.get("created_by")} if u]
        if days in (3, 7) and ids:
            n += 1
            await notify(ids, f"Still waiting for the client: {title}", f"{p['name']} · asked {days} days ago. A call helps.", f"/projects/{p['id']}", kind="approvals", icon="billing")
    async for p in db.projects.find({"milestones.approval.status": "asked"}, {"_id": 0, "id": 1, "name": 1, "team_member_ids": 1, "created_by": 1, "milestones": 1}):
        for m in p["milestones"]:
            if (m.get("approval") or {}).get("status") == "asked":
                await tell(p, m["title"], m["approval"].get("asked_at"))
    async for x in db.project_extras.find({"status": "asked"}, {"_id": 0}):
        p = await db.projects.find_one({"id": x["project_id"]}, {"_id": 0, "id": 1, "name": 1, "team_member_ids": 1, "created_by": 1})
        if p:
            await tell(p, x["title"], x.get("asked_at"))
    return n
