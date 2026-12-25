"""Maintenance plans (v4.8) — what a client pays again and again: maintenance after go-live, hosting, a retainer.

A plan makes its own bills. Each period is billed exactly once, on the day it starts or some days before, either as a draft for us to check or sent
to the client straight away. From then on it's an ordinary invoice: reminders, online payment and GST work as for any other.

  prices   [{from, amount, cycle}]   a new price counts from a day on; what was billed before stays as it was
  pauses   [{from, to}]              nothing is billed meanwhile; `to` is the day it went on again, None while it's paused
  next_bill_date                     the first day of the period that is billed next; `anchor_day` keeps the 31st the 31st after a short month

For the revenue maths a plan looks like a recurring project: as_projects() gives one row per price, so MRR & ARR, clients, locations, the CEO report
and the MRR report count plans without knowing about them. A plan started from a project's repeating fee takes that fee over (project.plan_id), so
nothing is counted twice.
"""
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

from billing_auto import party_for, robot, rs, send_bill, tax_mode_for
from clock import ist_today
from database import db
from revenue import CYCLE_LABEL, CYCLES, SERVICE_TAG, add_months, month_end, to_date

logger = logging.getLogger(__name__)

DAYS_BEFORE = (0, 3, 7, 15, 30)
WAYS = ("draft", "send")
BY = "Maintenance plans"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ───────────────────────────── dates ─────────────────────────────
def price_on(plan: dict, day: date) -> dict:
    """The price (amount and cycle) that counts on this day."""
    prices = sorted(plan.get("prices") or [], key=lambda p: p["from"])
    now = [p for p in prices if to_date(p["from"]) <= day]
    return (now or prices[:1] or [{"from": plan.get("start_date"), "amount": 0, "cycle": "monthly"}])[-1]


def after(plan: dict, start: date) -> date:
    """The first day of the period after the one that starts on this day."""
    first = add_months(start.replace(day=1), CYCLES.get(price_on(plan, start).get("cycle") or "monthly", 1))
    return first.replace(day=min(int(plan.get("anchor_day") or start.day), month_end(first.year, first.month).day))


def period_text(plan: dict, start: date) -> str:
    last = after(plan, start) - timedelta(days=1)
    step = CYCLES.get(price_on(plan, start).get("cycle") or "monthly", 1)
    if step == 1 and start.day == 1:
        return start.strftime("%B %Y")
    return f"{start.day} {start.strftime('%b %Y')} – {last.day} {last.strftime('%b %Y')}"


def bill_day(plan: dict, start: date) -> date:
    """The day the bill for this period is made."""
    return start - timedelta(days=int(plan.get("days_before") or 0))


def ended(plan: dict, today: Optional[date] = None) -> bool:
    end = to_date(plan.get("end_date"))
    return plan.get("status") == "ended" or bool(end and end < (today or ist_today()))


def state(plan: dict, today: Optional[date] = None) -> str:
    """active | paused | ended | upcoming (it hasn't started yet)"""
    today = today or ist_today()
    if ended(plan, today):
        return "ended"
    if plan.get("status") == "paused":
        return "paused"
    return "upcoming" if (to_date(plan.get("start_date")) or today) > today else "active"


def next_start(plan: dict) -> Optional[date]:
    """The first day of the next period to bill, or None when nothing more is billed."""
    d, end = to_date(plan.get("next_bill_date")), to_date(plan.get("end_date"))
    return d if d and plan.get("status") == "active" and not (end and d > end) else None


def coming(plan: dict, n: int = 3, until: Optional[date] = None) -> List[dict]:
    """The next bills: what for, how much, and when they are made."""
    out, d, end, today = [], next_start(plan), to_date(plan.get("end_date")), ist_today()
    while d and len(out) < n and not (end and d > end) and not (until and d > until):
        out.append({"start": d.isoformat(), "period": period_text(plan, d), "amount": float(price_on(plan, d)["amount"]), "made_on": max(bill_day(plan, d), today).isoformat()})
        d = after(plan, d)
    return out


# ───────────────────────────── for the revenue maths ─────────────────────────────
def stretches(plan: dict) -> List[dict]:
    """The plan as periods with one price each, without the days it was paused: [{from, to, price, last}] (to None = still going)."""
    prices, end = sorted(plan.get("prices") or [], key=lambda p: p["from"]), to_date(plan.get("end_date"))
    out = []
    for i, p in enumerate(prices):
        a = to_date(p["from"])
        b = to_date(prices[i + 1]["from"]) - timedelta(days=1) if i + 1 < len(prices) else end
        if end and (b is None or b > end):
            b = end
        if a and (b is None or b >= a):
            out.append({"from": a, "to": b, "price": p})
    for pause in plan.get("pauses") or []:
        pa, pb = to_date(pause.get("from")), to_date(pause.get("to"))
        if not pa or not pb or pb <= pa:
            continue
        cut = []
        for s in out:
            if (s["to"] and s["to"] < pa) or s["from"] >= pb:
                cut.append(s)
                continue
            if s["from"] < pa:
                cut.append({**s, "to": pa - timedelta(days=1)})
            if s["to"] is None or s["to"] >= pb:
                cut.append({**s, "from": pb})
        out = cut
    for i, s in enumerate(out):
        s["last"] = i == len(out) - 1
    return out


def as_projects(plan: dict, branch_id: Optional[str] = None) -> List[dict]:
    """What revenue.py works with. `continues`: another price follows, so its end isn't the end of the plan."""
    paused = next((p["from"] for p in plan.get("pauses") or [] if not p.get("to")), None) if plan.get("status") == "paused" else None
    status = "completed" if plan.get("status") == "ended" else "on_hold" if plan.get("status") == "paused" else "in_progress"
    return [{"id": plan["id"], "of_plan": plan["id"], "project_id": plan.get("project_id"), "name": plan["name"], "kind": "client", "client_id": plan["client_id"],
             "branch_id": branch_id, "service": plan.get("service") or "other", "billing_type": "recurring", "recurring_amount": float(s["price"]["amount"]),
             "billing_cycle": s["price"].get("cycle") or "monthly", "start_date": s["from"].isoformat(), "end_date": s["to"].isoformat() if s["to"] else None,
             "since": plan.get("start_date"), "status": status, "budget": 0, "paused_from": paused, "continues": not s["last"]} for s in stretches(plan)]


async def plan_projects(client_ids: Optional[Iterable[str]] = None) -> List[dict]:
    """Every plan (of these clients) as rows for the revenue maths, at its project's location; without one, at its client's."""
    q = {} if client_ids is None else {"client_id": {"$in": list(client_ids)}}
    plans = await db.plans.find(q, {"_id": 0, "history": 0}).to_list(20000)
    ids = [p["project_id"] for p in plans if p.get("project_id")]
    at = {p["id"]: p.get("branch_id") for p in await db.projects.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "branch_id": 1}).to_list(20000)} if ids else {}
    return [row for p in plans for row in as_projects(p, at.get(p.get("project_id")))]


# ───────────────────────────── the bills ─────────────────────────────
async def _claim(plan: dict, start: date, following: date) -> bool:
    """Move the plan on to the period after this one. Only one can do that, so a period can't be billed twice. `doing` stays until the bill is there."""
    r = await db.plans.update_one({"id": plan["id"], "status": "active", "next_bill_date": start.isoformat()},
                                  {"$set": {"next_bill_date": following.isoformat(), "updated_at": _now(), "doing": {"start": start.isoformat(), "at": _now()}}})
    return r.modified_count == 1


async def _pick_up() -> None:
    """The server went down between moving a plan on and writing its bill: that period is open again."""
    late = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    async for p in db.plans.find({"doing.at": {"$lt": late}}, {"_id": 0, "id": 1, "doing": 1, "next_bill_date": 1}):
        there = await db.billing_docs.find_one({"plan_id": p["id"], "plan_period": p["doing"]["start"]}, {"_id": 0, "id": 1})
        await db.plans.update_one({"id": p["id"], "doing.at": p["doing"]["at"]}, {"$unset": {"doing": ""}, **({} if there else {"$set": {"next_bill_date": p["doing"]["start"]}})})


async def make_bill(plan: dict, start: date, by: str = BY) -> dict:
    """Bill one period and move the plan on. → {"bill", "sent", "why"} or {"problem"} (then the period stays open and is tried again tomorrow)."""
    from routes_billing import DocIn, LineIn, SERVICE_TAGS, company_profile, save_new
    following = after(plan, start)
    if not await _claim(plan, start, following):
        return {"skipped": "already billed"}
    made = await db.billing_docs.find_one({"plan_id": plan["id"], "plan_period": start.isoformat(), "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1, "number": 1})
    if made:
        await db.plans.update_one({"id": plan["id"]}, {"$unset": {"doing": ""}})
        return {"skipped": f"already billed ({made['number']})"}
    try:
        client = await db.clients.find_one({"id": plan["client_id"]}, {"_id": 0, "credentials": 0})
        if not client:
            raise ValueError("The client isn't there any more")
        co = await company_profile()
        party, today, price = party_for(client), ist_today(), price_on(plan, start)
        days = plan.get("due_days")
        days = int(co["defaults"]["due_days"] if days is None else days)
        due = max(start, today + timedelta(days=days))                       # never due before the period it pays for
        what = f"{plan['name']} — {period_text(plan, start)}"
        doc = await save_new(DocIn(
            type="invoice", client_id=client["id"], project_id=plan.get("project_id"), title=what[:160], bill_to=party, date=today.isoformat(), due_date=due.isoformat(),
            tax_mode=tax_mode_for(co, party), service_tags=[t for t in dict.fromkeys((SERVICE_TAG.get(plan.get("service") or "other", "all"), "retainer")) if t in SERVICE_TAGS],
            items=[LineIn(description=what[:200], details=(plan.get("bill_note") or "")[:800], qty=1, unit=CYCLE_LABEL.get(price.get("cycle") or "monthly", "month"),
                          unit_price=float(price["amount"]))], notes=co["defaults"]["notes"]),
            robot(by), {"plan_id": plan["id"], "plan_period": start.isoformat(), "recurring_period": start.strftime("%Y-%m")})
    except Exception as e:  # noqa: BLE001 — whatever it is, the period must not be lost
        why = str(getattr(e, "detail", "") or e) or "Something went wrong on our side"
        if not getattr(e, "status_code", None) and not isinstance(e, ValueError):
            logger.exception("Plan %s: no bill for %s", plan["id"], start)
            why = "Something went wrong on our side. It's tried again tomorrow."
        await db.plans.update_one({"id": plan["id"], "next_bill_date": following.isoformat()},
                                  {"$set": {"next_bill_date": start.isoformat(), "problem": {"at": _now(), "text": why[:300]}}, "$unset": {"doing": ""}})
        return {"problem": why}
    await db.plans.update_one({"id": plan["id"]}, {"$unset": {"doing": ""}})
    out = {"bill": doc, "sent": False, "why": ""}
    if plan.get("auto") == "send":
        r = await send_bill(doc["id"], by)
        out.update(sent=r["sent"], why=r["why"])
    await db.plans.update_one({"id": plan["id"]}, {
        "$set": {"problem": {"at": _now(), "text": f"{doc['number']} is a draft because it couldn't be sent. {out['why']}."[:300]} if out["why"] else None},
        "$push": {"history": {"at": _now(), "by": by, "event": f"{doc['number']} made for {period_text(plan, start)}" + (" and sent" if out["sent"] else "")}}})
    return out


async def run_plans(trigger: str = "scheduled") -> dict:
    """Every morning: make the bills that are due, tell the team about them and about plans that end soon."""
    from auth import log_activity
    today = ist_today()
    if trigger == "scheduled":
        claimed = await db.job_runs.update_one({"id": f"plans:{today}"}, {"$setOnInsert": {"id": f"plans:{today}", "at": _now()}}, upsert=True)
        if not claimed.upserted_id:
            return {"skipped": "already ran today"}
    await _pick_up()
    made, problems = [], []
    for plan in await db.plans.find({"status": "active", "next_bill_date": {"$nin": [None, ""]}}, {"_id": 0}).to_list(20000):
        for _ in range(24):                                         # the server was off for a while: what was missed is billed now
            start = next_start(plan)
            if not start or bill_day(plan, start) > today:
                break
            r = await make_bill(plan, start)
            if r.get("bill"):
                made.append({"plan": plan, **r})
                await log_activity(robot(BY), "plan_bill_made", "billing_doc", r["bill"]["id"], f"{r['bill']['number']} · {r['bill']['client_name']} · {rs(r['bill']['total'])}" + (" · sent" if r["sent"] else ""))
            elif r.get("problem"):
                problems.append({"plan": plan, "why": r["problem"]})
                break
            plan = await db.plans.find_one({"id": plan["id"]}, {"_id": 0}) or {}
            if not plan:
                break
    over = await _close_ended(today)
    soon = await _ending_soon(today) if trigger == "scheduled" else []
    await _tell(made, problems, soon)
    return {"made": len(made), "sent": sum(1 for m in made if m["sent"]), "problems": len(problems), "ended": over, "ending_soon": len(soon)}


async def _close_ended(today: date) -> int:
    n = 0
    async for p in db.plans.find({"status": {"$in": ["active", "paused"]}, "end_date": {"$nin": [None, ""], "$lt": today.isoformat()}}, {"_id": 0, "id": 1}):
        r = await db.plans.update_one({"id": p["id"], "status": {"$ne": "ended"}}, {"$set": {"status": "ended", "updated_at": _now()},
                                                                                  "$push": {"history": {"at": _now(), "by": BY, "event": "ended on its last day"}}})
        n += r.modified_count
    return n


async def _ending_soon(today: date) -> List[dict]:
    """Plans whose last day is 30 or 7 days away: time to renew them, or to let them end."""
    days = [(today + timedelta(days=n)).isoformat() for n in (30, 7)]
    return await db.plans.find({"status": "active", "end_date": {"$in": days}}, {"_id": 0}).to_list(2000)


async def place_of_plan(plan: dict) -> Optional[str]:
    from scope import place_of
    return await place_of("plans", plan)


async def _tell(made: List[dict], problems: List[dict], soon: List[dict]) -> None:
    """One alert per location for everyone who does the billing there, not one per bill."""
    from messaging import notify, users_with
    if not (made or problems or soon):
        return
    names = {c["id"]: c["name"] for c in await db.clients.find({"id": {"$in": [x["plan"]["client_id"] for x in made + problems] + [p["client_id"] for p in soon]}}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    places: Dict[Optional[str], dict] = {}
    for key, rows in (("made", made), ("problems", problems), ("soon", [{"plan": p} for p in soon])):
        for r in rows:
            places.setdefault(await place_of_plan(r["plan"]), {"made": [], "problems": [], "soon": []})[key].append(r)
    for branch, x in places.items():
        people = await users_with("billing.manage", branch)
        try:
            if x["made"]:
                n, drafts = len(x["made"]), [m for m in x["made"] if not m["sent"]]
                title = f"{n} plan bill{'s' if n > 1 else ''} made today, {len(drafts)} to check and send" if drafts else f"{n} plan bill{'s' if n > 1 else ''} sent today"
                body = ", ".join(f"{names.get(m['plan']['client_id'], '')} {rs(m['bill']['total'])}" for m in x["made"][:4]) + (" …" if n > 4 else "")
                link = f"/finance/billing/{(drafts or x['made'])[0]['bill']['id']}" if len(drafts or x["made"]) == 1 else "/finance/billing?type=invoice"
                await notify(people, title, body, link, kind="money", icon="billing")
            for p in x["problems"][:5]:
                await notify(people, f"No bill for {names.get(p['plan']['client_id'], 'a client')}: {p['plan']['name']}", p["why"], f"/finance/plans/{p['plan']['id']}", kind="money", icon="billing", topic=f"plan-{p['plan']['id']}")
            for p in x["soon"]:
                end = to_date(p["plan"]["end_date"])
                await notify(people, f"{p['plan']['name']} ends on {end.day} {end.strftime('%b')}", f"{names.get(p['plan']['client_id'], '')}: renew it or let it end", f"/finance/plans/{p['plan']['id']}",
                             kind="money", icon="billing", topic=f"plan-end-{p['plan']['id']}")
        except Exception:  # noqa: BLE001 — the bills are made; only the message failed
            logger.exception("Not sent: the alert about plan bills")


def new_plan(**kw) -> dict:
    now = _now()
    return {"id": str(uuid.uuid4()), "status": "active", "pauses": [], "problem": None, "created_at": now, "updated_at": now, **kw}


async def ensure_indexes() -> None:
    from database import ensure_index
    await ensure_index("plans", "id", unique=True)
    await ensure_index("plans", "client_id")
    await ensure_index("plans", "project_id")
    await ensure_index("plans", [("status", 1), ("next_bill_date", 1)])
    await ensure_index("billing_docs", "plan_id")
