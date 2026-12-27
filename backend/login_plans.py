"""Premium or free: which plan a saved login is on (Pro, Max …), what it costs and when it renews. Only admins see any of it.

An admin picks the plan. What it costs and when it renews comes from Finance → Subscriptions when the login is linked to a subscription there,
else from the login itself, so nothing is typed twice. A login nobody has said anything about is neither free nor premium.
"""
import re
from collections import Counter
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

from fastapi import HTTPException

from clock import ist_today
from database import db
from permissions import branch_scope, has_permission
from revenue import add_months, to_date

ADMINS = ("super_admin", "admin")
FIELDS = ("plan", "cost", "currency", "billing_cycle", "renewal_date", "subscription_id")     # never sent to anyone else, and never taken from them
MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
SHOW = ("premium", "free", "none", "renewing")


def seen_by(user: dict) -> bool:
    return user.get("role") in ADMINS


def sees_finance(user: dict) -> bool:
    """Subscriptions are the whole company's: not for an admin limited to some locations, or one without that part of Finance."""
    return has_permission(user, "finance.subscriptions") and branch_scope(user) is None


def _is_free(plan: str) -> bool:
    """"Free", "Free plan", "Basic (free)". Not a free trial (it turns into a paid plan) and not "Ad-free"."""
    return "trial" not in plan.lower() and bool(re.search(r"(?<![\w-])free\b", plan, re.I))


def level(e: dict) -> str:
    """premium, free, or "" when nobody has said."""
    plan = (e.get("plan") or "").strip()
    if plan:
        return "free" if _is_free(plan) else "premium"
    return "premium" if e.get("subscription_id") or (e.get("cost") or 0) > 0 or e.get("renewal_date") else ""


def next_renewal(day, cycle: Optional[str], today: date) -> Optional[str]:
    """A plan renews by itself: once its day has passed, the next one is a month or a year later."""
    first = to_date(day)
    if not first:
        return None
    if first >= today:
        return first.isoformat()
    step = MONTHS.get(cycle, 12)
    k = ((today.year - first.year) * 12 + today.month - first.month) // step * step
    while add_months(first, k) < today:
        k += step
    return add_months(first, k).isoformat()


def own_renewal(e: dict, today: date) -> Optional[str]:
    """When a login that isn't linked to a subscription renews. (Finance reminds about its own.)"""
    if e.get("subscription_id") or level(e) != "premium":
        return None
    return next_renewal(e.get("renewal_date"), e.get("billing_cycle") or "yearly", today)


async def linked(user: dict, entries: Iterable[dict]) -> Optional[Dict[str, dict]]:
    """The subscriptions these logins are linked to, by id. None for an admin who may not see Finance's subscriptions."""
    if not sees_finance(user):
        return None
    ids = {e["subscription_id"] for e in entries if e.get("subscription_id")}
    if not ids:
        return {}
    want = {"_id": 0, "id": 1, "name": 1, "cost": 1, "currency": 1, "billing_cycle": 1, "next_renewal_date": 1, "status": 1}
    return {s["id"]: s for s in await db.subscriptions.find({"id": {"$in": list(ids)}}, want).to_list(20000)}


def told(e: dict, subs: Optional[Dict[str, dict]], today: date) -> dict:
    """What an admin is told about a login's plan. subs: from linked()."""
    sid = e.get("subscription_id") or None
    s = (subs or {}).get(sid)
    if sid and subs is not None and not s:
        sid = None                                                        # that subscription isn't in Finance any more
    out = {"plan": (e.get("plan") or "").strip(), "level": level({**e, "subscription_id": sid}), "subscription_id": sid,
           "subscription_name": s["name"] if s else None, "subscription_ended": bool(s) and s.get("status") != "active", "renewal_date": e.get("renewal_date") or None}
    if s:
        cost, cycle, day = s.get("cost") or 0, s.get("billing_cycle") or "monthly", s.get("next_renewal_date")
    elif sid:
        cost = cycle = day = None                                         # kept in Finance, which this admin doesn't see
    else:
        cost, cycle, day = e.get("cost") or 0, e.get("billing_cycle") or "yearly", e.get("renewal_date")
    running = out["level"] == "premium" and not out["subscription_ended"]
    return {**out, "cost": cost, "billing_cycle": cycle, "currency": (s or e).get("currency") or "INR", "renews_on": next_renewal(day, cycle, today) if running else None}


def soon(p: dict, today: date, days: int = 30) -> bool:
    """p: what told() says."""
    return bool(p["renews_on"]) and p["renews_on"] <= (today + timedelta(days=days)).isoformat()


def is_shown(p: dict, want: str, today: date) -> bool:
    if want == "renewing":
        return soon(p, today)
    return p["level"] == ("" if want == "none" else want)


def counts(plans: List[dict], today: date) -> dict:
    by = Counter(p["level"] for p in plans)
    return {"premium": by["premium"], "free": by["free"], "no_plan": by[""], "renewals_30d": sum(1 for p in plans if soon(p, today))}


async def taken(user: dict, sent: dict, now: Optional[dict] = None) -> dict:
    """What was sent for a login (now: as it is saved), with the plan as it may be saved. From anyone but an admin the plan is left out:
    they can't see it, so they can't mean to change it."""
    if not seen_by(user):
        return {k: v for k, v in sent.items() if k not in FIELDS}
    out = dict(sent)
    if "plan" in out:
        out["plan"] = " ".join((out["plan"] or "").split())[:80]
    if out.get("renewal_date"):
        day = to_date(out["renewal_date"])
        if not day:
            raise HTTPException(status_code=400, detail="The renewal date must be a date like 2027-03-31")
        out["renewal_date"] = day.isoformat()
    if "subscription_id" in out:
        sid = out["subscription_id"] = out["subscription_id"] or None
        if sid != ((now or {}).get("subscription_id") or None):
            if not sees_finance(user):
                raise HTTPException(status_code=403, detail="Linking a subscription needs access to Finance → Subscriptions")
            if sid and not await db.subscriptions.find_one({"id": sid}, {"_id": 0, "id": 1}):
                raise HTTPException(status_code=404, detail="That subscription isn't there any more")
        if sid:
            out.update(cost=0, renewal_date=None)                         # Finance keeps both from now on
    return out


async def options(user: dict, scope: dict) -> dict:
    """For the form: the running subscriptions a login can be linked to (None: not for this admin) and the plan names in use, most used first."""
    today, subs = ist_today(), None
    if sees_finance(user):
        rows = await db.subscriptions.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1, "cost": 1, "billing_cycle": 1, "next_renewal_date": 1}).sort("name", 1).to_list(20000)
        subs = [{"id": s["id"], "name": s["name"], "cost": s.get("cost") or 0, "billing_cycle": s.get("billing_cycle") or "monthly",
                 "renews_on": next_renewal(s.get("next_renewal_date"), s.get("billing_cycle") or "monthly", today)} for s in rows]
    used = Counter()
    async for e in db.password_entries.find({"$and": [{"plan": {"$nin": ["", None]}}, scope]} if scope else {"plan": {"$nin": ["", None]}}, {"_id": 0, "plan": 1}):
        used[" ".join(e["plan"].split())] += 1
    names, seen = [], set()
    for name, _ in used.most_common():
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return {"subscriptions": subs, "names": names[:40]}
