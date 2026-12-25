"""Module-level permanent delete (single + bulk) for every data type.
super_admin always; other roles need the per-module `<module>.delete` key. Cascades automatically,
snapshots into the 24h recycle bin and writes an audit entry. Activity-log purge writes a meta entry."""
from typing import List
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from database import db
from auth import get_current_user, log_activity
from clock import ist_span
from permissions import check_branch_write, has_permission, may, scoped_client_ids
from revenue import to_date
from scope import outside, place_of
from routes_workspace import (label_of, _after, _dependents, _collect_cascade_ops, _apply_cascade, _snapshot,
                              _guard_location_delete, _guard_user_delete, known_collection)

router = APIRouter()

# collection -> permission key required for non-super_admin deletes
DELETE_KEYS = {
    "clients": "clients.delete", "projects": "projects.delete",
    "leads": "sales.delete", "quotes": "sales.delete", "targets": "sales.delete", "lead_activities": "sales.delete",
    "transactions": "finance.delete", "expenses": "finance.delete", "subscriptions": "finance.delete",
    "budgets": "finance.delete", "campaigns": "finance.delete",
    "ad_campaigns": "ads.delete", "social_posts": "social.delete", "influencers": "influencers.delete",
    "assets": "assets.delete", "infra_items": "infra.delete", "partnerships": "partnerships.delete", "branches": "locations.delete",
    "training_courses": "training.delete", "training_assignments": "training.delete",
    "password_entries": "password_manager.delete", "activity_logs": "logs.delete",
    "users": "__super_admin__",
    "ai_agents": "ai_agents.delete", "ai_agent_usage": "ai_agents.delete",
    "org_nodes": "org_structure.delete",
    "api_accounts": "finance.delete", "api_credit_txns": "finance.delete",
    "daily_reports": "daily_reports.delete",
    "timesheets": "daily_reports.delete", "holidays": "holidays.manage",
    "portal_users": "clients.delete", "portal_chats": "clients.delete",
    # v3.0
    "client_leads": "sales.delete", "tickets": "support.delete",
    "hr_onboarding": "hr.delete", "hr_offboarding": "hr.delete", "hr_kt": "hr.delete", "hr_skill_plans": "hr.delete",
    "salary_structures": "payroll.delete", "payroll_runs": "payroll.delete", "payslips": "payroll.delete",
    "pay_items": "payroll.delete", "incentive_plans": "payroll.delete",
    "loans": "finance.delete",
    "investors": "investors.delete", "investments": "investors.delete", "investor_returns": "investors.delete",
    "investor_updates": "investors.delete", "investor_users": "investors.delete",
    # v3.1
    "growth_accounts": "growth.delete", "growth_months": "growth.delete",
    # v3.2
    "billing_docs": "billing.delete", "billing_terms": "billing.manage", "plans": "billing.delete", "project_extras": "projects.delete", "welcome_forms": "clients.delete", "wa_chats": "clients.delete",
    # v3.3
    "site_clients": "website.delete", "site_testimonials": "website.delete", "site_team": "website.delete", "site_cases": "website.delete",
    "site_locations": "website.delete", "site_certs": "website.delete", "site_insights": "website.delete",
    # v3.4
    "job_posts": "hiring.delete", "job_applications": "hiring.delete",
}

# Line items stored inside a parent record that can be removed one by one: collection -> {array field: module delete key}
SUB_ITEMS = {
    "clients": {"contacts": "clients.delete", "contracts": "clients.delete", "credentials": "clients.delete"},
    "projects": {"milestones": "projects.delete", "deliverables": "projects.delete"},
    "assets": {"maintenance_log": "assets.delete", "assignment_history": "assets.delete"},
    "ad_campaigns": {"metrics_history": "ads.delete"},
    "influencers": {"collaborations": "influencers.delete"},
    "partnerships": {"benefits": "partnerships.delete"},
    "ai_agents": {"prompts": "ai_agents.delete"},
    "daily_reports": {"tasks": "daily_reports.delete"},
    "loans": {"payments": "finance.delete"},
    "tickets": {"messages": "support.delete"},
    "hr_onboarding": {"tasks": "hr.delete"}, "hr_offboarding": {"tasks": "hr.delete"}, "hr_kt": {"sessions": "hr.delete"},
}


async def _require(user: dict, coll: str):
    await known_collection(coll)
    key = DELETE_KEYS.get(coll, "__super_admin__")  # anything not mapped: super admin only
    if not has_permission(user, key):
        raise HTTPException(status_code=403, detail=f"You don't have delete permission for this module ({key})")


# v3.1: records that belong to a client are only deletable by people who can see that client (branch scope).
CLIENT_OWNED = {"growth_accounts": "owner", "growth_months": "owner", "billing_docs": "client_id"}


OWN = {"clients": "created_by", "projects": "created_by", "leads": "owner_id"}      # a location's Staff change and delete only what is theirs


async def _check_scope(user: dict, coll: str, existing: dict):
    if await outside(coll, existing, user):
        raise HTTPException(status_code=403, detail="This belongs to a location outside your access")
    if coll in OWN:
        check_branch_write(user, await place_of(coll, existing), existing.get(OWN[coll]))
    if coll == "infra_items":
        from infra_core import can_see
        if not await can_see(user, existing):
            raise HTTPException(status_code=403, detail="This belongs to a location outside your access")
        return
    field = CLIENT_OWNED.get(coll)
    if not field:
        return
    owner = existing.get(field)
    if not owner or owner == "internal":
        return
    scope = await scoped_client_ids(user)
    if scope is not None and owner not in scope:
        raise HTTPException(status_code=403, detail="This record belongs to a client outside your locations")


def _check_permanent(user: dict, permanent: bool):
    if permanent and user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can delete forever (skipping the recycle bin)")


async def hard_delete(coll: str, existing: dict, user: dict, action: str = "record_deleted", permanent: bool = False) -> dict:
    """Snapshot → cascade → delete → audit. Shared by module endpoints and user deletion.
    v3.0: permanent=True (super admin only) skips the recycle-bin snapshot — the record is gone for good."""
    _check_permanent(user, permanent)
    if coll == "users":
        await _guard_user_delete(user, existing["id"])
    if coll == "branches":
        await _guard_location_delete(existing["id"])
    if coll == "infra_items":                                    # nobody needs to hear about it any more
        from infra_core import clear_bell
        await clear_bell(*await db.infra_alerts.find({"item_id": existing["id"], "status": {"$ne": "resolved"}}, {"_id": 0}).to_list(50))
    ops = await _collect_cascade_ops(coll, existing["id"])
    if not permanent:
        await _snapshot(coll, existing, ops, user)
    if ops:
        await _apply_cascade(ops)
    await db[coll].delete_one({"id": existing["id"]})
    await _after(coll, ops)
    if coll == "billing_docs":
        from routes_payments import close_link
        from settling import let_go
        await close_link(existing)
        await let_go(existing, "deleted")
    tail = " — deleted forever" if permanent else " — recoverable 24h"
    await log_activity(user, "record_deleted_forever" if permanent else action, coll, existing["id"],
                       label_of(existing) + (" (+cascade)" if ops else "") + tail)
    return {"ok": True, "cascaded": bool(ops), "recoverable_hours": 0 if permanent else 24, "permanent": permanent}


async def delete_from_page(coll: str, rid: str, user: dict, roles: tuple, what: str, action: str, own: str = "") -> dict:
    """The delete button on a record's own page. The job roles it was made for keep it, unless deleting was taken from them (own: the field
    naming the person who may always delete theirs). Like every other delete it goes to Recently deleted, with what belongs to it."""
    existing = await db[coll].find_one({"id": rid})
    if not existing:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    if not (may(user, roles, DELETE_KEYS[coll]) or (own and existing.get(own) == user["id"])):
        raise HTTPException(status_code=403, detail="You don't have permission to delete this")
    await _check_scope(user, coll, existing)
    return await hard_delete(coll, existing, user, action=action)


@router.get("/records/{coll}/{rid}/dependents")
async def record_dependents(coll: str, rid: str, user: dict = Depends(get_current_user)):
    await _require(user, coll)
    existing = await db[coll].find_one({"id": rid}, {"_id": 0})
    if existing:
        await _check_scope(user, coll, existing)
    return {k: v["count"] for k, v in (await _dependents(coll, rid)).items()}


@router.delete("/records/{coll}/{rid}")
async def delete_one(coll: str, rid: str, permanent: bool = False, user: dict = Depends(get_current_user)):
    await _require(user, coll)
    _check_permanent(user, permanent)
    existing = await db[coll].find_one({"id": rid})
    if not existing:
        raise HTTPException(status_code=404, detail="Record not found")
    await _check_scope(user, coll, existing)
    return await hard_delete(coll, existing, user, permanent=permanent)


class BulkBody(BaseModel):
    ids: List[str]
    permanent: bool = False


@router.delete("/records/{coll}/{rid}/items/{field}/{item_id}")
async def delete_sub_item(coll: str, rid: str, field: str, item_id: str, user: dict = Depends(get_current_user)):
    """Remove one line item (a contact, maintenance entry, metrics snapshot, collaboration…) from a record."""
    key = SUB_ITEMS.get(coll, {}).get(field)
    if not key:
        raise HTTPException(status_code=404, detail="These items can't be deleted individually")
    if not has_permission(user, key):
        raise HTTPException(status_code=403, detail=f"You don't have delete permission for this module ({key})")
    doc = await db[coll].find_one({"id": rid}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Record not found")
    await _check_scope(user, coll, doc)
    items = doc.get(field) or []
    keep = [x for x in items if not (isinstance(x, dict) and x.get("id") == item_id)]
    if len(keep) == len(items):
        raise HTTPException(status_code=404, detail="Item not found")
    removed = next(x for x in items if isinstance(x, dict) and x.get("id") == item_id)
    if coll == "projects" and field == "milestones":
        from stages import settled
        if settled(removed):
            raise HTTPException(status_code=400, detail=f"“{removed.get('title')}” {settled(removed)}, so it can't be deleted")
    await db[coll].update_one({"id": rid}, {"$set": {field: keep}})
    if coll == "loans" and field == "payments":             # the loan isn't repaid after all, and the payment's own ledger entry goes with it
        from routes_loans import sync_closed
        await sync_closed(rid)
        entry = await db.transactions.find_one({"id": removed["txn_id"]}) if removed.get("txn_id") else None
        if entry:
            await hard_delete("transactions", entry, user)
        keep = (await db.loans.find_one({"id": rid}, {"_id": 0, field: 1}) or {}).get(field) or []
    label = removed.get("title") or removed.get("name") or removed.get("description") or removed.get("item") or removed.get("campaign_name") or removed.get("date") or item_id
    await log_activity(user, "record_item_deleted", coll, rid, f"{label_of(doc)} · {field}: {label}")
    return {"ok": True, field: keep}


@router.post("/records/{coll}/bulk-delete")
async def delete_many(coll: str, body: BulkBody, user: dict = Depends(get_current_user)):
    await _require(user, coll)
    _check_permanent(user, body.permanent)
    deleted, skipped = 0, []
    for rid in body.ids[:500]:
        existing = await db[coll].find_one({"id": rid})
        if not existing:
            skipped.append({"id": rid, "reason": "not found"})
            continue
        try:
            await _check_scope(user, coll, existing)
            await hard_delete(coll, existing, user, action="record_deleted", permanent=body.permanent)
            deleted += 1
        except HTTPException as e:
            skipped.append({"id": rid, "reason": e.detail})
    how = "deleted forever" if body.permanent else "deleted (recoverable 24h)"
    await log_activity(user, "records_bulk_deleted", coll, None, f"{deleted} {(await known_collection(coll))['label']} {how}, {len(skipped)} skipped")
    return {"deleted": deleted, "skipped": skipped, "permanent": body.permanent}


class PurgeBody(BaseModel):
    confirm: str
    before: str | None = None  # ISO date; None = everything


@router.post("/records/activity_logs/purge")
async def purge_logs(body: PurgeBody, user: dict = Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can purge activity logs")
    if body.confirm != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE to confirm")
    day = to_date(body.before)
    if body.before and not day:          # compared as text, a word would sort after every date and empty the whole log
        raise HTTPException(status_code=400, detail="Before: use a real date, like 2026-12-31")
    q = {"timestamp": {"$lt": ist_span(day.isoformat(), None)["$gte"]}} if day else {}
    res = await db.activity_logs.delete_many(q)
    await log_activity(user, "logs_purged", "activity_logs", None, f"{res.deleted_count} log entries purged by {user.get('name')}" + (f" (before {body.before})" if body.before else ""))
    return {"purged": res.deleted_count}
