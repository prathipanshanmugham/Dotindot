"""Stages and payments of a project, the client's approval, and extra work with a price. How they work: stages.py.

Team (permission `projects`; changing needs the same rights as changing the project):
  GET /projects/{id}/stages                      the stages, extras, and what is planned, billed and paid
  PUT /projects/{id}/stages                      save the plan
  POST /projects/{id}/stages/{sid}/ask | withdraw | approve | reopen | bill
  POST /projects/{id}/extras, PUT|DELETE /projects/{id}/extras/{eid}, POST …/{eid}/ask | withdraw | answer
Client: GET|POST /share/approval/{token} (no login), GET /portal/approvals, POST /portal/approvals/{token}, POST /portal/extras
"""
import re
import secrets
import uuid
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from auth import get_current_user, log_activity
from billing_auto import rs
from database import db
from permissions import check_branch_write, has_permission, may
from routes_client_dashboard import get_portal_user
from routes_projects import WRITE_ROLES, get_project, is_internal, project_branch
from stages import (_log, _now, _tell_team, answer_extra, answer_stage, ask_message, bill_stage, bills_of, by_token, extra_view, live_bill, public_extra, public_stage, send_ask, settled, stage_view,
                    waiting_for)

router = APIRouter()
OK_ROLES = tuple(r for r in WRITE_ROLES if r != "super_admin")
LINK = re.compile(r"https?://[^\s<>\"']{3,1000}$", re.I)


async def _see(pid: str, user: dict) -> dict:
    """The project, if this person may see it."""
    await get_project(pid, user)                                   # its checks: assigned, location, still there
    return await db.projects.find_one({"id": pid}, {"_id": 0})


async def _change(pid: str, user: dict) -> dict:
    p = await _see(pid, user)
    if not may(user, OK_ROLES, "projects"):
        raise HTTPException(status_code=403, detail="Only people who can change projects can do this")
    check_branch_write(user, await project_branch(p), p.get("created_by"))
    if is_internal(p):
        raise HTTPException(status_code=400, detail="An internal project has no client to ask or bill")
    return p


def _link(v: Optional[str]) -> str:
    v = (v or "").strip()
    if v and not re.match(r"^[a-z][a-z0-9+.-]*:", v, re.I):
        v = "https://" + v
    if v and not LINK.match(v):
        raise HTTPException(status_code=400, detail="That link doesn't look right. Copy the whole address, like https://…")
    return v


async def _view(pid: str, user: dict) -> dict:
    p = await db.projects.find_one({"id": pid}, {"_id": 0})
    bills = await bills_of([pid])
    stages = [stage_view(m, bills) for m in p.get("milestones") or []]
    extras = [extra_view(x) for x in await db.project_extras.find({"project_id": pid}, {"_id": 0}).sort("created_at", -1).to_list(300)]
    mine = [s["bill"] for s in stages if s["bill"]]
    from routes_billing import _public
    # invoices of this project that no stage made: a stage for the same money would bill it twice
    other = [_public(d) for d in await db.billing_docs.find({"project_id": pid, "type": "invoice", "status": {"$nin": ["cancelled"]}, "stage_id": {"$in": [None, ""]}, "plan_id": {"$in": [None, ""]}}, {"_id": 0}).to_list(200)]
    client = await db.clients.find_one({"id": p.get("client_id")}, {"_id": 0, "id": 1, "name": 1, "contacts": 1, "billing": 1, "city": 1, "state": 1, "region": 1}) or {}
    if user.get("is_agent"):                                   # whoever has the link answers as the client: not for a connected AI
        for r in [s["approval"] for s in stages if s["approval"]] + extras:
            r["path"] = None
    from billing_auto import party_for
    party = party_for({**client, "name": client.get("name") or "x"})
    can_edit = may(user, OK_ROLES, "projects") and not is_internal(p)
    if not (can_edit or has_permission(user, "billing", "finance.revenue")):          # someone who works on it sees the steps, not the money
        for s in stages:
            s.update(amount=0, bill=None, problem="", approval={**s["approval"], "path": None} if s["approval"] else None)
        return {"project_id": pid, "stages": stages, "extras": [{**x, "price": None, "path": None} for x in extras if x["status"] == "approved"], "money": False, "can_edit": False, "can_bill": False, "client": {"name": client.get("name") or ""}}
    return {"project_id": pid, "money": True, "value": float(p.get("budget") or 0), "planned": round(sum(s["amount"] for s in stages), 2), "bills": p.get("stage_bills") or "draft", "stages": stages, "extras": extras,
            "billed": round(sum(b["total"] for b in mine if b["status"] != "draft"), 2), "paid": round(sum(b["total"] - (b["balance"] or 0) for b in mine if b["status"] != "draft"), 2),
            "other_bills": [{"id": d["id"], "number": d["number"], "status": d["status"], "total": d["total"], "subtotal": d["subtotal"]} for d in other],
            "client": {"name": client.get("name") or "", "contact": party.name, "email": party.email, "phone": party.phone},
            "can_edit": can_edit, "can_bill": has_permission(user, "billing.manage")}


@router.get("/projects/{project_id}/stages")
async def get_stages(project_id: str, user: dict = Depends(get_current_user)):
    await _see(project_id, user)
    return await _view(project_id, user)


class StageIn(BaseModel):
    id: Optional[str] = None
    title: str = ""
    due_date: Optional[str] = None
    amount: float = Field(0, ge=0, le=1e10, allow_inf_nan=False)
    details: Optional[str] = ""
    link: Optional[str] = ""
    needs_ok: bool = True
    bill_now: bool = False               # an advance: make its bill as soon as the plan is saved


class StagesIn(BaseModel):
    stages: List[StageIn] = Field(..., max_length=40)
    bills: str = "draft"                 # draft: we check and send · send: goes to the client by itself


def _day(v) -> Optional[str]:
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="A date must look like 2026-11-30")


@router.put("/projects/{project_id}/stages")
async def save_stages(project_id: str, body: StagesIn, request: Request, user: dict = Depends(get_current_user)):
    """Save the stages in this order. One with a bill or the client's yes keeps its name and amount, and can't be left out."""
    p = await _change(project_id, user)
    if body.bills not in ("draft", "send"):
        raise HTTPException(status_code=400, detail="Bills are made as a draft to check, or sent to the client by themselves")
    if body.bills == "send" and p.get("stage_bills") != "send" and user.get("is_agent"):
        raise HTTPException(status_code=403, detail="A person decides that bills go to clients by themselves")
    old, bills, out, now = {m["id"]: m for m in p.get("milestones") or [] if m.get("id")}, await bills_of([project_id]), [], []
    nameless = [m for m in p.get("milestones") or [] if not m.get("id")]           # from long ago, without an id: known by their name
    for s in body.stages:
        title = " ".join((s.title or "").split())[:200]
        had = old.get(s.id) if s.id else next((m for m in nameless if " ".join((m.get("title") or "").split()) == title), None)
        if had in nameless:
            nameless.remove(had)
            had = {**had, "id": str(uuid.uuid4())}
        if not title and not had:
            continue
        if not title:
            raise HTTPException(status_code=400, detail="Every stage needs a name")
        m = dict(had or {"id": str(uuid.uuid4()), "done": False})
        a, amount = m.get("approval") or {}, round(s.amount, 2)
        if live_bill(m, bills) and amount != float(m.get("amount") or 0):
            raise HTTPException(status_code=400, detail=f"“{m['title']}” is already billed, so its amount can't change. Change or cancel the bill first.")
        link, details = _link(s.link), (s.details or "").strip()[:2000]
        if a.get("status") in ("asked", "approved") and (title != m["title"] or amount != float(m.get("amount") or 0) or (a["status"] == "approved" and (details, link) != (m.get("details") or "", m.get("link") or ""))):
            raise HTTPException(status_code=400, detail=f"“{m['title']}” " + ("is approved by the client" if a["status"] == "approved" else "is waiting for the client. Take the question back first") + (", so it stays as they saw it" if a["status"] == "approved" else ""))
        m.update(title=title, due_date=_day(s.due_date), amount=amount, details=details, link=link, needs_ok=bool(s.needs_ok) and not s.bill_now)
        if s.bill_now and amount > 0 and not live_bill(m, bills):
            m["done"] = True
            now.append(m["id"])
        out.append(m)
    kept = {m["id"] for m in out}
    for m in p.get("milestones") or []:
        if m.get("id") not in kept and settled(m) and ((m.get("approval") or {}).get("status") or live_bill(m, bills)):
            raise HTTPException(status_code=400, detail=f"“{m.get('title')}” {settled(m)}, so it can't be removed")
    if now and not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="Making a bill needs the Billing → manage permission")
    r = await db.projects.update_one({"id": project_id, "milestones": p.get("milestones")} if "milestones" in p else {"id": project_id}, {"$set": {"milestones": out, "stage_bills": body.bills, "updated_at": _now()}})
    if not r.matched_count:
        raise HTTPException(status_code=409, detail="Somebody changed these stages just now. Look at them again, then save.")
    await log_activity(user, "stages_saved", "project", project_id, f"{p['name']} · {len(out)} stages · {rs(sum(m.get('amount') or 0 for m in out))}")
    from routes_reminders import remember_base
    await remember_base(request)
    made = []
    for sid in now:
        res = await bill_stage(await db.projects.find_one({"id": project_id}, {"_id": 0}), sid, user["name"])
        if res.get("bill"):
            made.append({"number": res["bill"]["number"], "id": res["bill"]["id"], "sent": res["sent"], "why": res["why"]})
        elif res.get("problem"):
            made.append({"problem": res["problem"]})
    return {**await _view(project_id, user), "made": made}


# ───────────────────────────── one stage ─────────────────────────────
def _stage(p: dict, sid: str) -> dict:
    m = next((m for m in p.get("milestones") or [] if m.get("id") == sid), None)
    if not m:
        raise HTTPException(status_code=404, detail="That stage isn't there any more")
    return m


class AskIn(BaseModel):
    message: Optional[str] = ""
    link: Optional[str] = None
    details: Optional[str] = None
    channels: List[str] = ["email", "whatsapp"]


async def _client(p: dict) -> dict:
    return await db.clients.find_one({"id": p.get("client_id")}, {"_id": 0, "credentials": 0}) or {}


@router.post("/projects/{project_id}/stages/{sid}/ask")
async def ask_stage(project_id: str, sid: str, body: AskIn, request: Request, user: dict = Depends(get_current_user)):
    """Ask the client to approve a stage. They answer in their login or on the private link in the answer."""
    p = await _change(project_id, user)
    m = _stage(p, sid)
    a = m.get("approval") or {}
    if a.get("status") == "approved":
        raise HTTPException(status_code=400, detail="The client has approved this already")
    new = {"status": "asked", "token": a.get("token") or secrets.token_urlsafe(18), "asked_at": _now(), "asked_by": user["name"], "message": (body.message or "").strip()[:1500], "rounds": a.get("rounds") or []}
    sets = {"milestones.$.approval": new, "milestones.$.needs_ok": True, "updated_at": _now()}
    if body.link is not None:
        sets["milestones.$.link"] = _link(body.link)
    if body.details is not None:
        sets["milestones.$.details"] = body.details.strip()[:2000]
    r = await db.projects.update_one({"id": project_id, "milestones": {"$elemMatch": {"id": sid, "approval": m.get("approval")}}}, {"$set": sets})
    if not r.modified_count:
        raise HTTPException(status_code=409, detail="This stage changed just now. Look at it again.")
    from routes_reminders import remember_base
    await remember_base(request)
    msg = await ask_message(p, await _client(p), m["title"], new["message"], float(m.get("amount") or 0), False, new["token"])
    sent = await send_ask(msg, user["name"], project_id, body.channels)
    await log_activity(user, "stage_approval_asked", "project", project_id, f"{p['name']} · {m['title']}" + (f" · {', '.join(sent['to'])}" if sent["sent"] else ""))
    return {**await _view(project_id, user), "ask": sent}


@router.post("/projects/{project_id}/stages/{sid}/withdraw")
async def withdraw_stage(project_id: str, sid: str, user: dict = Depends(get_current_user)):
    """Take the question back: the link says so, and the stage can be changed again."""
    p = await _change(project_id, user)
    m = _stage(p, sid)
    a = m.get("approval") or {}
    if a.get("status") != "asked":
        raise HTTPException(status_code=400, detail="Nothing is waiting for the client here")
    last = (a.get("rounds") or [])[-1:]
    new = {**last[0], "token": a["token"], "rounds": a["rounds"], "message": ""} if last else {"token": a["token"], "rounds": []}
    r = await db.projects.update_one({"id": project_id, "milestones": {"$elemMatch": {"id": sid, "approval.status": "asked"}}}, {"$set": {"milestones.$.approval": new, "updated_at": _now()}})
    if not r.modified_count:
        raise HTTPException(status_code=409, detail="The client has just answered")
    await log_activity(user, "stage_approval_withdrawn", "project", project_id, f"{p['name']} · {m['title']}")
    return await _view(project_id, user)


class YesIn(BaseModel):
    name: str = ""
    comment: Optional[str] = ""


def _made(bill: Optional[dict]) -> Optional[dict]:
    b = (bill or {}).get("bill")
    return {"id": b["id"], "number": b["number"], "sent": bill["sent"], "why": bill["why"]} if b else {"problem": bill["problem"]} if (bill or {}).get("problem") else None


@router.post("/projects/{project_id}/stages/{sid}/approve")
async def approve_for_client(project_id: str, sid: str, body: YesIn, request: Request, user: dict = Depends(get_current_user)):
    """The client said yes by phone, on WhatsApp or in a meeting: write it down. It counts like their own yes."""
    p = await _change(project_id, user)
    _stage(p, sid)
    r = await answer_stage(p, sid, True, body.name, body.comment or "", "team", request, by=user["name"])
    if r.get("already"):
        raise HTTPException(status_code=400, detail="The client has approved this already")
    return {**await _view(project_id, user), "made": [x for x in [_made(r.get("bill"))] if x]}


@router.post("/projects/{project_id}/stages/{sid}/reopen")
async def reopen_stage(project_id: str, sid: str, user: dict = Depends(get_current_user)):
    """Written down by mistake: take a yes back. Not when the client gave it themselves, and not while there is a bill."""
    p = await _change(project_id, user)
    m = _stage(p, sid)
    a = m.get("approval") or {}
    if a.get("status") != "approved" and not m.get("done"):
        raise HTTPException(status_code=400, detail="This stage is open already")
    if a.get("status") == "approved" and a.get("via") != "team":
        raise HTTPException(status_code=400, detail="The client gave this yes themselves, so it stays. Add an extra for more work.")
    if live_bill(m, await bills_of([project_id])):
        raise HTTPException(status_code=400, detail="Cancel its bill first")
    new = {"token": a["token"], "rounds": a.get("rounds") or []} if a.get("token") else None
    await db.projects.update_one({"id": project_id, "milestones.id": sid}, {"$set": {"milestones.$.approval": new, "milestones.$.done": False, "milestones.$.bill": None, "updated_at": _now()}})
    await log_activity(user, "stage_reopened", "project", project_id, f"{p['name']} · {m['title']}")
    return await _view(project_id, user)


@router.post("/projects/{project_id}/stages/{sid}/bill")
async def bill_now(project_id: str, sid: str, request: Request, user: dict = Depends(get_current_user)):
    """Make the bill of a stage now: an advance, or one whose bill couldn't be made before."""
    p = await _change(project_id, user)
    m = _stage(p, sid)
    if not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="Making a bill needs the Billing → manage permission")
    if float(m.get("amount") or 0) <= 0:
        raise HTTPException(status_code=400, detail="This stage has no amount to bill")
    if (m.get("approval") or {}).get("status") in ("asked", "changes"):
        raise HTTPException(status_code=400, detail="The client hasn't approved this yet")
    from routes_reminders import remember_base
    await remember_base(request)
    r = await bill_stage(p, sid, user["name"])
    if not r.get("bill"):
        raise HTTPException(status_code=400, detail=r.get("problem") or f"This stage is {r.get('skipped')}")
    await log_activity(user, "stage_billed", "billing_doc", r["bill"]["id"], f"{r['bill']['number']} · {p['name']} · {m['title']}")
    return {**await _view(project_id, user), "made": [_made(r)]}


# ───────────────────────────── extras ─────────────────────────────
class ExtraIn(BaseModel):
    title: str
    details: Optional[str] = ""
    link: Optional[str] = ""
    price: float = Field(0, ge=0, le=1e10, allow_inf_nan=False)       # before GST; 0 = included
    days: int = Field(0, ge=0, le=365)                                # how much later the project ends
    bill_when: str = "approval"                                       # yes: right after the client's yes · approval: when the finished work is approved


async def _extra(pid: str, eid: str) -> dict:
    x = await db.project_extras.find_one({"id": eid, "project_id": pid}, {"_id": 0})
    if not x:
        raise HTTPException(status_code=404, detail="That extra isn't there any more")
    return x


def _clean_extra(body: ExtraIn) -> dict:
    title = " ".join((body.title or "").split())[:200]
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="Say in a few words what the extra work is")
    if body.bill_when not in ("yes", "approval"):
        raise HTTPException(status_code=400, detail="Bill it right after the client's yes, or when the finished work is approved")
    return {"title": title, "details": (body.details or "").strip()[:2000], "link": _link(body.link), "price": round(body.price, 2), "days": body.days, "bill_when": body.bill_when}


@router.post("/projects/{project_id}/extras")
async def add_extra(project_id: str, body: ExtraIn, user: dict = Depends(get_current_user)):
    p = await _change(project_id, user)
    x = {"id": str(uuid.uuid4()), "project_id": project_id, "client_id": p["client_id"], **_clean_extra(body), "status": "draft", "token": secrets.token_urlsafe(18), "from_client": False,
         "created_at": _now(), "updated_at": _now(), "created_by": user["id"], "created_by_name": user["name"]}
    await db.project_extras.insert_one(dict(x))
    await log_activity(user, "extra_added", "project", project_id, f"{p['name']} · {x['title']} · {rs(x['price'])}")
    return {**await _view(project_id, user), "extra_id": x["id"]}


@router.put("/projects/{project_id}/extras/{eid}")
async def change_extra(project_id: str, eid: str, body: ExtraIn, user: dict = Depends(get_current_user)):
    p = await _change(project_id, user)
    x = await _extra(project_id, eid)
    if x["status"] in ("asked", "approved"):
        raise HTTPException(status_code=400, detail="The client is looking at it. Take the question back first." if x["status"] == "asked" else "The client said yes to this, so it stays as it is")
    r = await db.project_extras.update_one({"id": eid, "status": x["status"]}, {"$set": {**_clean_extra(body), "status": "draft" if x["status"] in ("declined", "withdrawn") else x["status"], "updated_at": _now()}})
    if not r.matched_count:
        raise HTTPException(status_code=409, detail="This changed just now. Look at it again.")
    await log_activity(user, "extra_changed", "project", project_id, f"{p['name']} · {body.title[:120]}")
    return await _view(project_id, user)


@router.post("/projects/{project_id}/extras/{eid}/ask")
async def ask_extra(project_id: str, eid: str, body: AskIn, request: Request, user: dict = Depends(get_current_user)):
    p = await _change(project_id, user)
    x = await _extra(project_id, eid)
    if x["status"] == "approved":
        raise HTTPException(status_code=400, detail="The client said yes to this already")
    if x["status"] == "requested" and not x.get("priced") and float(x.get("price") or 0) <= 0 and not x.get("details"):
        raise HTTPException(status_code=400, detail="Add the price first, or say what it includes if it costs nothing")
    msg_text = (body.message or "").strip()[:1500]
    r = await db.project_extras.update_one({"id": eid, "status": x["status"]}, {"$set": {"status": "asked", "asked_at": _now(), "asked_by": user["name"], "message": msg_text, "updated_at": _now()},
                                                                                "$unset": {"answered_at": "", "name": "", "comment": "", "via": ""}})
    if not r.modified_count:
        raise HTTPException(status_code=409, detail="This changed just now. Look at it again.")
    from routes_reminders import remember_base
    await remember_base(request)
    msg = await ask_message(p, await _client(p), x["title"], msg_text, float(x.get("price") or 0), True, x["token"])
    sent = await send_ask(msg, user["name"], project_id, body.channels)
    await log_activity(user, "extra_asked", "project", project_id, f"{p['name']} · {x['title']} · {rs(x['price'])}")
    return {**await _view(project_id, user), "ask": sent}


@router.post("/projects/{project_id}/extras/{eid}/withdraw")
async def withdraw_extra(project_id: str, eid: str, user: dict = Depends(get_current_user)):
    p = await _change(project_id, user)
    x = await _extra(project_id, eid)
    r = await db.project_extras.update_one({"id": eid, "status": {"$in": ["asked", "requested"]}}, {"$set": {"status": "withdrawn", "updated_at": _now()}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="Nothing is waiting for the client here")
    await log_activity(user, "extra_withdrawn", "project", project_id, f"{p['name']} · {x['title']}")
    return await _view(project_id, user)


class AnswerIn(BaseModel):
    yes: bool
    name: str = ""
    comment: Optional[str] = ""


@router.post("/projects/{project_id}/extras/{eid}/answer")
async def answer_for_client(project_id: str, eid: str, body: AnswerIn, request: Request, user: dict = Depends(get_current_user)):
    """The client answered by phone or on WhatsApp: write it down."""
    p = await _change(project_id, user)
    x = await _extra(project_id, eid)
    if x["status"] == "withdrawn":
        raise HTTPException(status_code=400, detail="This extra was taken back")
    r = await answer_extra(x, body.yes, body.name, body.comment or "", "team", request, by=user["name"])
    if r.get("already"):
        raise HTTPException(status_code=400, detail="The client has answered this already")
    return {**await _view(p["id"], user), "made": [x for x in [_made(r.get("bill"))] if x]}


@router.delete("/projects/{project_id}/extras/{eid}")
async def delete_extra(project_id: str, eid: str, user: dict = Depends(get_current_user)):
    p = await _change(project_id, user)
    x = await _extra(project_id, eid)
    if x["status"] == "approved":
        raise HTTPException(status_code=400, detail="The client said yes to this, so it stays")
    await db.project_extras.delete_one({"id": eid, "status": x["status"]})
    await log_activity(user, "extra_deleted", "project", project_id, f"{p['name']} · {x['title']}")
    return await _view(project_id, user)


# ───────────────────────────── the client ─────────────────────────────
class ClientAnswer(BaseModel):
    answer: str                              # yes | changes (a stage) · yes | no (an extra)
    name: str = ""
    comment: Optional[str] = ""


async def _shown(p: dict, m: Optional[dict], x: Optional[dict]) -> dict:
    from routes_billing import company_profile
    co = await company_profile()
    out = public_stage(p, m) if m else public_extra(p["name"], x)
    if out["status"] == "approved":
        sid = m["id"] if m else x.get("stage_id")
        b = await db.billing_docs.find_one({"stage_id": sid, "status": {"$nin": ["draft", "cancelled"]}}, {"_id": 0, "number": 1, "share_token": 1, "total": 1, "status": 1}) if sid else None
        out["bill"] = {"number": b["number"], "total": b["total"], "status": b["status"], "path": f"/share/{b['share_token']}"} if b else None
    c = await db.clients.find_one({"id": p.get("client_id")}, {"_id": 0, "name": 1}) or {}
    return {**out, "client": c.get("name") or "", "gst": bool(co.get("gstin")), "company": {k: co.get(k) for k in ("legal_name", "trade_name", "logo", "email", "phone", "website")}}


async def _answer(p: dict, m: Optional[dict], x: Optional[dict], body: ClientAnswer, via: str, request: Request) -> dict:
    if body.answer not in (("yes", "changes") if m else ("yes", "no")):
        raise HTTPException(status_code=400, detail="Choose one of the two answers")
    yes = body.answer == "yes"
    if m:
        await answer_stage(p, m["id"], yes, body.name, body.comment or "", via, request)
    else:
        await answer_extra(x, yes, body.name, body.comment or "", via, request)


@router.get("/share/approval/{token}")
async def approval_page(token: str):
    return await _shown(*await by_token(token))


@router.post("/share/approval/{token}")
async def approval_answer(token: str, body: ClientAnswer, request: Request):
    await _answer(*await by_token(token), body, "link", request)
    return await _shown(*await by_token(token))


async def _mine(token: str, pu: dict):
    p, m, x = await by_token(token)
    if p.get("client_id") != pu["client_id"]:
        raise HTTPException(status_code=404, detail="This isn't here any more")
    return p, m, x


@router.get("/portal/approvals")
async def portal_approvals(pu: dict = Depends(get_portal_user)):
    """What this client is asked about, and the projects they can ask for extra work on."""
    from routes_billing import company_profile
    projects = await db.projects.find({"client_id": pu["client_id"], "kind": {"$ne": "internal"}}, {"_id": 0, "id": 1, "name": 1, "status": 1}).sort("created_at", -1).to_list(300)
    names = {p["id"]: p["name"] for p in projects}
    asked = [{"title": x["title"], "project": names[x["project_id"]], "at": x["created_at"]} for x in
             await db.project_extras.find({"client_id": pu["client_id"], "status": "requested"}, {"_id": 0}).sort("created_at", -1).to_list(50) if x["project_id"] in names]
    return {"waiting": await waiting_for(pu["client_id"]), "requested": asked, "projects": [{"id": p["id"], "name": p["name"]} for p in projects if p.get("status") != "on_hold"],
            "gst": bool((await company_profile()).get("gstin"))}


@router.post("/portal/approvals/{token}")
async def portal_answer(token: str, body: ClientAnswer, request: Request, pu: dict = Depends(get_portal_user)):
    p, m, x = await _mine(token, pu)
    body.name = body.name or pu.get("name") or ""
    await _answer(p, m, x, body, "portal", request)
    return await _shown(*await by_token(token))


class RequestIn(BaseModel):
    project_id: str
    title: str
    details: Optional[str] = ""


@router.post("/portal/extras")
async def portal_request(body: RequestIn, pu: dict = Depends(get_portal_user)):
    """The client asks for something that wasn't agreed. We answer with a price; nothing starts before their yes."""
    p = await db.projects.find_one({"id": body.project_id, "client_id": pu["client_id"], "kind": {"$ne": "internal"}}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    title = " ".join((body.title or "").split())[:200]
    if len(title) < 3:
        raise HTTPException(status_code=400, detail="Say in a few words what you'd like")
    if await db.project_extras.count_documents({"client_id": pu["client_id"], "status": "requested"}) >= 20:
        raise HTTPException(status_code=429, detail="You have 20 requests open already. We'll come back to you on those first.")
    now = _now()
    x = {"id": str(uuid.uuid4()), "project_id": p["id"], "client_id": p["client_id"], "title": title, "details": (body.details or "").strip()[:2000], "link": "", "price": 0, "days": 0, "bill_when": "approval",
         "status": "requested", "token": secrets.token_urlsafe(18), "from_client": True, "requested_by": pu.get("name") or "", "created_at": now, "updated_at": now, "created_by": None, "created_by_name": pu.get("name") or "The client"}
    await db.project_extras.insert_one(dict(x))
    await _log(p, title, "extra_requested", pu.get("name") or "The client", "portal", "")
    await _tell_team(p, f"A client asks for something extra: {title}", f"{pu.get('name') or 'The client'} waits for a price", money=not (p.get("team_member_ids") or p.get("created_by")))
    return {"ok": True}
