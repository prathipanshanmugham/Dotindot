"""Maintenance plans (Finance → Maintenance plans). What a plan is and how it bills: plans.py.

GET  /plans                     the plans this person can see, with totals      (`billing` or `finance.revenue`)
GET  /plans/suggestions         projects with a repeating fee that nobody bills any more, ready to become plans
GET  /plans/{id}                one plan: its bills, what comes next, its history
POST /plans, /plans/bulk        start a plan, or several at once                 (`billing.manage`)
PUT  /plans/{id}                change it; a new price counts from the next bill, or replaces one that was wrong all along
POST /plans/{id}/pause, /resume, /end, /bill-now
"""
import math
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from auth import get_current_user, log_activity
from billing_auto import rs
from clock import ist_today
from database import db
from locations_util import branch_names
from permissions import check_branch_write, has_permission
from plans import DAYS_BEFORE, WAYS, _now, after, as_projects, bill_day, coming, make_bill, new_plan, next_start, period_text, place_of_plan, price_on, state
from revenue import CYCLE_LABEL, CYCLES, SERVICES, add_months, infer_service, monthly, to_date
from scope import outside, visible

router = APIRouter()


def _need(user: dict, manage: bool = False):
    if manage and not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="Starting and changing plans needs the Billing → manage permission")
    if not has_permission(user, "billing", "finance.revenue", "billing.manage"):
        raise HTTPException(status_code=403, detail="Maintenance plans need the Billing or MRR & ARR permission")


# ───────────────────────────── what a plan looks like on screen ─────────────────────────────
def money_per(amount: float, cycle: str) -> str:
    return f"{rs(amount)} / {CYCLE_LABEL.get(cycle, 'month')}"


def view(plan: dict, clients: dict, projects: dict, places: dict, today: Optional[date] = None) -> dict:
    today = today or ist_today()
    now, st, nxt = price_on(plan, today), state(plan, today), next_start(plan)
    later = next((p for p in sorted(plan.get("prices") or [], key=lambda p: p["from"]) if to_date(p["from"]) > today and p is not now), None)
    c, pr = clients.get(plan["client_id"]) or {}, projects.get(plan.get("project_id")) or {}
    branch = pr.get("branch_id") or c.get("branch_id")
    row = {"billing_type": "recurring", "recurring_amount": now["amount"], "billing_cycle": now.get("cycle")}
    return {**{k: plan.get(k) for k in ("id", "client_id", "project_id", "name", "service", "start_date", "next_bill_date", "end_date", "auto", "days_before", "due_days", "bill_note",
                                        "note", "created_at", "created_by", "created_by_name", "problem", "end_reason")},
            "client_name": c.get("name") or "No client", "project_name": pr.get("name"), "branch_id": branch, "branch_name": places.get(branch, ""),
            "service_label": SERVICES.get(plan.get("service") or "", ""), "state": st, "amount": float(now["amount"]), "cycle": now.get("cycle") or "monthly",
            "label": money_per(now["amount"], now.get("cycle") or "monthly"), "mrr": monthly(row) if st == "active" else 0.0, "worth_a_month": monthly(row),
            "bills_at": {"amount": float(price_on(plan, nxt or today)["amount"]), "cycle": price_on(plan, nxt or today).get("cycle") or "monthly"},
            "new_price": {"amount": float(later["amount"]), "cycle": later.get("cycle"), "from": later["from"], "label": money_per(later["amount"], later.get("cycle") or "monthly")} if later else None,
            "next": {"start": nxt.isoformat(), "period": period_text(plan, nxt), "made_on": max(bill_day(plan, nxt), today).isoformat(), "amount": float(price_on(plan, nxt)["amount"])} if nxt else None,
            "paused_since": next((p["from"] for p in plan.get("pauses") or [] if not p.get("to")), None) if st == "paused" else None}


async def _maps(plans: List[dict]):
    clients = {c["id"]: c for c in await db.clients.find({"id": {"$in": [p["client_id"] for p in plans]}}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "contacts": 1, "billing": 1}).to_list(20000)}
    projects = {p["id"]: p for p in await db.projects.find({"id": {"$in": [p.get("project_id") for p in plans if p.get("project_id")]}}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1}).to_list(20000)}
    return clients, projects, await branch_names()


async def sheet_rows(plans: List[dict]) -> List[dict]:
    """Plans as rows for a download or a report."""
    maps = await _maps(plans)
    return [{**v, "state": {"active": "Running", "upcoming": "Starts later", "paused": "Paused", "ended": "Ended"}[v["state"]], "cycle": CYCLE_LABEL.get(v["cycle"], "month"),
             "next_bill": (v["next"] or {}).get("start"), "way": "Sent by itself" if v["auto"] == "send" else "Draft to check"} for v in (view(p, *maps) for p in plans)]


async def plans_of(client_id: str) -> List[dict]:
    """A client's plans as they are shown (client page, client login, the assistant)."""
    rows = await db.plans.find({"client_id": client_id}, {"_id": 0}).to_list(500)
    maps = await _maps(rows)
    order = {"active": 0, "upcoming": 1, "paused": 2, "ended": 3}
    return sorted((view(p, *maps) for p in rows), key=lambda p: (order[p["state"]], p["next_bill_date"] or "9", p["name"]))


def for_client(p: dict) -> dict:
    """What a client sees of their own plan."""
    return {**{k: p[k] for k in ("name", "state", "amount", "cycle", "label", "start_date", "end_date", "new_price")},
            "next_bill_date": (p["next"] or {}).get("start"), "next_amount": (p["next"] or {}).get("amount"), "next_period": (p["next"] or {}).get("period")}


async def _get(user: dict, pid: str, write: bool = False) -> dict:
    p = await db.plans.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Plan not found")
    if await outside("plans", p, user):
        raise HTTPException(status_code=403, detail="This plan belongs to a location outside your access")
    if write:
        check_branch_write(user, await place_of_plan(p), p.get("created_by"))
    return p


@router.get("/plans")
async def list_plans(client_id: Optional[str] = None, project_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    _need(user)
    q = {**({"client_id": client_id} if client_id else {}), **({"project_id": project_id} if project_id else {})}
    rows = (await visible(user)).only("plans", await db.plans.find(q, {"_id": 0}).to_list(20000))
    maps, today = await _maps(rows), ist_today()
    out = sorted((view(p, *maps, today) for p in rows), key=lambda p: ({"active": 0, "upcoming": 0, "paused": 1, "ended": 2}[p["state"]], p["next_bill_date"] or "9", p["client_name"]))
    until = today + timedelta(days=30)
    soon = [b for p in rows if p.get("status") == "active" for b in coming(p, 12, until)]
    return {"plans": out, "can_manage": has_permission(user, "billing.manage"),
            "totals": {"mrr": round(sum(p["mrr"] for p in out), 2), "active": sum(1 for p in out if p["state"] in ("active", "upcoming")),
                       "paused": sum(1 for p in out if p["state"] == "paused"), "ended": sum(1 for p in out if p["state"] == "ended"),
                       "next_30_days": round(sum(b["amount"] for b in soon), 2), "next_30_bills": len(soon), "problems": sum(1 for p in out if p["problem"] and p["state"] != "ended")}}


# ───────────────────────────── finished projects with a repeating fee ─────────────────────────────
async def _fees_without_plan(user: dict, project_id: Optional[str] = None) -> List[dict]:
    rows = await db.projects.find({"billing_type": "recurring", "recurring_amount": {"$gt": 0}, "kind": {"$ne": "internal"}, "plan_id": {"$in": [None, ""]}, **({"id": project_id} if project_id else {"plan_skip": {"$ne": True}})},
                                  {"_id": 0, "milestones": 0, "deliverables": 0}).to_list(20000)
    return (await visible(user)).only("projects", rows)


def _due_days_of(p: dict, today: date):
    """The bill days of a project's own fee around today, whatever its status and end date say: (the last one up to today, the next one)."""
    s, step = to_date(p.get("start_date")), CYCLES.get(p.get("billing_cycle") or "monthly", 1)
    if not s:
        return None, today
    k = max(0, ((today.year - s.year) * 12 + today.month - s.month) // step - 1)
    last, d = None, add_months(s, k * step)
    while d <= today:
        last, k = d, k + 1
        d = add_months(s, k * step)
    return last, d


@router.get("/plans/suggestions")
async def suggestions(project_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    """Projects with a repeating fee and no plan. A finished one isn't billed any more; one that still runs is billed by hand. Each comes with a
    filled-in plan to check: nothing starts until somebody says so."""
    _need(user)
    rows, today = await _fees_without_plan(user, project_id), ist_today()
    clients = {c["id"]: c for c in await db.clients.find({"id": {"$in": [p.get("client_id") for p in rows]}}, {"_id": 0, "id": 1, "name": 1, "status": 1, "contacts": 1, "billing": 1}).to_list(20000)}
    billed = {}
    async for b in db.billing_docs.find({"project_id": {"$in": [p["id"] for p in rows]}, "type": {"$in": ["invoice", "proforma"]}, "status": {"$ne": "cancelled"}}, {"_id": 0, "project_id": 1, "date": 1, "recurring_period": 1, "number": 1}):
        billed.setdefault(b["project_id"], []).append(b)
    out = []
    for p in rows:
        c = clients.get(p.get("client_id"))
        if not c:
            continue
        last, nxt = _due_days_of(p, today)
        late = bool(last and (today - last).days <= 31 and not any((b.get("recurring_period") == last.strftime("%Y-%m")) or (not b.get("recurring_period") and b["date"] >= last.isoformat()) for b in billed.get(p["id"], [])))
        first = last if late else nxt
        since = to_date(p.get("start_date")) or first
        contacts = [x for x in c.get("contacts") or [] if isinstance(x, dict)]
        out.append({"project_id": p["id"], "project": p["name"], "status": p.get("status"), "finished": p.get("status") == "completed", "client_id": c["id"], "client": c["name"],
                    "name": f"{p['name']} maintenance"[:120] if p.get("status") == "completed" and "maintenance" not in p["name"].lower() else p["name"][:120], "amount": float(p["recurring_amount"]), "cycle": p.get("billing_cycle") or "monthly",
                    "service": p.get("service") or infer_service(p["name"]), "next_bill_date": first.isoformat(), "late": late, "start_date": min(since, first).isoformat(),
                    "has_email": bool((c.get("billing") or {}).get("email") or any(x.get("email") for x in contacts))})
    out.sort(key=lambda r: (not r["finished"], r["next_bill_date"], r["client"]))
    return {"projects": out, "finished": sum(1 for r in out if r["finished"]), "worth_a_year": round(sum(r["amount"] * 12 / CYCLES[r["cycle"]] for r in out if r["finished"]), 2),
            "can_manage": has_permission(user, "billing.manage")}


@router.post("/plans/suggestions/{project_id}/skip")
async def skip_suggestion(project_id: str, user: dict = Depends(get_current_user)):
    """This project's fee doesn't need a plan: don't suggest it again."""
    _need(user, manage=True)
    p = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if await outside("projects", p, user):
        raise HTTPException(status_code=403, detail="This belongs to a location outside your access")
    await db.projects.update_one({"id": project_id}, {"$set": {"plan_skip": True}})
    await log_activity(user, "plan_suggestion_skipped", "project", project_id, p["name"])
    return {"ok": True}


# ───────────────────────────── start and change ─────────────────────────────
class PlanIn(BaseModel):
    client_id: str
    project_id: Optional[str] = None
    name: str
    service: Optional[str] = ""
    amount: float = Field(..., gt=0, le=1e10, allow_inf_nan=False)       # each time, before GST
    cycle: str = "monthly"
    next_bill_date: str                                                   # the first day of the first period it bills
    start_date: Optional[str] = None                                      # running since (for MRR); default: the first bill
    end_date: Optional[str] = None                                        # its last day; empty = until somebody ends it
    auto: str = "draft"                                                   # draft: we check and send · send: goes to the client by itself
    days_before: int = 0                                                  # make the bill this many days before the period starts
    due_days: Optional[int] = Field(None, ge=0, le=90)                    # days to pay; empty = the usual from Settings → Company
    bill_note: Optional[str] = ""                                         # printed under the line on every bill
    note: Optional[str] = ""                                              # for us only


class PlanUpdate(BaseModel):
    name: Optional[str] = None
    service: Optional[str] = None
    amount: Optional[float] = Field(None, gt=0, le=1e10, allow_inf_nan=False)
    cycle: Optional[str] = None
    price_from: str = "next"                                              # next: from the next bill on · always: it was never right
    next_bill_date: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    auto: Optional[str] = None
    days_before: Optional[int] = None
    due_days: Optional[int] = Field(None, ge=0, le=90)
    bill_note: Optional[str] = None
    note: Optional[str] = None


class BulkIn(BaseModel):
    plans: List[PlanIn] = Field(..., min_length=1, max_length=100)


def _day(v, what: str) -> Optional[date]:
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{what} must look like 2026-11-30")


def _check(cycle: str, service: Optional[str], auto: str, days_before: int, amount: float, user: dict):
    if cycle not in CYCLES:
        raise HTTPException(status_code=400, detail="A plan is billed every month, quarter, half-year or year")
    if service and service not in SERVICES:
        raise HTTPException(status_code=400, detail="Unknown service")
    if auto not in WAYS:
        raise HTTPException(status_code=400, detail="Bills are made as a draft to check, or sent to the client by themselves")
    if auto == "send" and user.get("is_agent"):
        raise HTTPException(status_code=403, detail="A person decides that bills go to clients by themselves. An AI connection can start a plan that makes drafts.")
    if days_before not in DAYS_BEFORE:
        raise HTTPException(status_code=400, detail=f"Bills are made {', '.join(map(str, DAYS_BEFORE))} days before the period starts")
    if not math.isfinite(amount):
        raise HTTPException(status_code=400, detail="Add what the client pays each time")


def _first_bill_ok(first: date, cycle: str):
    """One missed period can still be billed; more than that would send a client a pile of bills at once."""
    today = ist_today()
    if first < add_months(today, -CYCLES[cycle]):
        raise HTTPException(status_code=400, detail=f"That would make several bills at once. Pick a first bill date from {add_months(today, -CYCLES[cycle]).strftime('%d %b %Y')} on")
    if first > add_months(today, 25):
        raise HTTPException(status_code=400, detail="The first bill must be within two years")


async def _start(body: PlanIn, user: dict) -> dict:
    client = await db.clients.find_one({"id": body.client_id}, {"_id": 0, "credentials": 0})
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    project = None
    if body.project_id:
        project = await db.projects.find_one({"id": body.project_id}, {"_id": 0})
        if not project or project.get("client_id") != client["id"]:
            raise HTTPException(status_code=400, detail="That project isn't this client's")
        if await db.plans.find_one({"id": project.get("plan_id") or "", "status": {"$ne": "ended"}}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=400, detail=f"{project['name']} already has a plan")
    if await outside("projects" if project else "clients", project or client, user):
        raise HTTPException(status_code=403, detail="This client belongs to a location outside your access")
    check_branch_write(user, (project or {}).get("branch_id") or client.get("branch_id"), user["id"])
    name = " ".join((body.name or "").split())[:120]
    if not name:
        raise HTTPException(status_code=400, detail="Give the plan a name. It's printed on the bill.")
    _check(body.cycle, body.service, body.auto, body.days_before, body.amount, user)
    first = _day(body.next_bill_date, "The first bill date")
    if not first:
        raise HTTPException(status_code=400, detail="Add the date of the first bill")
    _first_bill_ok(first, body.cycle)
    since, end = _day(body.start_date, "Running since") or first, _day(body.end_date, "The last day")
    if since > first:
        raise HTTPException(status_code=400, detail="The plan can't start after its first bill")
    if end and end < first:
        raise HTTPException(status_code=400, detail="The last day must be after the first bill")
    p = new_plan(client_id=client["id"], project_id=body.project_id or None, name=name, service=body.service or (project or {}).get("service") or infer_service(name),
                 prices=[{"from": since.isoformat(), "amount": round(body.amount, 2), "cycle": body.cycle}], start_date=since.isoformat(), next_bill_date=first.isoformat(), anchor_day=first.day,
                 end_date=end.isoformat() if end else None, auto=body.auto, days_before=body.days_before, due_days=body.due_days, bill_note=(body.bill_note or "").strip()[:600],
                 note=(body.note or "").strip()[:1000], created_by=user["id"], created_by_name=user["name"],
                 history=[{"at": _now(), "by": user["name"], "event": f"started: {money_per(body.amount, body.cycle)}, first bill for {first.day} {first.strftime('%b %Y')}"}])
    await db.plans.insert_one(dict(p))
    if project and project.get("billing_type") == "recurring" and float(project.get("recurring_amount") or 0) > 0:      # the fee is billed by the plan from here on
        await db.projects.update_one({"id": project["id"]}, {"$set": {"plan_id": p["id"]}})
    await log_activity(user, "plan_started", "plan", p["id"], f"{name} · {client['name']} · {money_per(body.amount, body.cycle)}")
    return p


async def _shown(pid: str) -> dict:
    p = await db.plans.find_one({"id": pid}, {"_id": 0})
    return view(p, *await _maps([p]))


async def _bill_if_due(p: dict, user: dict) -> Optional[dict]:
    """A bill that is due today isn't left until tomorrow morning."""
    start = next_start(p)
    if not start or bill_day(p, start) > ist_today():
        return None
    r = await make_bill(p, start, user["name"])
    if r.get("bill"):
        await log_activity(user, "plan_bill_made", "billing_doc", r["bill"]["id"], f"{r['bill']['number']} · {r['bill']['client_name']} · {rs(r['bill']['total'])}" + (" · sent" if r["sent"] else ""))
        return {"id": r["bill"]["id"], "number": r["bill"]["number"], "total": r["bill"]["total"], "sent": r["sent"], "why": r["why"]}
    return {"problem": r["problem"]} if r.get("problem") else None


async def _base(request: Request):
    from routes_reminders import remember_base
    await remember_base(request)


@router.post("/plans")
async def start_plan(body: PlanIn, request: Request, user: dict = Depends(get_current_user)):
    _need(user, manage=True)
    await _base(request)
    p = await _start(body, user)
    bill = await _bill_if_due(p, user)
    return {**await _shown(p["id"]), "first_bill": bill}


@router.post("/plans/bulk")
async def start_plans(body: BulkIn, request: Request, user: dict = Depends(get_current_user)):
    """Start several plans. One that can't start says why; the others start."""
    _need(user, manage=True)
    await _base(request)
    out = []
    for x in body.plans:
        try:
            p = await _start(x, user)
            out.append({"project_id": x.project_id, "name": x.name, "id": p["id"], "first_bill": await _bill_if_due(p, user)})
        except HTTPException as e:
            out.append({"project_id": x.project_id, "name": x.name, "error": str(e.detail)})
    return {"results": out, "started": sum(1 for r in out if r.get("id")), "bills": sum(1 for r in out if (r.get("first_bill") or {}).get("number"))}


@router.get("/plans/{pid}")
async def get_plan(pid: str, user: dict = Depends(get_current_user)):
    _need(user)
    p = await _get(user, pid)
    from routes_billing import _public, keep_status
    bills = [_public(await keep_status(d)) for d in await db.billing_docs.find({"plan_id": pid}, {"_id": 0}).sort("plan_period", -1).to_list(500)]
    party = await db.clients.find_one({"id": p["client_id"]}, {"_id": 0, "contacts": 1, "billing": 1}) or {}
    from billing_auto import party_for
    to = party_for({**party, "name": "x"})
    return {**(await _shown(pid)), "coming": coming(p, 4), "history": list(reversed(p.get("history") or [])), "prices": p.get("prices"), "pauses": p.get("pauses"),
            "sends_to": {"email": to.email, "phone": to.phone}, "can_manage": has_permission(user, "billing.manage"),
            "billed": round(sum(d["total"] - (d.get("credited") or 0) for d in bills if d["status"] not in ("draft", "cancelled")), 2), "paid": round(sum(d.get("paid") or 0 for d in bills), 2),
            "bills": [{k: d.get(k) for k in ("id", "number", "date", "due_date", "total", "balance", "status", "title", "days_overdue", "plan_period")} for d in bills]}


@router.put("/plans/{pid}")
async def change_plan(pid: str, body: PlanUpdate, user: dict = Depends(get_current_user)):
    _need(user, manage=True)
    p = await _get(user, pid, write=True)
    if p.get("status") == "ended":
        raise HTTPException(status_code=400, detail="This plan has ended. Start a new one.")
    given, today, said = body.model_dump(exclude_unset=True), ist_today(), []
    sets: dict = {}
    if "name" in given:
        sets["name"] = " ".join((body.name or "").split())[:120]
        if not sets["name"]:
            raise HTTPException(status_code=400, detail="Give the plan a name. It's printed on the bill.")
    for k, n in (("bill_note", 600), ("note", 1000)):
        if k in given:
            sets[k] = (given[k] or "").strip()[:n]
    now = price_on(p, to_date(p.get("next_bill_date")) or today)
    cycle, amount = body.cycle or now.get("cycle") or "monthly", round(body.amount, 2) if body.amount else float(now["amount"])
    auto = body.auto or p.get("auto") or "draft"
    _check(cycle, body.service, auto if auto != p.get("auto") else "draft", body.days_before if body.days_before is not None else p.get("days_before") or 0, amount, user)
    for k in ("service", "auto", "days_before"):
        if given.get(k) is not None and given[k] != p.get(k):
            sets[k] = given[k]
    if "due_days" in given:
        sets["due_days"] = body.due_days
    if auto != p.get("auto"):
        said.append("bills go to the client by themselves" if auto == "send" else "bills wait as drafts to check")
    nxt = _day(given.get("next_bill_date"), "The next bill date") if given.get("next_bill_date") else to_date(p.get("next_bill_date"))
    if nxt and nxt.isoformat() != p.get("next_bill_date"):
        _first_bill_ok(nxt, cycle)
        done = await db.billing_docs.find_one({"plan_id": pid, "status": {"$ne": "cancelled"}, "plan_period": {"$gte": nxt.isoformat()}}, {"_id": 0, "number": 1, "plan_period": 1}, sort=[("plan_period", -1)])
        if done:
            raise HTTPException(status_code=400, detail=f"{done['number']} is already made for the period from {to_date(done['plan_period']).strftime('%d %b %Y')}. Pick a later date, or cancel that bill first.")
        sets.update(next_bill_date=nxt.isoformat(), anchor_day=nxt.day)
        said.append(f"next bill for {nxt.day} {nxt.strftime('%b %Y')}")
        never = not await db.billing_docs.find_one({"plan_id": pid, "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1})
        if not given.get("start_date") and (nxt.isoformat() < p["start_date"] or (never and p["start_date"] == p.get("next_bill_date"))):
            given["start_date"] = nxt.isoformat()                                                # it starts with its first bill
    prices = [dict(x) for x in p.get("prices") or []]
    if (amount, cycle) != (float(now["amount"]), now.get("cycle") or "monthly"):
        if body.price_from == "always" or not await db.billing_docs.find_one({"plan_id": pid, "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1}):
            prices = [{"from": p["start_date"], "amount": amount, "cycle": cycle}]            # nothing billed at the old price, or it was a typing mistake
            said.append(f"price corrected to {money_per(amount, cycle)}")
        else:
            start = (nxt or today).isoformat()
            prices = [x for x in prices if x["from"] < start] + [{"from": start, "amount": amount, "cycle": cycle}]
            said.append(f"{money_per(amount, cycle)} from {to_date(start).day} {to_date(start).strftime('%b %Y')}")
    if given.get("start_date"):
        since = _day(given["start_date"], "Running since")
        if since > (nxt or since) or (len(prices) > 1 and since.isoformat() >= prices[1]["from"]):
            raise HTTPException(status_code=400, detail="The plan can't start after its first bill")
        sets["start_date"], prices[0]["from"] = since.isoformat(), since.isoformat()
    if prices != p.get("prices"):
        sets["prices"] = prices
    if "end_date" in given:
        end = _day(given["end_date"], "The last day")
        if end and end < (to_date(sets.get("start_date") or p["start_date"])):
            raise HTTPException(status_code=400, detail="The last day must be after the plan starts")
        if end and end < today:
            raise HTTPException(status_code=400, detail="To stop a plan now, use End plan")
        if (end.isoformat() if end else None) != p.get("end_date"):
            sets["end_date"] = end.isoformat() if end else None
            said.append(f"last day {end.day} {end.strftime('%b %Y')}" if end else "runs until somebody ends it")
    if not sets:
        return await _shown(pid)
    sets["updated_at"] = _now()
    if {"auto", "next_bill_date", "prices"} & set(sets):
        sets["problem"] = None
    await db.plans.update_one({"id": pid}, {"$set": sets, "$push": {"history": {"at": _now(), "by": user["name"], "event": "changed" + (": " + ", ".join(said) if said else "")}}})
    await log_activity(user, "plan_changed", "plan", pid, f"{sets.get('name') or p['name']}" + (f" · {', '.join(said)}" if said else ""))
    return await _shown(pid)


class EndIn(BaseModel):
    end_date: Optional[str] = None        # default: today
    reason: Optional[str] = ""


class ResumeIn(BaseModel):
    next_bill_date: str


async def _made_ahead(p: dict, day: date) -> List[dict]:
    """Bills already made for periods that start after this day: somebody has to decide what happens to them."""
    rows = await db.billing_docs.find({"plan_id": p["id"], "status": {"$nin": ["cancelled", "credited"]}, "plan_period": {"$gt": day.isoformat()}}, {"_id": 0, "id": 1, "number": 1, "status": 1, "plan_period": 1}).to_list(50)
    return rows


@router.post("/plans/{pid}/pause")
async def pause_plan(pid: str, user: dict = Depends(get_current_user)):
    _need(user, manage=True)
    p = await _get(user, pid, write=True)
    if state(p) not in ("active", "upcoming"):
        raise HTTPException(status_code=400, detail="Only a running plan can be paused")
    today = ist_today()
    await db.plans.update_one({"id": pid, "status": "active"}, {"$set": {"status": "paused", "updated_at": _now(), "problem": None},
                                                                "$push": {"pauses": {"from": today.isoformat(), "to": None}, "history": {"at": _now(), "by": user["name"], "event": "paused: no bills until it goes on"}}})
    await log_activity(user, "plan_paused", "plan", pid, p["name"])
    return {**await _shown(pid), "made_ahead": await _made_ahead(p, today)}


@router.post("/plans/{pid}/resume")
async def resume_plan(pid: str, body: ResumeIn, request: Request, user: dict = Depends(get_current_user)):
    """Go on billing, from the day given."""
    _need(user, manage=True)
    p = await _get(user, pid, write=True)
    if p.get("status") != "paused":
        raise HTTPException(status_code=400, detail="This plan isn't paused")
    today, nxt = ist_today(), _day(body.next_bill_date, "The next bill date")
    if not nxt:
        raise HTTPException(status_code=400, detail="Add the date of the next bill")
    if nxt < today:
        raise HTTPException(status_code=400, detail="Pick today or a later date for the next bill")
    if await _made_ahead(p, nxt - timedelta(days=1)):
        raise HTTPException(status_code=400, detail="That period already has a bill. Pick a later date.")
    if p.get("end_date") and nxt > to_date(p["end_date"]):
        raise HTTPException(status_code=400, detail="That is after the plan's last day. Change the last day first.")
    _first_bill_ok(nxt, price_on(p, nxt).get("cycle") or "monthly")
    pauses = [{**x, "to": x.get("to") or today.isoformat()} for x in p.get("pauses") or []]
    await db.plans.update_one({"id": pid, "status": "paused"}, {"$set": {"status": "active", "pauses": pauses, "next_bill_date": nxt.isoformat(), "anchor_day": nxt.day, "updated_at": _now()},
                                                                "$push": {"history": {"at": _now(), "by": user["name"], "event": f"goes on: next bill for {nxt.day} {nxt.strftime('%b %Y')}"}}})
    await log_activity(user, "plan_resumed", "plan", pid, p["name"])
    await _base(request)
    bill = await _bill_if_due(await db.plans.find_one({"id": pid}, {"_id": 0}), user)
    return {**await _shown(pid), "first_bill": bill}


@router.post("/plans/{pid}/end")
async def end_plan(pid: str, body: EndIn, user: dict = Depends(get_current_user)):
    """The plan's last day. Today or earlier: it ends now; later: it goes on until then."""
    _need(user, manage=True)
    p = await _get(user, pid, write=True)
    if state(p) == "ended":
        raise HTTPException(status_code=400, detail="This plan has already ended")
    today = ist_today()
    end = _day(body.end_date, "The last day") or today
    start = to_date(p["start_date"])
    if end < start:
        end = start if start <= today else end
    if end < start and start > today:                     # it never ran
        end = start - timedelta(days=1)
    now = end <= today or start > today
    sets = {"end_date": end.isoformat(), "end_reason": (body.reason or "").strip()[:300], "updated_at": _now(), "problem": None, **({"status": "ended"} if now else {})}
    await db.plans.update_one({"id": pid}, {"$set": sets, "$push": {"history": {"at": _now(), "by": user["name"], "event": ("ended" if now else f"ends on {end.day} {end.strftime('%b %Y')}") + (f": {sets['end_reason']}" if sets["end_reason"] else "")}}})
    await log_activity(user, "plan_ended", "plan", pid, f"{p['name']} · last day {end.strftime('%d %b %Y')}")
    return {**await _shown(pid), "made_ahead": await _made_ahead(p, end)}


class BillNowIn(BaseModel):
    start: Optional[str] = None           # the period meant: a second press of the button doesn't bill the one after


@router.post("/plans/{pid}/bill-now")
async def bill_now(pid: str, request: Request, body: BillNowIn = BillNowIn(), user: dict = Depends(get_current_user)):
    """Make the next bill today instead of waiting for its day."""
    _need(user, manage=True)
    p = await _get(user, pid, write=True)
    start = next_start(p)
    if not start:
        raise HTTPException(status_code=400, detail="This plan has nothing to bill: it's paused, or it has ended")
    if body.start and body.start != start.isoformat():
        raise HTTPException(status_code=409, detail="That bill has just been made")
    if start >= add_months(ist_today(), CYCLES.get(price_on(p, start).get("cycle") or "monthly", 1)):
        raise HTTPException(status_code=400, detail=f"The next bill is for {period_text(p, start)}. That's too far ahead to bill now.")
    await _base(request)
    r = await make_bill(p, start, user["name"])
    if r.get("problem"):
        raise HTTPException(status_code=400, detail=r["problem"])
    if not r.get("bill"):
        raise HTTPException(status_code=400, detail="That bill has just been made")
    await log_activity(user, "plan_bill_made", "billing_doc", r["bill"]["id"], f"{r['bill']['number']} · {r['bill']['client_name']} · {rs(r['bill']['total'])}" + (" · sent" if r["sent"] else ""))
    return {**await _shown(pid), "bill": {"id": r["bill"]["id"], "number": r["bill"]["number"], "sent": r["sent"], "why": r["why"]}}
