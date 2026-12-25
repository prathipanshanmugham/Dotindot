"""MRR & ARR (Finance → MRR & ARR, permission `finance.revenue`).

GET  /revenue/summary          today's MRR / ARR, a 12-month trend with new / growth / shrink / lost, MRR by client,
                               service and branch, renewals coming up, and this month's recurring bills.
POST /revenue/draft-invoices   draft GST invoices for this month's recurring bills that aren't invoiced yet
                               (also needs `billing.manage`). Drafts are ordinary invoices: check and send them in Billing.
Maintenance plans count here like recurring projects, and make their own bills (plans.py).
"""
import re
from datetime import date, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from database import db
from auth import get_current_user, log_activity
from permissions import has_permission, branch_scope
from locations_util import project_location
from plain import words
from plans import coming, period_text, plan_projects, price_on
from revenue import (ACTIVE_STATUSES, CYCLE_LABEL, SERVICES, SERVICE_TAG, add_months, bill_dates, is_recurring, ist_today, live_on, monthly,
                     months_back, movement, mrr_in_month, period_label, to_date, ym)

router = APIRouter()


def _need(user: dict, manage: bool = False):
    if not has_permission(user, "finance.revenue"):
        raise HTTPException(status_code=403, detail="MRR & ARR needs the Finance → MRR & ARR permission")
    if manage and not has_permission(user, "billing.manage"):
        raise HTTPException(status_code=403, detail="Drafting invoices needs the Billing → manage permission")


async def _scope(user: dict, branch: Optional[str]):
    """Client projects and maintenance plans this person can see (their clients, or run from their locations), optionally one location's,
    with their clients. Each gets `_loc`: the location it belongs to. A plan's rows carry `of_plan`."""
    branches = branch_scope(user)
    if branch and branch not in ("all", "none") and branches is not None and branch not in branches:
        raise HTTPException(status_code=403, detail="That location is outside your access")
    clients = {c["id"]: c for c in await db.clients.find({}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "status": 1, "billing": 1, "contacts": 1,
                                                              "state": 1, "region": 1, "city": 1}).to_list(20000)}
    cb = {cid: c.get("branch_id") for cid, c in clients.items()}
    projects = []
    for p in await db.projects.find({"client_id": {"$in": list(clients)}, "kind": {"$ne": "internal"}}, {"_id": 0, "milestones": 0, "deliverables": 0}).to_list(20000) + await plan_projects(clients):
        p["_loc"] = project_location(p, cb)
        if branches is not None and cb.get(p["client_id"]) not in branches and p.get("branch_id") not in branches:
            continue
        if branch == "none" and p["_loc"]:
            continue
        if branch and branch not in ("all", "none") and p["_loc"] != branch:
            continue
        projects.append(p)
    keep = {p["client_id"] for p in projects}
    if branches is not None:
        keep |= {cid for cid, b in cb.items() if b in branches}
    return {cid: c for cid, c in clients.items() if cid in keep}, projects


async def _invoiced(project_ids: List[str], month: str) -> Dict[str, dict]:
    """Invoices already raised for a project's bill in this month (drafted from here, or made by hand in that month)."""
    if not project_ids:
        return {}
    first = f"{month}-01"
    y, m = int(month[:4]), int(month[5:7])
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).isoformat()
    rows = await db.billing_docs.find({"project_id": {"$in": project_ids}, "type": {"$in": ["invoice", "proforma"]}, "status": {"$ne": "cancelled"},
                                       "$or": [{"recurring_period": month}, {"recurring_period": {"$exists": False}, "date": {"$gte": first, "$lte": last}}]},
                                      {"_id": 0, "id": 1, "number": 1, "project_id": 1, "status": 1, "total": 1, "type": 1}).to_list(20000)
    return {r["project_id"]: r for r in rows}


def _bills_for_month(projects: List[dict], clients: Dict[str, dict], y: int, m: int) -> List[dict]:
    first, last = date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    out = []
    for p in projects:
        if p.get("status") in ("on_hold",) or p.get("of_plan"):          # a plan's own bills: _plan_bills
            continue
        for d in bill_dates(p, first, last):
            c = clients.get(p.get("client_id")) or {}
            out.append({"project_id": p["id"], "project": p["name"], "client_id": p.get("client_id"), "client": c.get("name", ""),
                        "bill_date": d.isoformat(), "amount": float(p.get("recurring_amount") or 0), "cycle": p.get("billing_cycle") or "monthly",
                        "period": period_label(p, d)})
    return sorted(out, key=lambda b: (b["bill_date"], b["client"]))


async def _plan_bills(plan_ids: List[str], clients: Dict[str, dict], y: int, m: int) -> List[dict]:
    """The month's bills of maintenance plans: the ones made, and the ones still to come (they make themselves)."""
    first, last = date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    out, plans = [], await db.plans.find({"id": {"$in": plan_ids}}, {"_id": 0, "history": 0}).to_list(20000)
    names = {p["id"]: p for p in plans}
    async for d in db.billing_docs.find({"plan_id": {"$in": plan_ids}, "status": {"$ne": "cancelled"}, "plan_period": {"$gte": first.isoformat(), "$lte": last.isoformat()}},
                                        {"_id": 0, "id": 1, "number": 1, "status": 1, "subtotal": 1, "plan_id": 1, "plan_period": 1}):
        p = names[d["plan_id"]]
        out.append({"plan_id": p["id"], "project_id": None, "project": p["name"], "client_id": p["client_id"], "client": (clients.get(p["client_id"]) or {}).get("name", ""), "bill_date": d["plan_period"],
                    "amount": float(d.get("subtotal") or 0), "cycle": price_on(p, to_date(d["plan_period"])).get("cycle") or "monthly", "period": period_text(p, to_date(d["plan_period"])),
                    "invoice": {"id": d["id"], "number": d["number"], "status": d["status"]}})
    for p in plans:
        for b in coming(p, 40, last):
            if b["start"] >= first.isoformat() or (y, m) == (ist_today().year, ist_today().month):
                out.append({"plan_id": p["id"], "project_id": None, "project": p["name"], "client_id": p["client_id"], "client": (clients.get(p["client_id"]) or {}).get("name", ""), "bill_date": b["start"],
                            "amount": b["amount"], "cycle": price_on(p, to_date(b["start"])).get("cycle") or "monthly", "period": b["period"], "made_on": b["made_on"], "invoice": None})
    return out


@router.get("/revenue/summary")
async def summary(branch: Optional[str] = None, months: int = 12, user: dict = Depends(get_current_user)):
    _need(user)
    months = max(3, min(int(months or 12), 36))
    today = ist_today()
    clients, projects = await _scope(user, branch)
    recurring = [p for p in projects if is_recurring(p)]

    # trend + movement, client by client
    trend = []
    prev: Dict[str, float] = {}
    span = months_back(months + 1, today)          # one extra month so the first point has a movement
    for i, (y, m) in enumerate(span):
        cur: Dict[str, float] = {}
        for p in recurring:
            v = mrr_in_month(p, y, m, today)
            if v:
                cur[p["client_id"]] = cur.get(p["client_id"], 0.0) + v
        if i:
            mv = movement(prev, cur)
            trend.append({"month": ym(y, m), "mrr": round(sum(cur.values()), 2), "clients": len(cur), **mv})
        prev = cur

    now_by_client = prev   # the last month in `span` is this month
    mrr = round(sum(now_by_client.values()), 2)
    paused = round(sum(monthly(p) for p in recurring if live_on(p, today) and p.get("status") == "on_hold"), 2)
    live = [p for p in recurring if mrr_in_month(p, today.year, today.month, today)]

    by_client = []
    for cid, v in sorted(now_by_client.items(), key=lambda kv: -kv[1]):
        ps = [p for p in live if p["client_id"] == cid]
        since = min((p.get("since") or p.get("start_date") for p in ps if p.get("start_date")), default=None)
        by_client.append({"client_id": cid, "name": (clients.get(cid) or {}).get("name", "Unknown"), "mrr": round(v, 2), "arr": round(v * 12, 2),
                          "share": round(v / mrr * 100, 1) if mrr else 0, "projects": len(ps), "since": since})
    by_service: Dict[str, float] = {}
    by_branch: Dict[str, float] = {}
    for p in live:
        v = mrr_in_month(p, today.year, today.month, today)
        key = p.get("service") or "other"
        by_service[key] = by_service.get(key, 0.0) + v
        b = p.get("_loc") or ""
        by_branch[b] = by_branch.get(b, 0.0) + v
    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(200)}

    renewals = []
    horizon = today + timedelta(days=90)
    for p in live:
        e = to_date(p.get("end_date"))
        if e and today <= e <= horizon and not p.get("continues"):       # a plan whose price changes isn't up for renewal
            renewals.append({"project_id": None if p.get("of_plan") else p["id"], "plan_id": p.get("of_plan"), "project": p["name"], "client_id": p["client_id"], "client": (clients.get(p["client_id"]) or {}).get("name", ""),
                             "end_date": e.isoformat(), "days_left": (e - today).days, "mrr": monthly(p)})
    renewals.sort(key=lambda r: r["end_date"])

    month = ym(today.year, today.month)
    bills = _bills_for_month(recurring, clients, today.year, today.month)
    done = await _invoiced([b["project_id"] for b in bills], month)
    for b in bills:
        inv = done.get(b["project_id"])
        b["invoice"] = {"id": inv["id"], "number": inv["number"], "status": inv["status"]} if inv else None
    nxt = add_months(date(today.year, today.month, 1), 1)
    next_bills = _bills_for_month(recurring, clients, nxt.year, nxt.month)
    plan_ids = sorted({p["of_plan"] for p in projects if p.get("of_plan")})
    by_day = lambda b: (b["bill_date"], b["client"])                          # noqa: E731
    bills = sorted(bills + await _plan_bills(plan_ids, clients, today.year, today.month), key=by_day)
    next_bills = sorted(next_bills + await _plan_bills(plan_ids, clients, nxt.year, nxt.month), key=by_day)

    one_time = [p for p in projects if not is_recurring(p)]
    fy_start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    booked = [p for p in one_time if (to_date(p.get("start_date")) or to_date(p.get("created_at")) or date.min) >= fy_start]
    return {
        "as_of": today.isoformat(), "month": month,
        "mrr": mrr, "arr": round(mrr * 12, 2), "paused_mrr": paused,
        "recurring_clients": len(now_by_client), "recurring_projects": len(live),
        "arpa": round(mrr / len(now_by_client), 2) if now_by_client else 0,
        "this_month": trend[-1] if trend else None,
        "trend": trend,
        "by_client": by_client,
        "by_service": [{"service": k, "label": SERVICES.get(k, words(k)), "mrr": round(v, 2)} for k, v in sorted(by_service.items(), key=lambda kv: -kv[1])],
        "by_branch": [{"branch_id": k or None, "name": bnames.get(k, "No location"), "mrr": round(v, 2)} for k, v in sorted(by_branch.items(), key=lambda kv: -kv[1])],
        "renewals": renewals,
        "bills": bills, "bills_total": round(sum(b["amount"] for b in bills), 2),
        "bills_open": sum(1 for b in bills if not b["invoice"] and not b.get("plan_id")),       # a plan makes its own
        "plans": len({p["of_plan"] for p in live if p.get("of_plan")}),
        "next_bills": next_bills, "next_bills_total": round(sum(b["amount"] for b in next_bills), 2),
        "one_time": {"active_value": round(sum(float(p.get("budget") or 0) for p in one_time if p.get("status") in ACTIVE_STATUSES), 2),
                     "active_projects": sum(1 for p in one_time if p.get("status") in ACTIVE_STATUSES),
                     "booked_this_fy": round(sum(float(p.get("budget") or 0) for p in booked), 2), "fy_start": fy_start.isoformat()},
        "can_draft": has_permission(user, "billing.manage"),
    }


class DraftIn(BaseModel):
    month: Optional[str] = None            # YYYY-MM, default this month
    project_ids: Optional[List[str]] = None


@router.post("/revenue/draft-invoices")
async def draft_invoices(body: DraftIn, user: dict = Depends(get_current_user)):
    _need(user, manage=True)
    from billing_auto import party_for, tax_mode_for
    from routes_billing import DocIn, LineIn, create_doc, company_profile, SERVICE_TAGS
    today = ist_today()
    month = body.month or ym(today.year, today.month)
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Month must look like 2026-11")
    y, m = int(month[:4]), int(month[5:7])
    clients, projects = await _scope(user, None)
    recurring = [p for p in projects if is_recurring(p)]
    bills = _bills_for_month(recurring, clients, y, m)
    if body.project_ids is not None:
        want = set(body.project_ids)
        bills = [b for b in bills if b["project_id"] in want]
    done = await _invoiced([b["project_id"] for b in bills], month)
    co = await company_profile()
    pmap = {p["id"]: p for p in recurring}
    created, skipped = [], []
    for b in bills:
        if b["project_id"] in done:
            skipped.append({"project": b["project"], "client": b["client"], "reason": f"Already invoiced ({done[b['project_id']]['number']})"})
            continue
        p, c = pmap[b["project_id"]], clients.get(b["client_id"]) or {}
        party = party_for(c)
        bd = date.fromisoformat(b["bill_date"])
        tags = [t for t in {SERVICE_TAG.get(p.get("service") or "other", "all"), "retainer"} if t in SERVICE_TAGS]
        try:
            doc = await create_doc(DocIn(
                type="invoice", client_id=b["client_id"], project_id=p["id"], title=f"{p['name']} — {b['period']}"[:160], bill_to=party,
                date=max(bd, today).isoformat(), tax_mode=tax_mode_for(co, party),
                items=[LineIn(description=f"{p['name']} — {b['period']}"[:200], details=(p.get("description") or "")[:800], qty=1,
                              unit=CYCLE_LABEL.get(p.get("billing_cycle") or "monthly", "month"), unit_price=float(p["recurring_amount"]))],
                service_tags=tags, reference=f"Recurring · {CYCLE_LABEL.get(p.get('billing_cycle') or 'monthly', 'month')}ly"[:120]), user)
        except HTTPException as exc:
            skipped.append({"project": b["project"], "client": b["client"], "reason": str(exc.detail)})
            continue
        await db.billing_docs.update_one({"id": doc["id"]}, {"$set": {"recurring_period": month}})
        created.append({"id": doc["id"], "number": doc["number"], "client": b["client"], "project": b["project"], "total": doc["total"]})
    if created:
        await log_activity(user, "recurring_invoices_drafted", "billing_doc", created[0]["id"], f"{len(created)} draft invoices for {month}")
    return {"month": month, "created": created, "skipped": skipped,
            "message": (f"{len(created)} draft invoice{'s' if len(created) != 1 else ''} ready in Billing — check and send them" if created
                        else "Nothing new to draft for this month")}
