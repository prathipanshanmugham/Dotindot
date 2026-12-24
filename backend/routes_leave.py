"""v4.1 Leave — ask for days off, a manager approves, attendance and payroll follow.

  • Leave types with a yearly allowance (Settings in HR → Leave): Casual 12, Sick 12, Earned 15 and Leave without
    pay by default. Half days for types that allow them. Allowances can be changed per person.
  • Only working days count: weekly offs and the person's location holidays are skipped.
  • Approvers: super admins, Admin / CEOs, people with `leave.approve` who can see that location, and the Location
    CEO of the person's location — never the person asking.
  • Approved leave marks the days in attendance (`daily_reports`: status leave / half_day + leave_id). Days someone
    already checked in are left alone. Leave without pay counts as loss of pay in payroll; paid leave never does.
  • Cancelling approved leave (by the person before it starts, or an approver any time) clears those days again.
"""
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user, log_activity
from database import db
from permissions import has_permission, branch_scope
from scope import visible

router = APIRouter()
logger = logging.getLogger(__name__)

DEFAULT_TYPES = [
    {"key": "casual", "label": "Casual leave", "days": 12, "paid": True, "half_day": True, "active": True},
    {"key": "sick", "label": "Sick leave", "days": 12, "paid": True, "half_day": True, "active": True},
    {"key": "earned", "label": "Earned leave", "days": 15, "paid": True, "half_day": False, "active": True},
    {"key": "unpaid", "label": "Leave without pay", "days": None, "paid": False, "half_day": True, "active": True},
]
OPEN = ("pending", "approved")
WORKED = ("office", "wfh", "field")      # a day someone was at work, whatever leave had been approved for it
MAX_SPAN_DAYS = 62


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date().isoformat()


async def get_settings() -> dict:
    d = await db.settings.find_one({"id": "leave"}, {"_id": 0}) or {}
    return {"types": d.get("types") or DEFAULT_TYPES, "year_start_month": int(d.get("year_start_month") or 1)}


def leave_year(d: str, start_month: int) -> (str, str):
    x = date.fromisoformat(d)
    y = x.year if x.month >= start_month else x.year - 1
    s = date(y, start_month, 1)
    e = date(y + 1, start_month, 1) - timedelta(days=1)
    return s.isoformat(), e.isoformat()


def _home_branch(u: dict) -> Optional[str]:
    from routes_daily import _home_branch as hb
    return hb(u)


async def working_days(user: dict, start: str, end: str) -> List[str]:
    from routes_daily import get_settings as daily_settings
    from routes_holidays import holidays_between, holiday_index, off_holiday
    s = await daily_settings()
    off = set(s.get("weekly_off") or [])
    idx = holiday_index(await holidays_between(start, end))
    br = _home_branch(user)
    out, d = [], date.fromisoformat(start)
    while d.isoformat() <= end:
        if d.weekday() not in off and not off_holiday(idx, d.isoformat(), br):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def can_decide(approver: dict, requester: dict) -> bool:
    if approver["id"] == requester["id"]:
        return False
    if approver.get("role") in ("super_admin", "admin"):
        sc = branch_scope(approver)
        return sc is None or _home_branch(requester) in sc or not _home_branch(requester)
    br = _home_branch(requester)
    if br and br in (approver.get("ceo_of") or []):
        return True
    if has_permission(approver, "leave.approve"):
        sc = branch_scope(approver)
        return sc is None or (br in sc if br else True)
    return False


def is_approver(u: dict) -> bool:
    return u.get("role") in ("super_admin", "admin") or bool(u.get("ceo_of")) or has_permission(u, "leave.approve")


async def balances(user: dict, year_of: Optional[str] = None) -> dict:
    s = await get_settings()
    ys, ye = leave_year(year_of or _today(), s["year_start_month"])
    quota = (await db.users.find_one({"id": user["id"]}, {"_id": 0, "leave_quota": 1}) or {}).get("leave_quota") or {}
    used: Dict[str, float] = {}
    pending: Dict[str, float] = {}
    rows = await db.leave_requests.find({"user_id": user["id"], "status": {"$in": list(OPEN)}, "from": {"$lte": ye}, "to": {"$gte": ys}}, {"_id": 0}).to_list(500)
    whole = [d for r in rows if r["status"] == "approved" and not r.get("half") for d in r.get("day_list") or []]
    worked = await db.daily_reports.distinct("date", {"user_id": user["id"], "date": {"$in": whole}, "status": {"$in": list(WORKED)}}) if whole else []
    for r in rows:
        kept = [d for d in r.get("day_list") or [] if ys <= d <= ye and (r["status"] == "pending" or r.get("half") or d not in worked)]   # came to work after all: that day isn't used up
        into = used if r["status"] == "approved" else pending
        into[r["type"]] = into.get(r["type"], 0) + len(kept) * (0.5 if r.get("half") else 1)
    out = []
    for t in s["types"]:
        if not t.get("active", True):
            continue
        allowed = quota.get(t["key"], t.get("days"))
        u, p = used.get(t["key"], 0), pending.get(t["key"], 0)
        out.append({"key": t["key"], "label": t["label"], "paid": t.get("paid", True), "half_day": t.get("half_day", False),
                    "allowed": allowed, "used": u, "pending": p, "left": (None if allowed is None else round(allowed - u - p, 1))})
    return {"year_start": ys, "year_end": ye, "types": out}


async def _mark_days(req: dict, by: str) -> List[str]:
    """Approved: put the leave on each working day (skipping days the person already checked in)."""
    from routes_daily import _upsert
    t = next((x for x in (await get_settings())["types"] if x["key"] == req["type"]), {"paid": True})
    person = await db.users.find_one({"id": req["user_id"]}, {"_id": 0})
    skipped = []
    for d in req.get("day_list") or []:
        rec = await db.daily_reports.find_one({"user_id": req["user_id"], "date": d}, {"_id": 0})
        if rec and rec.get("check_in_at"):
            skipped.append(d)
            continue
        await _upsert(req["user_id"], d, {"status": "half_day" if req.get("half") else "leave", "leave_id": req["id"], "leave_type": req["type"],
                                          "leave_paid": bool(t.get("paid", True)), "leave_half": bool(req.get("half")), "late": False, "late_by_min": 0,
                                          "marked_by": by, "marked_note": f"{t.get('label', 'Leave')} approved"}, person)
    return skipped


async def _unmark_days(req: dict):
    await db.daily_reports.update_many({"user_id": req["user_id"], "leave_id": req["id"], "check_in_at": None},
                                       {"$set": {"status": None, "marked_note": "Leave cancelled"},
                                        "$unset": {"leave_id": "", "leave_type": "", "leave_paid": "", "leave_half": ""}})
    await db.daily_reports.update_many({"user_id": req["user_id"], "leave_id": req["id"]},
                                       {"$unset": {"leave_id": "", "leave_type": "", "leave_paid": "", "leave_half": ""}})


async def _approver_ids(requester: dict) -> List[str]:
    out = []
    async for u in db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0}):
        if can_decide(u, requester) and (u.get("role") in ("super_admin", "admin") or u.get("ceo_of") or has_permission(u, "leave.approve")):
            out.append(u["id"])
    return out


# ───────────────────────────── API ─────────────────────────────
class LeaveIn(BaseModel):
    type: str
    start: str = Field(..., alias="from")
    end: str = Field(..., alias="to")
    half: Optional[str] = ""          # "" | first | second  (only for one day)
    reason: Optional[str] = ""

    model_config = {"populate_by_name": True}


class NoteIn(BaseModel):
    note: Optional[str] = ""


class SettingsIn(BaseModel):
    types: List[dict]
    year_start_month: int = Field(1, ge=1, le=12)


class QuotaIn(BaseModel):
    quota: Dict[str, Optional[float]]


def _out(r: dict, me: dict = None, requester: dict = None) -> dict:
    o = {k: v for k, v in r.items() if k != "_id"}
    if me is not None and requester is not None:
        o["can_decide"] = r["status"] == "pending" and can_decide(me, requester)
    return o


@router.get("/leave/types")
async def leave_types(user: dict = Depends(get_current_user)):
    s = await get_settings()
    return {"types": [t for t in s["types"] if t.get("active", True)], "year_start_month": s["year_start_month"]}


@router.get("/leave/balance")
async def my_balance(user_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    target = user
    if user_id and user_id != user["id"]:
        target = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
        if not target:
            raise HTTPException(status_code=404, detail="Person not found")
        if not (can_decide(user, target) or (has_permission(user, "hr") and (await visible(user)).person(target["id"]))):
            raise HTTPException(status_code=403, detail="You can't see this person's leave")
    return await balances(target)


@router.post("/leave/requests")
async def ask_leave(body: LeaveIn, user: dict = Depends(get_current_user)):
    s = await get_settings()
    t = next((x for x in s["types"] if x["key"] == body.type and x.get("active", True)), None)
    if not t:
        raise HTTPException(status_code=400, detail="Choose a leave type")
    try:
        a, b = date.fromisoformat(body.start), date.fromisoformat(body.end)
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates are YYYY-MM-DD")
    if b < a:
        raise HTTPException(status_code=400, detail="The last day is before the first day")
    if (b - a).days + 1 > MAX_SPAN_DAYS:
        raise HTTPException(status_code=400, detail=f"Ask for at most {MAX_SPAN_DAYS} days at a time")
    if a.isoformat() < (date.fromisoformat(_today()) - timedelta(days=60)).isoformat():
        raise HTTPException(status_code=400, detail="That's too far back — ask HR to mark it")
    half = (body.half or "").strip()
    if half and half not in ("first", "second"):
        raise HTTPException(status_code=400, detail="Half day is the first or second half")
    if half and (a != b or not t.get("half_day")):
        raise HTTPException(status_code=400, detail="Half days are for one day, and only for leave types that allow them")
    days = await working_days(user, a.isoformat(), b.isoformat())
    if not days:
        raise HTTPException(status_code=400, detail="Those days are all weekly offs or holidays — no leave needed")
    clash = await db.leave_requests.find_one({"user_id": user["id"], "status": {"$in": list(OPEN)}, "day_list": {"$in": days}}, {"_id": 0, "from": 1, "to": 1})
    if clash:
        raise HTTPException(status_code=400, detail=f"You already have leave on some of these days ({clash['from']} to {clash['to']})")
    count = 0.5 if half else float(len(days))
    by_year: Dict[str, List[str]] = {}                       # leave over New Year uses each year's own allowance
    for d in days:
        by_year.setdefault(leave_year(d, s["year_start_month"])[0], []).append(d)
    for first, some in by_year.items():
        bal = next((x for x in (await balances(user, some[0]))["types"] if x["key"] == t["key"]), None)
        if bal and bal["left"] is not None and (0.5 if half else len(some)) > bal["left"] + 1e-9:
            this = leave_year(_today(), s["year_start_month"])[0] == first
            raise HTTPException(status_code=400, detail=f"Only {max(bal['left'], 0):g} day{'s' if bal['left'] != 1 else ''} of {t['label'].lower()} left "
                                + ("this year" if this else f"in the leave year that starts on {date.fromisoformat(first).strftime('%d %b %Y')}"))
    doc = {"id": str(uuid.uuid4()), "user_id": user["id"], "user_name": user["name"], "branch_id": _home_branch(user), "type": t["key"], "type_label": t["label"],
           "paid": bool(t.get("paid", True)), "from": a.isoformat(), "to": b.isoformat(), "half": half, "day_list": days, "days": count,
           "reason": (body.reason or "").strip()[:500], "status": "pending", "created_at": _now(), "decided_by": None, "decided_by_name": None,
           "decided_at": None, "note": "", "skipped_days": []}
    await db.leave_requests.insert_one(dict(doc))
    await log_activity(user, "leave_requested", "leave", doc["id"], f"{t['label']} · {doc['from']} → {doc['to']} · {count:g} day(s)")
    try:
        from messaging import notify
        when = doc["from"] if doc["from"] == doc["to"] else f"{doc['from']} to {doc['to']}"
        await notify(await _approver_ids(user), f"{user['name']} asked for leave", f"{t['label']} · {when} · {count:g} day{'s' if count != 1 else ''}",
                     "/leave?tab=approve", kind="approvals", icon="hr")
    except Exception:  # noqa: BLE001 — the work is saved; only the message failed
        logger.exception("Not sent: the alert about a leave request")
    return doc


@router.get("/leave/requests")
async def list_leave(view: str = "mine", status: Optional[str] = None, month: Optional[str] = None, user: dict = Depends(get_current_user)):
    if view == "mine":
        since = (date.fromisoformat(_today()) - timedelta(days=400)).isoformat()
        rows = await db.leave_requests.find({"user_id": user["id"], "to": {"$gte": since}}, {"_id": 0}).sort("from", -1).to_list(300)
        return {"requests": rows}
    if not is_approver(user):
        raise HTTPException(status_code=403, detail="Only approvers see other people's leave")
    q: dict = {}
    if status:
        q["status"] = status
    if month:
        q["from"] = {"$lte": f"{month}-31"}
        q["to"] = {"$gte": f"{month}-01"}
    if view == "approve" and not status:
        q["$or"] = [{"status": "pending"}, {"decided_at": {"$gte": (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()}}]
    people = {u["id"]: u async for u in db.users.find({}, {"_id": 0, "password_hash": 0})}
    out, sees = [], await visible(user)
    for r in await db.leave_requests.find(q, {"_id": 0}).sort("created_at", -1).to_list(2000):
        p = people.get(r["user_id"])
        if not p or r["user_id"] == user["id"] and view == "approve":
            continue
        if not can_decide(user, p) and not (view == "all" and has_permission(user, "hr") and sees.person(p["id"])):
            continue
        out.append(_out(r, user, p))
    out.sort(key=lambda r: (r["status"] != "pending", r["from"] if r["status"] == "pending" else ""), reverse=False)
    return {"requests": out, "waiting": sum(1 for r in out if r["status"] == "pending" and r.get("can_decide"))}


async def _decide(rid: str, user: dict, approve: bool, note: str) -> dict:
    r = await db.leave_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Request not found")
    requester = await db.users.find_one({"id": r["user_id"]}, {"_id": 0, "password_hash": 0}) or {"id": r["user_id"]}
    if not can_decide(user, requester):
        raise HTTPException(status_code=403, detail="You can't decide this request")
    new = "approved" if approve else "declined"
    claimed = await db.leave_requests.find_one_and_update({"id": rid, "status": "pending"}, {"$set": {"status": new, "decided_by": user["id"], "decided_by_name": user["name"],
                                                                                                    "decided_at": _now(), "note": (note or "")[:300]}})
    if not claimed:
        raise HTTPException(status_code=409, detail="Someone already decided this request")
    r.update({"status": new, "decided_by_name": user["name"], "note": (note or "")[:300]})
    if approve:
        skipped = await _mark_days(r, user["name"])
        if skipped:
            await db.leave_requests.update_one({"id": rid}, {"$set": {"skipped_days": skipped}})
            r["skipped_days"] = skipped
    await log_activity(user, f"leave_{new}", "leave", rid, f"{r['user_name']} · {r['type_label']} · {r['from']} → {r['to']}")
    try:
        from messaging import notify
        when = r["from"] if r["from"] == r["to"] else f"{r['from']} to {r['to']}"
        await notify([r["user_id"]], f"Leave {new}: {when}", f"{r['type_label']} · by {user['name']}" + (f" — {note}" if note else ""),
                     "/my-hr?tab=leave", kind="approvals", icon="hr")
    except Exception:  # noqa: BLE001 — the work is saved; only the message failed
        logger.exception("Not sent: the alert about a decision on leave")
    return r


@router.post("/leave/requests/{rid}/approve")
async def approve_leave(rid: str, body: NoteIn = NoteIn(), user: dict = Depends(get_current_user)):
    return await _decide(rid, user, True, body.note or "")


@router.post("/leave/requests/{rid}/decline")
async def decline_leave(rid: str, body: NoteIn = NoteIn(), user: dict = Depends(get_current_user)):
    return await _decide(rid, user, False, body.note or "")


@router.post("/leave/requests/{rid}/cancel")
async def cancel_leave(rid: str, user: dict = Depends(get_current_user)):
    r = await db.leave_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Request not found")
    requester = await db.users.find_one({"id": r["user_id"]}, {"_id": 0, "password_hash": 0}) or {"id": r["user_id"]}
    mine = r["user_id"] == user["id"]
    if not mine and not can_decide(user, requester):
        raise HTTPException(status_code=403, detail="You can't cancel this request")
    if r["status"] not in OPEN:
        raise HTTPException(status_code=400, detail="This request is already closed")
    if mine and r["status"] == "approved" and r["from"] <= _today():
        raise HTTPException(status_code=400, detail="This leave has started — ask your manager or HR to change it")
    claimed = await db.leave_requests.find_one_and_update({"id": rid, "status": r["status"]},
                                                          {"$set": {"status": "cancelled", "cancelled_by": user["name"], "cancelled_at": _now()}})
    if not claimed:
        raise HTTPException(status_code=409, detail="This request just changed — reload")
    if r["status"] == "approved":
        await _unmark_days(r)
    await log_activity(user, "leave_cancelled", "leave", rid, f"{r['user_name']} · {r['from']} → {r['to']}")
    if not mine:
        try:
            from messaging import notify
            await notify([r["user_id"]], f"Leave cancelled: {r['from']}", f"by {user['name']}", "/my-hr?tab=leave", kind="approvals", icon="hr")
        except Exception:  # noqa: BLE001 — the work is saved; only the message failed
            logger.exception("Not sent: the alert about cancelled leave")
    return {"ok": True}


@router.get("/leave/team")
async def team_balances(user: dict = Depends(get_current_user)):
    """Approvers: everyone they look after, with what's left of each leave type this year."""
    if not is_approver(user):
        raise HTTPException(status_code=403, detail="Only approvers see this")
    out, sees = [], await visible(user)
    async for p in db.users.find({"is_active": {"$ne": False}, "role": {"$ne": "super_admin"}}, {"_id": 0, "password_hash": 0}):
        if p["id"] == user["id"] or not (can_decide(user, p) or (has_permission(user, "hr") and sees.person(p["id"]))):
            continue
        b = await balances(p)
        out.append({"id": p["id"], "name": p["name"], "role": p.get("role"), "branch_id": _home_branch(p), "types": b["types"]})
    out.sort(key=lambda x: x["name"])
    return {"people": out}


@router.get("/leave/settings")
async def leave_settings(user: dict = Depends(get_current_user)):
    return await get_settings()


@router.put("/leave/settings")
async def save_leave_settings(body: SettingsIn, user: dict = Depends(get_current_user)):
    if not (has_permission(user, "hr.manage") or user.get("role") in ("super_admin", "admin")):
        raise HTTPException(status_code=403, detail="Only HR can change leave types")
    types, keys = [], set()
    for t in body.types:
        key = "".join(ch for ch in str(t.get("key") or t.get("label") or "").lower().replace(" ", "_") if ch.isalnum() or ch == "_")[:30]
        label = str(t.get("label") or "").strip()[:60]
        if not key or not label or key in keys:
            continue
        days = t.get("days")
        days = None if days in (None, "") else max(0.0, min(float(days), 365.0))
        keys.add(key)
        types.append({"key": key, "label": label, "days": days, "paid": bool(t.get("paid", True)), "half_day": bool(t.get("half_day", False)),
                      "active": bool(t.get("active", True))})
    if not types:
        raise HTTPException(status_code=400, detail="Keep at least one leave type")
    await db.settings.update_one({"id": "leave"}, {"$set": {"id": "leave", "types": types, "year_start_month": body.year_start_month,
                                                            "updated_at": _now(), "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "leave_settings", "settings", "leave", ", ".join(f"{t['label']} {t['days'] if t['days'] is not None else '∞'}" for t in types))
    return await get_settings()


@router.put("/leave/quota/{uid}")
async def set_quota(uid: str, body: QuotaIn, user: dict = Depends(get_current_user)):
    if not (has_permission(user, "hr.manage") or user.get("role") in ("super_admin", "admin")):
        raise HTTPException(status_code=403, detail="Only HR can change someone's allowance")
    p = await db.users.find_one({"id": uid}, {"_id": 0, "id": 1, "name": 1})
    if not p:
        raise HTTPException(status_code=404, detail="Person not found")
    keys = {t["key"] for t in (await get_settings())["types"]}
    quota = {k: (None if v is None else max(0.0, min(float(v), 365.0))) for k, v in body.quota.items() if k in keys}
    await db.users.update_one({"id": uid}, {"$set": {"leave_quota": {k: v for k, v in quota.items() if v is not None}}})
    await log_activity(user, "leave_quota", "user", uid, f"{p['name']}: {quota}")
    return await balances({"id": uid})


async def leave_alerts(user: dict) -> list:
    if not is_approver(user):
        return []
    n = 0
    async for r in db.leave_requests.find({"status": "pending", "user_id": {"$ne": user["id"]}}, {"_id": 0, "user_id": 1}):
        p = await db.users.find_one({"id": r["user_id"]}, {"_id": 0, "password_hash": 0})
        if p and can_decide(user, p):
            n += 1
    return [{"kind": "hr", "title": f"{n} leave request{'s' if n > 1 else ''} waiting for you", "sub": "Approve or decline", "link": "/leave?tab=approve",
             "date": _today()}] if n else []
