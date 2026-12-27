"""Workspace Data Manager — super_admin ONLY power tool.

Browse any collection, edit any record, HARD delete (true DB removal, unlike the
tombstone user-delete in User Management). Dependent records are detected and either
cascade-handled (delete / unset / pull) or the delete is refused with a 409 + counts.
Every action is written to activity_logs.
"""
import re
import uuid
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Body, Query
from pymongo.errors import DocumentTooLarge, WriteError
from database import db
from plain import words
from auth import get_current_user, log_activity

router = APIRouter()

SAFE_PROJECTION = {"_id": 0, "password_hash": 0}

COLLECTIONS = {
    "clients": {"label": "Clients", "search": ["name", "company"]},
    "projects": {"label": "Projects", "search": ["name"]},
    "leads": {"label": "Leads", "search": ["name", "company"]},
    "quotes": {"label": "Quotes", "search": ["number", "title"]},
    "transactions": {"label": "Ledger Transactions", "search": ["description", "category"]},
    "expenses": {"label": "Expenses", "search": ["description", "category"]},
    "subscriptions": {"label": "Subscriptions", "search": ["name"]},
    "budgets": {"label": "Budgets", "search": ["category", "period"]},
    "campaigns": {"label": "Marketing Campaigns", "search": ["name"]},
    "ad_campaigns": {"label": "Ad Campaigns", "search": ["name", "platform"]},
    "social_posts": {"label": "Social Posts", "search": ["caption", "platform"]},
    "influencers": {"label": "Influencers", "search": ["name", "handle"]},
    "assets": {"label": "Assets", "search": ["name", "code"]},
    "infra_items": {"label": "Domains & hosting", "search": ["name", "provider_name", "ip"]},
    "partnerships": {"label": "Partnerships", "search": ["name"]},
    "branches": {"label": "Branches", "search": ["name", "city"]},
    "users": {"label": "Users", "search": ["name", "email"]},
    "activity_logs": {"label": "Activity Logs", "search": ["action", "user_name"]},
    "training_courses": {"label": "Training Courses", "search": ["title"]},
    "training_assignments": {"label": "Training Assignments", "search": []},
    "targets": {"label": "Sales Targets", "search": ["period"]},
    "lead_activities": {"label": "Lead Activities", "search": ["note"]},
    "password_entries": {"label": "Password Entries", "search": ["name", "username"]},
    "ai_agents": {"label": "AI Agents", "search": ["name", "platform"]},
    "ai_agent_usage": {"label": "AI Agent Usage", "search": ["task", "user_name"]},
    "org_nodes": {"label": "Org Structure", "search": ["title"]},
    "api_accounts": {"label": "API Accounts", "search": ["name", "provider"]},
    "api_credit_txns": {"label": "API Credit Entries", "search": ["note", "kind"]},
    "daily_reports": {"label": "Daily Reports & Attendance", "search": ["user_name", "date"]},
    "portal_users": {"label": "Client Portal Logins", "search": ["name", "email"]},
    "portal_chats": {"label": "Client Assistant Conversations", "search": ["user_name", "title"]},
    "holidays": {"label": "Holidays", "search": ["name", "date"]},
    "timesheets": {"label": "Timesheets", "search": ["user_name", "week_start"]},
    # v3.0
    "client_leads": {"label": "Client Leads", "search": ["name", "phone", "email"]},
    "tickets": {"label": "Support Tickets", "search": ["number", "subject"]},
    "hr_onboarding": {"label": "Onboarding", "search": ["user_name"]},
    "hr_offboarding": {"label": "Offboarding", "search": ["user_name"]},
    "hr_kt": {"label": "Knowledge Transfer", "search": ["topic", "from_name"]},
    "hr_skill_plans": {"label": "Skill Development Plans", "search": ["skill", "user_name"]},
    "salary_structures": {"label": "Salary Structures", "search": ["user_name"]},
    "payroll_runs": {"label": "Payroll Runs", "search": ["month"]},
    "payslips": {"label": "Payslips", "search": ["user_name", "month"]},
    "pay_items": {"label": "Incentives, Bonus & Commission", "search": ["user_name", "title"]},
    "incentive_plans": {"label": "Incentive Plans", "search": ["name"]},
    "loans": {"label": "Loans", "search": ["name", "counterparty"]},
    "investors": {"label": "Investors", "search": ["name", "email"]},
    "investments": {"label": "Investments", "search": ["note", "instrument"]},
    "investor_returns": {"label": "Investor Returns", "search": ["note", "kind"]},
    "investor_updates": {"label": "Investor Updates", "search": ["title"]},
    "investor_users": {"label": "Investor Logins", "search": ["name", "email"]},
    # v3.1
    "growth_accounts": {"label": "Digital Growth Accounts", "search": ["handle", "owner_name", "platform"]},
    "growth_months": {"label": "Digital Growth Numbers", "search": ["month", "platform"]},
    # v3.2
    "billing_docs": {"label": "Quotations & Invoices", "search": ["number", "client_name", "title"]},
    "billing_terms": {"label": "Billing Terms Library", "search": ["title", "category"]},
    "plans": {"label": "Maintenance Plans", "search": ["name"]},
    "project_extras": {"label": "Extra Work", "search": ["title"]},
    "welcome_forms": {"label": "Welcome Forms", "search": ["name", "done_by"]},
    "wa_chats": {"label": "WhatsApp Chats", "search": ["name", "phone"]},
    "wa_messages": {"label": "WhatsApp Messages", "search": ["text"]},
    "lead_pages": {"label": "Ad Leads: Pages", "search": ["name"]},
    "ad_leads_in": {"label": "Ad Leads: What Came In", "search": ["name", "form", "ad"]},
    "site_clients": {"label": "Website: Clients", "search": ["name", "industry"]},
    "site_testimonials": {"label": "Website: Testimonials", "search": ["name", "company", "quote"]},
    "site_team": {"label": "Website: Team", "search": ["name", "role"]},
    "site_cases": {"label": "Website: Case studies", "search": ["client", "title"]},
    "site_locations": {"label": "Website: Offices", "search": ["name", "city", "address"]},
    "site_certs": {"label": "Website: Certifications", "search": ["name"]},
    "site_insights": {"label": "Website: Articles", "search": ["title", "slug", "summary"]},
    "chat_sessions": {"label": "Website: Chat conversations", "search": ["page", "lead.name", "lead.email"]},
    "job_posts": {"label": "Hiring: Job posts", "search": ["title", "department", "location"]},
    "job_applications": {"label": "Hiring: Applications", "search": ["name", "email", "job_title"]},
}

# Collections that hold platform internals — never listed or wiped.
HIDDEN_COLLECTIONS = {"migrations", "deleted_records"}


async def known_collection(coll: str) -> dict:
    """Spec for a collection — the curated ones above, or (v3.0) any other collection that exists in the database,
    so a super admin can reach every piece of data."""
    if coll in COLLECTIONS:
        return COLLECTIONS[coll]
    if coll in HIDDEN_COLLECTIONS or coll.startswith("system."):
        raise HTTPException(status_code=404, detail="Unknown collection")
    if coll in await db.list_collection_names():
        return {"label": words(coll), "search": [], "extra": True}
    raise HTTPException(status_code=404, detail="Unknown collection")

# child collection, foreign-key field, cascade mode: delete | unset | pull(array) | pull_last (pull; a record left with none goes too, because
# none would mean "everywhere") | release (pay items: they wait for the next payroll again). "list.key" is the key inside a list of objects.
DEPS = {
    "clients": [("projects", "client_id", "delete"), ("transactions", "client_id", "unset"), ("portal_users", "client_id", "delete"),
                ("api_credit_txns", "client_id", "unset"),
                ("ad_campaigns", "client_id", "delete"), ("social_posts", "client_id", "unset"),
                ("quotes", "client_id", "unset")],
    "projects": [("transactions", "project_id", "unset"), ("expenses", "project_id", "unset"), ("api_credit_txns", "project_id", "unset")],
    "leads": [("quotes", "lead_id", "unset"), ("lead_activities", "lead_id", "delete")],
    "password_entries": [("password_view_requests", "entry_id", "delete")],
    "branches": [("clients", "branch_id", "unset"), ("leads", "branch_id", "unset"), ("users", "branch_id", "unset"), ("projects", "branch_id", "unset"),
                 ("org_nodes", "branch_id", "unset"), ("holidays", "branch_ids", "pull_last"), ("targets", "branch_id", "delete"),
                 ("users", "assigned_branches", "pull"), ("users", "branch_assignments.branch_id", "pull"),
                 *((c, "branch_id", "unset") for c in ("transactions", "assets", "ad_campaigns", "social_posts", "password_entries", "job_posts", "job_applications"))],
    "users": [("projects", "team_member_ids", "pull"), ("training_assignments", "user_id", "delete"),
              ("leads", "owner_id", "unset"), ("assets", "assigned_to", "unset"), ("password_entries", "owner_id", "unset"),
              ("clients", "account_manager_id", "unset"), ("branches", "manager_id", "unset"), ("targets", "user_id", "delete"),
              ("ai_agents", "assignee_ids", "pull"), ("ai_agents", "owner_id", "unset"), ("org_nodes", "person_ids", "pull"),
              ("daily_reports", "user_id", "delete"), ("api_accounts", "owner_id", "unset"), ("timesheets", "user_id", "delete")],
    "campaigns": [("transactions", "campaign_id", "unset")],
    "job_posts": [("job_applications", "job_id", "unset")],
    "subscriptions": [("transactions", "subscription_id", "unset")],
    "ad_campaigns": [("transactions", "campaign_id", "unset")],
    "training_courses": [("training_assignments", "course_id", "delete")],
    "ai_agents": [("ai_agent_usage", "agent_id", "delete"), ("api_credit_txns", "agent_id", "unset"), ("api_accounts", "agent_ids", "pull")],
    "api_accounts": [("api_credit_txns", "account_id", "delete")],
    "org_nodes": [("org_nodes", "parent_id", "unset")],
    "investors": [("investments", "investor_id", "delete"), ("investor_returns", "investor_id", "delete"), ("investor_users", "investor_id", "delete")],
    "payroll_runs": [("payslips", "run_id", "delete"), ("pay_items", "run_id", "release"), ("loans", "payments.run_id", "pull")],
    "expenses": [("transactions", "expense_id", "delete")],
    "incentive_plans": [("pay_items", "plan_id", "unset")],
}
# v3.0: people-linked HR / payroll records go with the person; client-linked leads & tickets go with the client.
DEPS["users"] += [("salary_structures", "user_id", "delete"), ("payslips", "user_id", "delete"), ("pay_items", "user_id", "delete"),
                  ("hr_onboarding", "user_id", "delete"), ("hr_offboarding", "user_id", "delete"), ("hr_skill_plans", "user_id", "delete"),
                  ("tickets", "assignee_id", "unset"), ("tutorial_progress", "user_id", "delete")]
DEPS["clients"] += [("client_leads", "client_id", "delete"), ("tickets", "client_id", "delete")]
# v3.1: a client's growth accounts and their monthly numbers go with the client; numbers go with their account.
DEPS["clients"] += [("growth_accounts", "client_id", "delete"), ("growth_months", "client_id", "delete")]
DEPS["growth_accounts"] = [("growth_months", "account_id", "delete")]
# v3.2: a client's quotations and invoices are kept (statutory records) but unlinked when the client goes
DEPS["clients"] += [("billing_docs", "client_id", "unset")]
# v4.7: conversations with the assistant go with the client and with the login they were held in
DEPS["clients"] += [("portal_chats", "client_id", "delete")]
DEPS["portal_users"] = [("portal_chats", "user_id", "delete")]
# v4.8: a client's plans go with the client (their bills are kept); without its plan a project's repeating fee is its own again
DEPS["clients"] += [("plans", "client_id", "delete"), ("project_extras", "client_id", "delete"), ("welcome_forms", "client_id", "delete"), ("password_entries", "client_id", "unset")]
DEPS["projects"] += [("plans", "project_id", "unset"), ("project_extras", "project_id", "delete")]
# the chat of somebody who works for two of our clients stays with the other one
DEPS["clients"] += [("wa_chats", "client_id", "unset")]
DEPS["lead_pages"] = [("ad_leads_in", "page", "delete")]
DEPS["wa_chats"] = [("wa_messages", "chat_id", "delete")]
DEPS["plans"] = [("projects", "plan_id", "unset"), ("billing_docs", "plan_id", "unset")]
# v4.6: a domain, plan or server goes with its alerts and keys; readings are tidied by the daily job
DEPS["infra_items"] = [("infra_alerts", "item_id", "delete"), ("infra_keys", "item_id", "delete"), ("infra_items", "runs_on", "unset")]
DEPS["clients"] += [("infra_items", "client_id", "unset")]
DEPS["branches"] += [("infra_items", "branch_id", "unset")]
DEPS["users"] += [("infra_items", "responsible_id", "unset")]
DEPS["password_entries"] += [("infra_items", "password_id", "unset")]
DEPS["subscriptions"] += [("infra_items", "subscription_id", "unset"), ("password_entries", "subscription_id", "unset")]
# v4.11: an LLM account goes with its key and what was read with it. The app's own count of a client's AI use stays: it is ours, too
DEPS["api_accounts"] += [("api_account_keys", "account_id", "delete"), ("api_sources", "account_id", "delete"), ("api_reports", "account_id", "delete"), ("api_balance_days", "account_id", "delete"),
                         ("ai_usage_days", "account_id", "unset")]
DEPS["clients"] += [("api_sources", "client_id", "unset"), ("ai_client_limits", "client_id", "delete")]
DEPS["projects"] += [("api_sources", "project_id", "unset")]


# These wrote their own entry in the ledger and keep its id: the entry goes, and comes back, with them
LEDGER_ENTRY = {"payroll_runs": "ledger_txn_id", "api_credit_txns": "ledger_tx_id"}


async def require_super_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Workspace data manager is restricted to super admins")
    return user


async def _spec(coll: str):
    return await known_collection(coll)


async def _links(coll: str, rid: str) -> list:
    """Everything tied to a record: (collection, field, what happens to it, the value it holds)."""
    out = [(child, field, mode, rid) for child, field, mode in DEPS.get(coll, [])]
    if coll in LEDGER_ENTRY:
        entry = (await db[coll].find_one({"id": rid}, {"_id": 0, LEDGER_ENTRY[coll]: 1}) or {}).get(LEDGER_ENTRY[coll])
        if entry:
            out.append(("transactions", "id", "delete", entry))
    return out


async def _dependents(coll: str, rid: str):
    """What is linked to a record: {collection: how many records and what happens to them}."""
    links = {}
    for child, field, mode, value in await _links(coll, rid):
        links.setdefault(child, []).append((field, mode, value))
    out = {}
    for child, fields in links.items():
        n = await db[child].count_documents({"$or": [{f: v} for f, _, v in fields]})
        if n:
            out[child] = {"count": n, "mode": fields[0][1]}
    return out


async def _collect_cascade_ops(coll: str, rid: str):
    """Snapshot-friendly cascade plan: what will be deleted / unset / pulled / released."""
    ops = []
    for child, field, mode, value in await _links(coll, rid):
        if mode in ("delete", "release"):
            docs = await db[child].find({field: value}, {"_id": 0}).to_list(200000)
            if docs:
                ops.append({"type": mode, "coll": child, "docs": docs})
            continue
        q = {field: value}
        if mode == "pull_last":
            docs = await db[child].find({field: [value]}, {"_id": 0}).to_list(200000)
            if docs:
                ops.append({"type": "delete", "coll": child, "docs": docs})
            q, mode = {"$and": [{field: value}, {"id": {"$nin": [d["id"] for d in docs]}}]}, "pull"
        arr, _, key = field.partition(".")
        rows = await db[child].find(q, {"_id": 0, "id": 1, **({arr: 1} if key else {})}).to_list(200000)
        if rows:
            op = {"type": mode, "coll": child, "field": field, "ids": [d["id"] for d in rows], "value": value}
            if key:                                            # the whole object is kept, to put it back as it was
                op["items"] = [{"id": d["id"], "item": x} for d in rows for x in d.get(arr) or [] if isinstance(x, dict) and x.get(key) == value]
            ops.append(op)
    return ops


async def _apply_cascade(ops):
    for op in ops:
        if op["type"] == "delete":
            await db[op["coll"]].delete_many({"id": {"$in": [d["id"] for d in op["docs"]]}})
        elif op["type"] == "unset":
            await db[op["coll"]].update_many({"id": {"$in": op["ids"]}}, {"$set": {op["field"]: None}})
        elif op["type"] == "release":
            await db[op["coll"]].update_many({"id": {"$in": [d["id"] for d in op["docs"]]}}, {"$set": {"run_id": None, "status": "approved", "paid_on": None}})
        elif op["type"] == "pull":
            arr, _, key = op["field"].partition(".")
            await db[op["coll"]].update_many({"id": {"$in": op["ids"]}}, {"$pull": {arr: {key: op["value"]} if key else op["value"]}})


async def _undo_cascade(ops):
    for op in ops or []:
        if op["type"] == "delete":
            for d in op["docs"]:
                if not await db[op["coll"]].find_one({"id": d["id"]}):
                    await db[op["coll"]].insert_one(dict(d))
        elif op["type"] == "unset":
            await db[op["coll"]].update_many({"id": {"$in": op["ids"]}, op["field"]: {"$in": [None, ""]}}, {"$set": {op["field"]: op["value"]}})  # unless someone else took over
        elif op["type"] == "release":
            for d in op["docs"]:                               # unless another payroll has taken it meanwhile
                await db[op["coll"]].update_one({"id": d["id"], "run_id": None}, {"$set": {k: d.get(k) for k in ("run_id", "status", "paid_on")}})
        elif op.get("items"):
            arr, _, key = op["field"].partition(".")
            for i in op["items"]:                              # unless they were given it again meanwhile
                await db[op["coll"]].update_one({"id": i["id"], op["field"]: {"$ne": op["value"]}}, {"$push": {arr: i["item"]}})
        elif op["type"] == "pull":
            await db[op["coll"]].update_many({"id": {"$in": op["ids"]}}, {"$addToSet": {op["field"]: op["value"]}})


async def _after(coll: str, ops) -> None:
    """A record was deleted or put back: what is worked out from it follows."""
    if coll in ("branches", "users"):                         # who is CEO of which location
        from locations_util import sync_ceo_of
        await sync_ceo_of()
    loans = {i for op in ops or [] if op["coll"] == "loans" for i in op.get("ids") or []}
    if loans:
        from routes_loans import sync_closed
        for lid in loans:
            await sync_closed(lid)


async def _guard_location_delete(*gone):
    """Someone whose access is only these locations would be left with none, and none means every location."""
    from permissions import branch_scope
    gone = list(gone)
    people = await db.users.find({"role": {"$ne": "super_admin"}, "deleted": {"$ne": True}, "$or": [{"branch_assignments.branch_id": {"$in": gone}}, {"assigned_branches": {"$in": gone}}]},
                                 {"_id": 0, "name": 1, "role": 1, "branch_assignments": 1, "assigned_branches": 1}).sort("name", 1).to_list(5000)
    left = {b["id"] for b in await db.branches.find({"id": {"$nin": gone}}, {"_id": 0, "id": 1}).to_list(500)}
    only = [u.get("name") or "Someone" for u in people if not set(branch_scope(u) or []) & left]
    if only:
        who = only[0] if len(only) == 1 else f"{only[0]} and {len(only) - 1} other{'s' if len(only) > 2 else ''}"
        raise HTTPException(status_code=400, detail=f"{who} can only see this location. Give them another one in Access control first, or make the location inactive instead of deleting it.")


def label_of(doc: dict) -> str:
    """What to call a record that may have no name: "facebook 2026-12-24T11:00", "2026-12 marketing"."""
    return next((str(doc[k]) for k in ("name", "title", "number", "description", "subject", "user_name", "email", "action") if doc.get(k)), "") \
        or " ".join(str(doc[k])[:16] for k in ("platform", "scheduled_at", "period", "month", "date", "category") if doc.get(k)) or doc["id"]


async def _snapshot(coll: str, doc: dict, ops, user: dict) -> str:
    """Store a 24h-recoverable snapshot (main doc + full cascade plan)."""
    label = label_of(doc)
    now = datetime.now(timezone.utc)
    snap = {"id": str(uuid.uuid4()), "coll": coll, "record_id": doc["id"], "label": label,
            "doc": {k: v for k, v in doc.items() if k != "_id"},
            "cascade_ops": ops,
            "deleted_at": now.isoformat(), "deleted_by": user.get("name", ""),
            "expires_at": (now + timedelta(hours=24)).isoformat()}
    try:
        await db.deleted_records.insert_one(dict(snap))
    except (DocumentTooLarge, WriteError):
        raise HTTPException(status_code=413, detail=f"{label} has too much linked to it to keep in Recently deleted. A super admin can delete it forever instead, or delete the linked records first.")
    return snap["id"]


async def _guard_user_delete(actor: dict, rid: str):
    if rid == actor["id"]:
        raise HTTPException(status_code=400, detail="You cannot hard-delete your own account")
    target = await db.users.find_one({"id": rid})
    if target and target.get("role") == "super_admin":
        others = await db.users.count_documents(
            {"role": "super_admin", "id": {"$ne": rid}, "deleted": {"$ne": True}})
        if others == 0:
            raise HTTPException(status_code=400, detail="Cannot delete the last remaining super admin")


@router.get("/workspace/collections")
async def list_collections(user: dict = Depends(require_super_admin)):
    out = []
    for key, spec in COLLECTIONS.items():
        out.append({"key": key, "label": spec["label"], "count": await db[key].count_documents({})})
    for key in sorted(await db.list_collection_names()):
        if key in COLLECTIONS or key in HIDDEN_COLLECTIONS or key.startswith("system."):
            continue
        out.append({"key": key, "label": words(key), "count": await db[key].count_documents({}), "extra": True})
    return out


@router.get("/workspace/recycle-bin")
async def recycle_bin(user: dict = Depends(require_super_admin)):
    """Snapshots recoverable within 24h of deletion."""
    now = datetime.now(timezone.utc).isoformat()
    rows = await db.deleted_records.find({"expires_at": {"$gt": now}}, {"_id": 0}).sort("deleted_at", -1).to_list(200)
    return [{
        "id": r["id"], "coll": r["coll"], "record_id": r["record_id"], "label": r["label"],
        "deleted_at": r["deleted_at"], "deleted_by": r["deleted_by"], "expires_at": r["expires_at"],
        "cascaded": sum(len(o.get("docs") or o.get("ids") or []) for o in (r.get("cascade_ops") or [])),
    } for r in rows]


@router.post("/workspace/recycle-bin/{snap_id}/restore")
async def restore_snapshot(snap_id: str, user: dict = Depends(require_super_admin)):
    snap = await db.deleted_records.find_one({"id": snap_id})
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot not found (may have expired)")
    if snap["expires_at"] <= datetime.now(timezone.utc).isoformat():
        raise HTTPException(status_code=410, detail="Snapshot expired — deletion is now permanent")
    if await db[snap["coll"]].find_one({"id": snap["record_id"]}):
        raise HTTPException(status_code=409, detail="A record with this id already exists")
    await db[snap["coll"]].insert_one(dict(snap["doc"]))
    await _undo_cascade(snap.get("cascade_ops"))
    await _after(snap["coll"], snap.get("cascade_ops"))
    if snap["coll"] == "billing_docs":
        from settling import put_back
        await put_back(snap["doc"])
    await db.deleted_records.delete_one({"id": snap_id})
    await log_activity(user, "workspace_restored", snap["coll"], snap["record_id"], snap["label"])
    if snap["coll"].startswith("site_") or snap["coll"] == "job_posts":  # website content: put it back on the live site too
        from routes_website import publish
        await publish(user)
    return {"ok": True, "restored": snap["label"]}


@router.delete("/workspace/recycle-bin/{snap_id}")
async def purge_snapshot(snap_id: str, user: dict = Depends(require_super_admin)):
    """Delete a recycle-bin snapshot now (the record can no longer be restored)."""
    snap = await db.deleted_records.find_one({"id": snap_id}, {"_id": 0, "label": 1, "coll": 1, "record_id": 1})
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot not found (may have expired)")
    await db.deleted_records.delete_one({"id": snap_id})
    await log_activity(user, "recycle_bin_purged", snap["coll"], snap["record_id"], snap["label"])
    return {"ok": True}


@router.delete("/workspace/recycle-bin")
async def empty_recycle_bin(user: dict = Depends(require_super_admin)):
    res = await db.deleted_records.delete_many({})
    await log_activity(user, "recycle_bin_emptied", "deleted_records", None, f"{res.deleted_count} snapshots")
    return {"ok": True, "deleted_count": res.deleted_count}


@router.get("/workspace/{coll}")
async def list_records(coll: str, search: Optional[str] = None,
                       page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: dict = Depends(require_super_admin)):
    spec = await _spec(coll)
    q = {}
    if search and spec["search"]:
        q["$or"] = [{f: {"$regex": re.escape(search), "$options": "i"}} for f in spec["search"]]
    total = await db[coll].count_documents(q)
    sort_field = "timestamp" if coll == "activity_logs" else "id"
    items = await db[coll].find(q, SAFE_PROJECTION).sort(sort_field, -1).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/workspace/{coll}/{rid}")
async def get_record(coll: str, rid: str, user: dict = Depends(require_super_admin)):
    await _spec(coll)
    doc = await db[coll].find_one({"id": rid}, SAFE_PROJECTION)
    if not doc:
        raise HTTPException(status_code=404, detail="Record not found")
    return doc


@router.put("/workspace/{coll}/{rid}")
async def edit_record(coll: str, rid: str, body: dict = Body(...), user: dict = Depends(require_super_admin)):
    await _spec(coll)
    existing = await db[coll].find_one({"id": rid})
    if not existing:
        raise HTTPException(status_code=404, detail="Record not found")
    updates = {k: v for k, v in (body or {}).items() if k not in ("_id", "id", "password_hash")}
    if not updates:
        raise HTTPException(status_code=400, detail="No editable fields provided")
    if coll == "users":
        from routes_users import guard_always_active, guard_last_super_admin
        guard_always_active(existing, updates)
        if "role" in updates:
            await guard_last_super_admin(existing, updates["role"])
        if updates.get("is_active") is False and rid == user["id"]:
            raise HTTPException(status_code=400, detail="You can't deactivate your own login")
    await db[coll].update_one({"id": rid}, {"$set": updates})
    label = existing.get("name") or existing.get("title") or existing.get("number") or rid
    await log_activity(user, "workspace_edited", coll, rid, f"{label} ({len(updates)} fields)")
    return await db[coll].find_one({"id": rid}, SAFE_PROJECTION)


@router.get("/workspace/{coll}/{rid}/dependents")
async def get_dependents(coll: str, rid: str, user: dict = Depends(require_super_admin)):
    """Pre-delete check: dependent record counts for this record."""
    await _spec(coll)
    if not await db[coll].find_one({"id": rid}):
        raise HTTPException(status_code=404, detail="Record not found")
    deps = await _dependents(coll, rid)
    return {"dependents": {k: v["count"] for k, v in deps.items()}}


@router.delete("/workspace/{coll}/{rid}")
async def delete_record(coll: str, rid: str, cascade: bool = False, permanent: bool = False, user: dict = Depends(require_super_admin)):
    await _spec(coll)
    existing = await db[coll].find_one({"id": rid})
    if not existing:
        raise HTTPException(status_code=404, detail="Record not found")
    if coll == "users":
        await _guard_user_delete(user, rid)
    if coll == "branches":
        await _guard_location_delete(rid)
    deps = await _dependents(coll, rid)
    if deps and not cascade:
        raise HTTPException(status_code=409, detail={
            "message": "Record has dependent records",
            "dependents": {k: v["count"] for k, v in deps.items()},
        })
    from routes_records import hard_delete
    return await hard_delete(coll, existing, user, action="workspace_deleted", permanent=permanent)


class BulkDeleteBody(BaseModel):
    ids: List[str]
    cascade: bool = False
    permanent: bool = False


@router.post("/workspace/{coll}/bulk-delete")
async def bulk_delete(coll: str, body: BulkDeleteBody, user: dict = Depends(require_super_admin)):
    await _spec(coll)
    from routes_records import hard_delete
    deleted, skipped = 0, []
    for rid in body.ids[:200]:
        existing = await db[coll].find_one({"id": rid})
        if not existing:
            skipped.append({"id": rid, "reason": "not found"})
            continue
        deps = await _dependents(coll, rid)
        if deps and not body.cascade:
            skipped.append({"id": rid, "reason": f"has dependents: {', '.join(deps.keys())}"})
            continue
        try:
            await hard_delete(coll, existing, user, action="workspace_deleted", permanent=body.permanent)
            deleted += 1
        except HTTPException as e:
            skipped.append({"id": rid, "reason": e.detail})
    await log_activity(user, "workspace_bulk_deleted", coll, None,
                       f"{deleted} records {'deleted forever' if body.permanent else 'deleted (recoverable 24h)'}, {len(skipped)} skipped")
    return {"deleted": deleted, "skipped": skipped, "permanent": body.permanent}


class WipeBody(BaseModel):
    confirm: str


@router.post("/workspace/{coll}/wipe")
async def wipe_collection(coll: str, body: WipeBody, user: dict = Depends(require_super_admin)):
    """v3.0: delete EVERY record in a module, forever (no recycle bin). Linked records are cascaded the same way
    single deletes are (deleted / unlinked). Users: super admins and your own account are always kept."""
    spec = await _spec(coll)
    if body.confirm != "DELETE ALL":
        raise HTTPException(status_code=400, detail="Type DELETE ALL to confirm")
    q = {}
    if coll == "users":
        q = {"role": {"$ne": "super_admin"}, "id": {"$ne": user["id"]}}
    ids = [d["id"] for d in await db[coll].find(q, {"_id": 0, "id": 1}).to_list(200000) if d.get("id")]
    if coll == "branches" and ids:
        await _guard_location_delete(*ids)
    if coll == "infra_items":
        from infra_core import clear_bell
        await clear_bell(*await db.infra_alerts.find({"status": {"$ne": "resolved"}}, {"_id": 0}).to_list(20000))
    if coll in LEDGER_ENTRY:
        entries = [e for e in await db[coll].distinct(LEDGER_ENTRY[coll]) if e]
        await db.transactions.delete_many({"id": {"$in": entries}})
    for child, field, mode in DEPS.get(coll, []):
        if not ids:
            break
        arr, _, key = field.partition(".")
        if mode == "delete":
            await db[child].delete_many({field: {"$in": ids}})
        elif mode == "unset":
            await db[child].update_many({field: {"$in": ids}}, {"$set": {field: None}})
        elif mode == "release":
            await db[child].update_many({field: {"$in": ids}}, {"$set": {"run_id": None, "status": "approved", "paid_on": None}})
        else:
            if mode == "pull_last":
                nothing_else = [d["id"] for d in await db[child].find({field: {"$in": ids}}, {"_id": 0, "id": 1, field: 1}).to_list(20000) if not set(d[field]) - set(ids)]
                await db[child].delete_many({"id": {"$in": nothing_else}})
            await db[child].update_many({field: {"$in": ids}}, {"$pull": {arr: {key: {"$in": ids}} if key else {"$in": ids}}})
    res = await db[coll].delete_many(q)
    await _after(coll, None)
    await log_activity(user, "workspace_wiped", coll, None, f"All {spec['label']} deleted forever ({res.deleted_count} records)")
    return {"ok": True, "deleted": res.deleted_count}
