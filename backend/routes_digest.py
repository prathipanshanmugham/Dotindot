"""v4.1 Morning summary for each Location CEO (and super admins, company-wide).

At 09:00 India time each Location CEO gets one summary of their locations: money that came in yesterday, what's
owed and overdue, new leads, follow-ups due, quotations signed, yesterday's attendance, who's on leave today,
approvals waiting for them and projects running late. As a phone alert, an email (when email is set up) and on the
CEO dashboard ("Today's summary"), which anyone with the CEO report can open any time.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import get_current_user, log_activity
from database import db
from clock import ist_day, ist_today
from permissions import ceo_scope, has_permission
from scope import visible
from settling import left_to_pay

router = APIRouter()
logger = logging.getLogger(__name__)

DEFAULTS = {"enabled": True, "push": True, "email": True, "super_admins": True}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_settings() -> dict:
    d = await db.settings.find_one({"id": "digest"}, {"_id": 0}) or {}
    return {k: d.get(k, v) for k, v in DEFAULTS.items()}


def _in(scope: Optional[List[str]], branch: Optional[str]) -> bool:
    return scope is None or (branch in scope if branch else False)


async def build_summary(user: dict, scope: Optional[List[str]], day: Optional[date] = None) -> dict:
    from locations_util import client_branch_map, branch_names
    from routes_daily import _home_branch
    today = day or ist_today()
    t, y = today.isoformat(), (today - timedelta(days=1)).isoformat()
    cb = await client_branch_map()
    names = await branch_names()

    # money
    came_in, came_n, owed, overdue_amt, overdue_n, signed = 0.0, 0, 0.0, 0.0, 0, []
    async for d in db.billing_docs.find({"type": {"$in": ["invoice", "proforma", "quotation"]}, "status": {"$ne": "cancelled"}}, {"_id": 0}):
        if not _in(scope, cb.get(d.get("client_id"))) and not (scope is None):
            continue
        fx = float(d.get("fx_rate") or 1) if d.get("currency") != "INR" else 1.0
        if d["type"] in ("invoice", "proforma"):
            for p in d.get("payments") or []:
                if p.get("date") == y:
                    came_in += float(p.get("inr_amount") or p["amount"] * fx)
                    came_n += 1
        if d["type"] == "invoice" and d["status"] in ("sent", "part_paid", "overdue"):
            bal = left_to_pay(d) * fx
            if bal > 0:
                owed += bal
                if d.get("due_date") and d["due_date"] < t:
                    overdue_amt += bal
                    overdue_n += 1
        if d["type"] == "quotation" and ist_day(d.get("accepted_at")) == y:
            signed.append({"number": d["number"], "client": d.get("client_name") or (d.get("bill_to") or {}).get("company") or "", "total": d["total"] * fx})

    # sales
    new_leads, due_today, overdue_fu = [], 0, 0
    async for l in db.leads.find({}, {"_id": 0, "id": 1, "name": 1, "company": 1, "branch_id": 1, "created_at": 1, "follow_up_date": 1, "stage": 1}):
        if not _in(scope, l.get("branch_id")):
            continue
        if ist_day(l.get("created_at")) == y:
            new_leads.append(l.get("company") or l["name"])
        if l.get("stage") in ("new", "contacted", "qualified", "proposal", "negotiation") and l.get("follow_up_date"):
            if l["follow_up_date"] == t:
                due_today += 1
            elif l["follow_up_date"] < t:
                overdue_fu += 1

    # people
    people = {u["id"]: u async for u in db.users.find({"is_active": {"$ne": False}, "role": {"$ne": "super_admin"}}, {"_id": 0, "password_hash": 0, "hr": 0})}
    mine = {uid for uid, u in people.items() if _in(scope, _home_branch(u)) or scope is None}
    present = late = on_leave_y = absent = 0
    async for r in db.daily_reports.find({"date": y, "user_id": {"$in": list(mine)}}, {"_id": 0, "status": 1, "late": 1}):
        st = r.get("status")
        if st in ("office", "wfh", "field", "half_day"):
            present += 1
            late += 1 if r.get("late") else 0
        elif st == "leave":
            on_leave_y += 1
        elif st == "absent":
            absent += 1
    leave_today = [r["user_name"] async for r in db.leave_requests.find({"status": "approved", "day_list": t, "user_id": {"$in": list(mine)}}, {"_id": 0, "user_name": 1})]

    # approvals waiting for this person
    waiting = {}
    try:
        from routes_leave import can_decide
        n = 0
        async for r in db.leave_requests.find({"status": "pending", "user_id": {"$ne": user["id"]}}, {"_id": 0, "user_id": 1}):
            if r["user_id"] in people and can_decide(user, people[r["user_id"]]):
                n += 1
        waiting["leave"] = n
    except Exception:  # noqa: BLE001
        logger.exception("Daily summary: leave requests")
    try:
        from routes_passwords import _pending_for, is_approver
        waiting["passwords"] = await _pending_for(user) if is_approver(user) else 0
    except Exception:  # noqa: BLE001
        logger.exception("Daily summary: password requests")
    if has_permission(user, "finance.expenses"):
        waiting["expenses"] = len((await visible(user)).only("expenses", await db.expenses.find({"status": "submitted"}, {"_id": 0}).to_list(20000)))

    # projects
    late_projects = []
    async for p in db.projects.find({"status": {"$nin": ["completed", "on_hold"]}, "end_date": {"$nin": [None, ""], "$lt": t}}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "client_id": 1}):
        if _in(scope, p.get("branch_id") or cb.get(p.get("client_id"))) or scope is None:
            late_projects.append(p["name"])

    where = "all locations" if scope is None else ", ".join(names.get(b, "") for b in scope if names.get(b)) or "your locations"
    return {"date": t, "for": where, "money": {"came_in": round(came_in, 2), "payments": came_n, "owed": round(owed, 2), "overdue": round(overdue_amt, 2),
                                               "overdue_invoices": overdue_n, "signed_quotes": signed},
            "sales": {"new_leads": len(new_leads), "new_lead_names": new_leads[:8], "followups_today": due_today, "followups_overdue": overdue_fu},
            "people": {"team": len(mine), "present_yesterday": present, "late_yesterday": late, "leave_yesterday": on_leave_y, "absent_yesterday": absent,
                       "on_leave_today": leave_today},
            "waiting": waiting, "projects": {"late": len(late_projects), "late_names": late_projects[:6]}}


def _rs(v: float) -> str:
    """Whole rupees with Indian grouping: ₹1,63,880."""
    from routes_reminders import inr as _inr
    return _inr(round(v or 0)).replace(".00", "")


def headline(s: dict) -> str:
    inr = _rs
    m, sa, w = s["money"], s["sales"], s["waiting"]
    parts = [f"{inr(m['came_in'])} came in yesterday"]
    if m["overdue_invoices"]:
        parts.append(f"{inr(m['overdue'])} overdue on {m['overdue_invoices']} invoice{'s' if m['overdue_invoices'] > 1 else ''}")
    if sa["new_leads"]:
        parts.append(f"{sa['new_leads']} new lead{'s' if sa['new_leads'] > 1 else ''}")
    if sa["followups_today"] or sa["followups_overdue"]:
        parts.append(f"{sa['followups_today'] + sa['followups_overdue']} follow-ups due")
    n = sum(v for v in w.values() if isinstance(v, int))
    if n:
        parts.append(f"{n} approval{'s' if n > 1 else ''} waiting")
    return " · ".join(parts)


def summary_html(s: dict, name: str, base: str) -> (str, str):
    inr = _rs
    m, sa, p, w, pr = s["money"], s["sales"], s["people"], s["waiting"], s["projects"]
    rows = [("Came in yesterday", f"{inr(m['came_in'])} ({m['payments']} payment{'s' if m['payments'] != 1 else ''})"),
            ("Owed to us", inr(m["owed"])), ("Overdue", f"{inr(m['overdue'])} on {m['overdue_invoices']} invoice(s)"),
            ("Quotations signed", ", ".join(q["number"] for q in m["signed_quotes"]) or "none"),
            ("New leads yesterday", str(sa["new_leads"])), ("Follow-ups due today", f"{sa['followups_today']} (+{sa['followups_overdue']} overdue)"),
            ("Attendance yesterday", f"{p['present_yesterday']} of {p['team']} present, {p['late_yesterday']} late, {p['absent_yesterday']} absent"),
            ("On leave today", ", ".join(p["on_leave_today"]) or "nobody"),
            ("Waiting for you", ", ".join(f"{v} {k}" for k, v in w.items() if v) or "nothing"),
            ("Projects past their end date", str(pr["late"]))]
    html = (f"<p>Good morning {escape(name)},</p><p>Here's {escape(s['for'])} for {s['date']}.</p><table style=\"border-collapse:collapse;width:100%\">" +
            "".join(f"<tr><td style=\"padding:6px 8px;border-bottom:1px solid #eee;color:#6b7280\">{a}</td><td style=\"padding:6px 8px;border-bottom:1px solid #eee;font-weight:600\">{escape(b)}</td></tr>" for a, b in rows) +
            f"</table><p><a href=\"{base}/app/dashboard/ceo?summary=1\">Open the CEO dashboard</a></p>")
    text = f"Good morning {name},\n\n" + "\n".join(f"{a}: {b}" for a, b in rows) + f"\n\n{base}/app/dashboard/ceo?summary=1"
    return html, text


async def recipients() -> List[dict]:
    cfg = await get_settings()
    out = []
    async for u in db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0, "hr": 0}):
        if u.get("ceo_of") or (cfg["super_admins"] and u.get("role") == "super_admin"):
            out.append(u)
    return out


async def run_daily_summaries(trigger: str = "scheduled") -> dict:
    from messaging import notify, send_email, get_settings as msg_settings
    from routes_reminders import public_base
    today = ist_today().isoformat()
    if trigger == "scheduled":
        claimed = await db.job_runs.update_one({"id": f"ceo_summary:{today}"}, {"$setOnInsert": {"id": f"ceo_summary:{today}", "at": _now()}}, upsert=True)
        if not claimed.upserted_id:
            return {"skipped": "already ran today"}
    cfg = await get_settings()
    if not cfg["enabled"]:
        return {"sent": 0, "off": True}
    ms = await msg_settings()
    base = await public_base()
    sent = 0
    for u in await recipients():
        s = await build_summary(u, ceo_scope(u))
        first = u["name"].split(" ")[0]
        await notify([u["id"]], f"Good morning {first} — today's summary", headline(s), "/dashboard/ceo?summary=1", kind="summary", icon="growth",
                     push=cfg["push"], background=False, topic="ceo_summary")
        if cfg["email"] and ms["email"]["enabled"] and u.get("email"):
            html, text = summary_html(s, first, base)
            await send_email(u["email"], f"Today's summary — {s['for']}", "Your morning summary", html, text, kind="ceo_summary", ref_id=u["id"], settings=ms)
        sent += 1
    return {"sent": sent}


class DigestIn(BaseModel):
    enabled: bool = True
    push: bool = True
    email: bool = True
    super_admins: bool = True


@router.get("/ceo/daily-summary")
async def my_summary(branch: Optional[str] = None, user: dict = Depends(get_current_user)):
    scope = ceo_scope(user)
    if branch:
        if scope is not None and branch not in scope:
            raise HTTPException(status_code=403, detail="That location isn't yours")
        scope = [branch]
    s = await build_summary(user, scope)
    s["headline"] = headline(s)
    return s


@router.get("/ceo/daily-summary/settings")
async def digest_settings(user: dict = Depends(get_current_user)):
    if not has_permission(user, "integrations"):
        raise HTTPException(status_code=403, detail="Only people with Messages & payments access can do this")
    return {**await get_settings(), "recipients": [{"id": u["id"], "name": u["name"], "ceo_of": u.get("ceo_of") or [], "role": u.get("role")} for u in await recipients()]}


@router.put("/ceo/daily-summary/settings")
async def save_digest(body: DigestIn, user: dict = Depends(get_current_user)):
    if not has_permission(user, "integrations"):
        raise HTTPException(status_code=403, detail="Only people with Messages & payments access can do this")
    await db.settings.update_one({"id": "digest"}, {"$set": {"id": "digest", **body.model_dump(), "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "digest_settings", "settings", "digest", f"morning summary {'on' if body.enabled else 'off'}")
    return await digest_settings(user)
