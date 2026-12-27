"""Password Manager module (permission key: password_manager).

- Secrets encrypted at rest with Fernet (same infra as client credentials).
- Passwords are NEVER returned in list endpoints and never logged.
- Reveal requires the requester to RE-ENTER THEIR OWN login password AND the
  password_manager.reveal permission (default: super_admin + admin only).
- v4.0: super admins and Admin / CEOs open passwords directly. Everyone else must ASK to see one. A CEO approves
  (a super admin, anyone with the Admin / CEO role, or the Location CEO of the entry's location; never the person
  asking), and the approval opens the password ONCE — one reveal or one copy, within 24 hours.
- v4.0: entries follow location access, like every other record.
- v4.12: which plan a login is on (free, Pro, Max …), what it costs and when it renews is for admins only (login_plans.py). _public() leaves it out
  unless it is handed over, so a new page can't give it away.
- Every create/update/delete/reveal (and denied reveal) audited to activity_logs.
- Email reminders intentionally NOT implemented: no email provider is configured
  (pending user setup) — in-app notification bell only.
"""
import re
import uuid
import secrets
import string
from datetime import datetime, timezone, timedelta, date
from typing import Literal, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from database import db
from clock import ist_today
from changes import Changes
from auth import get_current_user, encrypt_secret, decrypt_secret, verify_password, log_activity
from permissions import has_permission, branch_scope
from revenue import to_date
import login_plans

router = APIRouter()


class EntryIn(BaseModel):
    name: str
    login_url: Optional[str] = ""
    username: str
    password: Optional[str] = None
    plan: Optional[str] = ""                                       # from here to subscription_id: only from admins (login_plans.py)
    renewal_date: Optional[str] = None
    cost: float = Field(0, ge=0, le=1e10, allow_inf_nan=False)     # for each billing_cycle
    billing_cycle: Literal["monthly", "quarterly", "yearly"] = "yearly"
    currency: str = "INR"
    subscription_id: Optional[str] = None                          # the same thing in Finance → Subscriptions: cost and renewal come from there
    owner_id: Optional[str] = None
    branch_id: Optional[str] = None
    twofa_enabled: bool = False
    twofa_method: Optional[str] = None  # app | sms | email
    last_password_changed: Optional[str] = None
    change_interval_days: int = 90
    notes: Optional[str] = ""


class EntryUpdate(Changes, EntryIn, of=EntryIn):
    name: Optional[str] = None
    username: Optional[str] = None


class RevealBody(BaseModel):
    login_password: str
    request_id: Optional[str] = None


class AskBody(BaseModel):
    reason: Optional[str] = ""


class DecideBody(BaseModel):
    note: Optional[str] = ""


def _due_info(e: dict, today: str):
    lc = to_date(e.get("last_password_changed"))
    iv = e.get("change_interval_days") or 90
    if not lc:
        return None, "unknown"
    due = (lc + timedelta(days=iv)).isoformat()
    week = (date.fromisoformat(today) + timedelta(days=7)).isoformat()
    if due < today:
        status = "overdue"
    elif due <= week:
        status = "due_soon"
    else:
        status = "ok"
    return due, status


APPROVAL_HOURS = 24
OPEN = ("pending", "approved")


def _scope_q(user: dict) -> dict:
    """Entries this person can see: their locations, entries with no location (company-wide tools), and their own."""
    scope = branch_scope(user)
    if scope is None:
        return {}
    return {"$or": [{"branch_id": {"$in": scope}}, {"branch_id": {"$in": [None, ""]}}, {"branch_id": {"$exists": False}},
                    {"owner_id": user["id"]}]}


async def _entry(entry_id: str, user: dict) -> dict:
    q = {"id": entry_id}
    sq = _scope_q(user)
    e = await db.password_entries.find_one({"$and": [q, sq]} if sq else q, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Entry not found")
    return e


DIRECT_ROLES = ("super_admin", "admin")   # open passwords without asking


def opens_directly(user: dict) -> bool:
    """Super admins and Admin / CEOs see passwords straight away (still with their own login password)."""
    return user.get("role") in DIRECT_ROLES


def can_approve(user: dict, entry: dict) -> bool:
    """CEOs approve: super admins, the Admin / CEO role, and the Location CEO of the entry's location."""
    if user.get("role") in ("super_admin", "admin"):
        scope = branch_scope(user)
        return scope is None or not entry.get("branch_id") or entry["branch_id"] in scope
    return bool(entry.get("branch_id")) and entry["branch_id"] in (user.get("ceo_of") or [])


def is_approver(user: dict) -> bool:
    return user.get("role") in ("super_admin", "admin") or bool(user.get("ceo_of"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _live(r: dict, now: str) -> dict:
    """An approval nobody used within 24 hours has expired."""
    if r.get("status") == "approved" and (r.get("expires_at") or "") <= now:
        r = {**r, "status": "expired"}
    return r


def _public(e: dict, plan: Optional[dict] = None) -> dict:
    """An entry without its password. plan: what login_plans.told() says, for an admin; without it the plan isn't in the answer."""
    out = {k: v for k, v in e.items() if k not in ("_id", "password_encrypted", *login_plans.FIELDS)}
    return {**out, **(plan or {}), "has_password": bool(e.get("password_encrypted"))}


@router.get("/passwords")
async def list_entries(twofa: Optional[str] = None, status: Optional[str] = None,
                       branch: Optional[str] = None, owner: Optional[str] = None,
                       search: Optional[str] = None, client: Optional[str] = None, plan: Optional[str] = None, user: dict = Depends(get_current_user)):
    """The saved logins, never with a password. Admins also get the plan of each: level (premium, free, or "" when nobody has said), plan ("Pro", "Max" …),
    cost for each billing_cycle, renews_on, and the subscription in Finance it is linked to. plan=premium | free | none | renewing (within 30 days): only admins."""
    admin = login_plans.seen_by(user)
    if plan and not admin:
        raise HTTPException(status_code=403, detail="Only admins see which plan an app is on")
    if plan and plan not in login_plans.SHOW:
        raise HTTPException(status_code=400, detail="plan must be premium, free, none or renewing")
    q = {"client_id": client} if client else {}
    if twofa == "off":
        q["twofa_enabled"] = False
    elif twofa == "on":
        q["twofa_enabled"] = True
    if branch:
        q["branch_id"] = branch
    if owner:
        q["owner_id"] = owner
    if search:
        like = {"$regex": re.escape(search), "$options": "i"}
        q["$or"] = [{"name": like}, *([{"plan": like}] if admin else [])]          # "max" finds what is on a Max plan, for those who may know
    sq = _scope_q(user)
    rows = await db.password_entries.find({"$and": [q, sq]} if sq else q, {"_id": 0}).sort("name", 1).to_list(20000)
    now = _now_iso()
    mine, direct = {}, opens_directly(user)
    async for r in db.password_view_requests.find({"requester_id": user["id"], "status": {"$in": list(OPEN)}}, {"_id": 0}).sort("created_at", 1):
        mine[r["entry_id"]] = _live(r, now)
    day = ist_today()
    today = day.isoformat()
    subs = await login_plans.linked(user, rows) if admin else None
    umap = {u["id"]: u["name"] for u in await db.users.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    bmap = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(50)}
    out = []
    for e in rows:
        p = _public(e, login_plans.told(e, subs, day) if admin else None)
        if plan and not login_plans.is_shown(p, plan, day):
            continue
        p["owner_name"] = umap.get(e.get("owner_id"), "")
        p["branch_name"] = bmap.get(e.get("branch_id"), "")
        p["change_due_date"], p["change_status"] = _due_info(e, today)
        r = mine.get(e["id"])
        p["my_request"] = ({k: r.get(k) for k in ("id", "status", "created_at", "decided_by_name", "expires_at")}
                           if r and r["status"] in OPEN and not direct else None)
        if status and p["change_status"] != status:
            continue
        out.append(p)
    return out


@router.get("/passwords/summary")
async def summary(user: dict = Depends(get_current_user)):
    sq = _scope_q(user)
    rows = await db.password_entries.find(sq, {"_id": 0, "password_encrypted": 0}).to_list(20000)
    today = ist_today()
    t_iso = today.isoformat()
    overdue = due_soon = 0
    for e in rows:
        _, st = _due_info(e, t_iso)
        if st == "overdue":
            overdue += 1
        elif st == "due_soon":
            due_soon += 1
    plans = {}
    if login_plans.seen_by(user):
        subs = await login_plans.linked(user, rows)
        plans = login_plans.counts([login_plans.told(e, subs, today) for e in rows], today)
    return {
        "total": len(rows),
        "without_2fa": sum(1 for e in rows if not e.get("twofa_enabled")),
        "overdue": overdue,
        "due_soon": due_soon,
        **plans,                                      # premium, free, no_plan, renewals_30d: only admins
        "direct_view": opens_directly(user),
        "to_approve": await _pending_for(user) if is_approver(user) else 0,
        "email_reminders": "not configured — pending email provider setup (in-app reminders active)",
    }


@router.get("/passwords/plan-options")
async def plan_options(user: dict = Depends(get_current_user)):
    """For an admin's form: the running subscriptions in Finance a login can be linked to, and the plan names in use."""
    if not login_plans.seen_by(user):
        raise HTTPException(status_code=403, detail="Only admins see which plan an app is on")
    return await login_plans.options(user, _scope_q(user))


@router.post("/passwords")
async def create_entry(body: EntryIn, user: dict = Depends(get_current_user)):
    doc = await login_plans.taken(user, body.model_dump())
    pw = doc.pop("password", None)
    doc["password_encrypted"] = encrypt_secret(pw) if pw else ""
    if pw and not doc.get("last_password_changed"):
        doc["last_password_changed"] = ist_today().isoformat()
    doc.update({"id": str(uuid.uuid4()), "owner_id": doc.get("owner_id") or user["id"],
                "created_at": datetime.now(timezone.utc).isoformat(), "created_by": user["id"]})
    await db.password_entries.insert_one(dict(doc))
    await log_activity(user, "password_entry_created", "password", doc["id"], doc["name"])
    return _public(doc, login_plans.told(doc, await login_plans.linked(user, [doc]), ist_today()) if login_plans.seen_by(user) else None)


@router.put("/passwords/{entry_id}")
async def update_entry(entry_id: str, body: EntryUpdate, user: dict = Depends(get_current_user)):
    e = await _entry(entry_id, user)
    updates = await login_plans.taken(user, body.model_dump(exclude_unset=True), e)
    pw = updates.pop("password", None)
    if pw:
        updates["password_encrypted"] = encrypt_secret(pw)
        updates["last_password_changed"] = ist_today().isoformat()
    if updates:
        await db.password_entries.update_one({"id": entry_id}, {"$set": updates})
    await log_activity(user, "password_entry_updated", "password", entry_id, updates.get("name") or e["name"])
    return {"ok": True}


@router.delete("/passwords/{entry_id}")
async def delete_entry(entry_id: str, user: dict = Depends(get_current_user)):
    """Whoever may delete passwords, and people their own entries."""
    await _entry(entry_id, user)
    from routes_records import delete_from_page
    return await delete_from_page("password_entries", entry_id, user, ("admin",), "Entry", "password_entry_deleted", own="owner_id")


async def _verify_reveal(entry_id: str, body: RevealBody, user: dict, action: str):
    if not has_permission(user, "password_manager.reveal"):
        raise HTTPException(status_code=403, detail="You don't have reveal permission for the password manager")
    me = await db.users.find_one({"id": user["id"]})
    if not me or not me.get("password_hash") or not verify_password(body.login_password, me["password_hash"]):
        await log_activity(user, f"{action}_denied", "password", entry_id, "incorrect login password")
        raise HTTPException(status_code=403, detail="Your login password is incorrect")
    e = await _entry(entry_id, user)
    if not e.get("password_encrypted"):
        raise HTTPException(status_code=404, detail="No password stored for this entry")
    if not opens_directly(user):
        # one approved request opens the password once: claim it atomically so it can't be used twice
        now = _now_iso()
        q = {"entry_id": entry_id, "requester_id": user["id"], "status": "approved", "expires_at": {"$gt": now}}
        if body.request_id:
            q["id"] = body.request_id
        r = await db.password_view_requests.find_one_and_update(
            q, {"$set": {"status": "used", "used_at": now, "used_action": "copy" if action == "password_copied" else "reveal"}})
        if not r:
            await log_activity(user, f"{action}_denied", "password", entry_id, "no approved request")
            raise HTTPException(status_code=403, detail="Ask a CEO to approve first. Each approval shows the password once.")
    await log_activity(user, action, "password", entry_id, e["name"])
    return e


@router.post("/passwords/{entry_id}/reveal")
async def reveal_password(entry_id: str, body: RevealBody, user: dict = Depends(get_current_user)):
    e = await _verify_reveal(entry_id, body, user, "password_revealed")
    return {"id": entry_id, "password": decrypt_secret(e["password_encrypted"]), "hide_after_seconds": 30}


@router.post("/passwords/{entry_id}/copy")
async def copy_password(entry_id: str, body: RevealBody, user: dict = Depends(get_current_user)):
    """Same verification as reveal; logged separately as password_copied (clipboard-only on the client)."""
    e = await _verify_reveal(entry_id, body, user, "password_copied")
    return {"id": entry_id, "password": decrypt_secret(e["password_encrypted"]), "clear_after_seconds": 30}


# ---------------- v4.0: asking a CEO to see a password ----------------
def _req_out(r: dict, now: str, user: dict = None, entry: dict = None) -> dict:
    r = _live(r, now)
    out = {k: v for k, v in r.items() if k != "_id"}
    if user is not None and entry is not None:
        out["can_decide"] = r["status"] == "pending" and r["requester_id"] != user["id"] and can_approve(user, entry)
    return out


@router.post("/passwords/{entry_id}/request")
async def ask_to_view(entry_id: str, body: AskBody, user: dict = Depends(get_current_user)):
    """Ask a CEO for one look at this password. Asking again while a request is open returns that request."""
    if not has_permission(user, "password_manager.reveal"):
        raise HTTPException(status_code=403, detail="You don't have permission to see passwords")
    if opens_directly(user):
        raise HTTPException(status_code=400, detail="Super admins and Admin / CEOs open passwords directly — no approval needed")
    e = await _entry(entry_id, user)
    if not e.get("password_encrypted"):
        raise HTTPException(status_code=404, detail="No password stored for this entry")
    now = _now_iso()
    async for r in db.password_view_requests.find({"entry_id": entry_id, "requester_id": user["id"], "status": {"$in": list(OPEN)}}, {"_id": 0}):
        if _live(r, now)["status"] in OPEN:
            return _req_out(r, now)
    reason = (body.reason or "").strip()[:300]
    doc = {"id": str(uuid.uuid4()), "entry_id": entry_id, "entry_name": e["name"], "branch_id": e.get("branch_id") or None,
           "requester_id": user["id"], "requester_name": user.get("name"), "reason": reason, "status": "pending",
           "created_at": now, "decided_by": None, "decided_by_name": None, "decided_at": None, "note": "",
           "expires_at": None, "used_at": None}
    await db.password_view_requests.insert_one(dict(doc))
    await log_activity(user, "password_view_requested", "password", entry_id, e["name"])
    return doc


async def _pending_for(user: dict) -> int:
    """Requests waiting for this person's decision."""
    n = 0
    rows = await db.password_view_requests.find({"status": "pending", "requester_id": {"$ne": user["id"]}}, {"_id": 0, "branch_id": 1}).to_list(500)
    for r in rows:
        if can_approve(user, {"branch_id": r.get("branch_id")}):
            n += 1
    return n


@router.get("/password-requests")
async def list_requests(view: str = "approve", user: dict = Depends(get_current_user)):
    """view=approve: requests this CEO can decide (waiting first, then the last 30 days). view=mine: my own requests."""
    now = _now_iso()
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    if view == "mine":
        rows = await db.password_view_requests.find({"requester_id": user["id"], "created_at": {"$gte": since}}, {"_id": 0}).sort("created_at", -1).to_list(200)
        return {"requests": [_req_out(r, now) for r in rows]}
    if view != "approve":
        raise HTTPException(status_code=400, detail="view must be approve or mine")
    if not is_approver(user):
        raise HTTPException(status_code=403, detail="Only a CEO can approve password requests")
    rows = await db.password_view_requests.find({"$or": [{"status": "pending"}, {"created_at": {"$gte": since}}]}, {"_id": 0}).sort("created_at", -1).to_list(500)
    names = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(100)}
    out = []
    for r in rows:
        if not can_approve(user, {"branch_id": r.get("branch_id")}):
            continue
        o = _req_out(r, now, user, {"branch_id": r.get("branch_id")})
        o["branch_name"] = names.get(r.get("branch_id")) or ""
        out.append(o)
    out.sort(key=lambda o: o["status"] != "pending")   # waiting first; newest first within each group
    return {"requests": out, "waiting": sum(1 for o in out if o.get("can_decide"))}


async def _decide(rid: str, user: dict, approve: bool, note: str):
    r = await db.password_view_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Request not found")
    if r["requester_id"] == user["id"]:
        raise HTTPException(status_code=403, detail="Someone else has to approve your own request")
    if not can_approve(user, {"branch_id": r.get("branch_id")}):
        raise HTTPException(status_code=403, detail="Only a CEO for this password's location can decide this")
    now = _now_iso()
    sets = {"status": "approved" if approve else "declined", "decided_by": user["id"], "decided_by_name": user.get("name"),
            "decided_at": now, "note": (note or "").strip()[:300]}
    if approve:
        sets["expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=APPROVAL_HOURS)).isoformat()
    done = await db.password_view_requests.find_one_and_update({"id": rid, "status": "pending"}, {"$set": sets})
    if not done:
        raise HTTPException(status_code=409, detail="This request was already decided")
    await log_activity(user, "password_view_approved" if approve else "password_view_declined", "password", r["entry_id"],
                       f"{r['entry_name']} for {r.get('requester_name') or 'a teammate'}")
    return _req_out({**r, **sets}, now)


@router.post("/password-requests/{rid}/approve")
async def approve_request(rid: str, body: DecideBody = DecideBody(), user: dict = Depends(get_current_user)):
    return await _decide(rid, user, True, body.note)


@router.post("/password-requests/{rid}/decline")
async def decline_request(rid: str, body: DecideBody = DecideBody(), user: dict = Depends(get_current_user)):
    return await _decide(rid, user, False, body.note)


@router.post("/password-requests/{rid}/cancel")
async def cancel_request(rid: str, user: dict = Depends(get_current_user)):
    r = await db.password_view_requests.find_one_and_update(
        {"id": rid, "requester_id": user["id"], "status": {"$in": list(OPEN)}}, {"$set": {"status": "cancelled", "decided_at": _now_iso()}})
    if not r:
        raise HTTPException(status_code=404, detail="No open request to cancel")
    return {"ok": True}


async def password_request_alerts(user: dict) -> list:
    """Bell items: requests waiting for a CEO, and approvals / refusals for the person who asked."""
    items = []
    if is_approver(user):
        n = await _pending_for(user)
        if n:
            items.append({"kind": "password", "title": f"{n} password request{'s' if n > 1 else ''} waiting for you",
                          "sub": "Approve to let them see it once", "link": "/password-requests", "date": ist_today().isoformat()})
    now = _now_iso()
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    async for r in db.password_view_requests.find({"requester_id": user["id"], "status": {"$in": ["approved", "declined"]},
                                                   "decided_at": {"$gte": since}}, {"_id": 0}):
        r = _live(r, now)
        if r["status"] == "approved":
            items.append({"kind": "password", "title": f"Approved: you can see {r['entry_name']} once",
                          "sub": f"By {r.get('decided_by_name') or 'a CEO'} · open it within 24 hours", "link": "/passwords", "date": r["decided_at"][:10]})
        elif r["status"] == "declined":
            items.append({"kind": "password", "title": f"Declined: {r['entry_name']}",
                          "sub": (r.get("note") or f"By {r.get('decided_by_name') or 'a CEO'}")[:120], "link": "/passwords", "date": r["decided_at"][:10]})
    return items


@router.get("/passwords/generate")
async def generate_password(length: int = 16, user: dict = Depends(get_current_user)):
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_+="
    length = max(12, min(length, 40))
    pw = "".join(secrets.choice(alphabet) for _ in range(length))
    return {"password": pw}


# ---------------- Idempotent seed (from existing subscription stack) ----------------
def _d(days: int) -> str:
    return (ist_today() + timedelta(days=days)).isoformat()


async def seed_password_entries():
    seed = [
        {"name": "Figma", "login_url": "https://figma.com", "username": "design@dotindot.in", "plan": "Professional",
         "renewal_date": _d(45), "cost": 12000, "owner_id": "user-designer", "branch_id": "seed-branch-01",
         "twofa_enabled": True, "twofa_method": "app", "last_password_changed": _d(-30), "change_interval_days": 90},
        {"name": "Adobe Creative Cloud", "login_url": "https://adobe.com", "username": "studio@dotindot.in", "plan": "All Apps",
         "renewal_date": _d(60), "cost": 48000, "owner_id": "user-designer", "branch_id": "seed-branch-01",
         "twofa_enabled": False, "twofa_method": None, "last_password_changed": _d(-150), "change_interval_days": 90},
        {"name": "Google Workspace", "login_url": "https://admin.google.com", "username": "admin@dotindot.in", "plan": "Business Standard",
         "renewal_date": _d(5), "cost": 30000, "owner_id": "user-admin", "branch_id": "seed-branch-01",
         "twofa_enabled": True, "twofa_method": "app", "last_password_changed": _d(-20), "change_interval_days": 90},
        {"name": "OpenAI Platform", "login_url": "https://platform.openai.com", "username": "ai@dotindot.in", "plan": "Pay-as-you-go",
         "renewal_date": None, "cost": 25000, "owner_id": "user-dev", "branch_id": "seed-branch-01",
         "twofa_enabled": False, "twofa_method": None, "last_password_changed": _d(-100), "change_interval_days": 60},
        {"name": "Canva Teams", "login_url": "https://canva.com", "username": "social@dotindot.in", "plan": "Teams",
         "renewal_date": _d(25), "cost": 9000, "owner_id": "user-social", "branch_id": "seed-branch-02",
         "twofa_enabled": True, "twofa_method": "email", "last_password_changed": _d(-15), "change_interval_days": 60},
        {"name": "GitHub", "login_url": "https://github.com", "username": "dev@dotindot.in", "plan": "Team",
         "renewal_date": _d(80), "cost": 15000, "owner_id": "user-dev", "branch_id": "seed-branch-01",
         "twofa_enabled": True, "twofa_method": "app", "last_password_changed": _d(-40), "change_interval_days": 90},
        {"name": "Meta Business Suite", "login_url": "https://business.facebook.com", "username": "ads@dotindot.in", "plan": "Free",
         "renewal_date": None, "cost": 0, "owner_id": "user-ads", "branch_id": "seed-branch-02",
         "twofa_enabled": True, "twofa_method": "sms", "last_password_changed": _d(-85), "change_interval_days": 90},
        {"name": "Zoho Books", "login_url": "https://books.zoho.in", "username": "finance@dotindot.in", "plan": "Premium",
         "renewal_date": _d(20), "cost": 18000, "owner_id": "user-finance", "branch_id": "seed-branch-01",
         "twofa_enabled": False, "twofa_method": None, "last_password_changed": _d(-10), "change_interval_days": 30},
    ]
    for i, s in enumerate(seed, 1):
        sid = f"pw-seed-{i:02d}"
        if await db.password_entries.find_one({"id": sid}):
            continue
        doc = {**s, "id": sid, "currency": "INR", "notes": "Seeded from subscription stack",
               "subscription_id": None, "password_encrypted": encrypt_secret(f"Demo#{sid}!2026"),
               "created_at": datetime.now(timezone.utc).isoformat(), "created_by": "seed"}
        await db.password_entries.insert_one(doc)
