from typing import Optional
from fastapi import APIRouter, Depends, Query
from database import db
from clock import ist_span
from auth import require_roles, log_activity
from scope import visible
from scheduler import purge_old_logs, get_next_run, RETENTION_DAYS

router = APIRouter()


def _build_query(user_id, action, entity_type, date_from, date_to):
    q = {}
    if user_id:
        q["user_id"] = user_id
    if action:
        q["action"] = action
    if entity_type:
        q["entity_type"] = entity_type
    if date_from or date_to:
        q["timestamp"] = ist_span(date_from, date_to)
    return q


async def mine_only(q: dict, user: dict) -> dict:
    """Someone limited to some locations reads what the people there did."""
    sees = await visible(user)
    return q if sees.everything else {"$and": [q, {"user_id": {"$in": [u for u in sees.places["users"] if sees.person(u)]}}]}


@router.get("/logs")
async def list_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user_id: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user: dict = Depends(require_roles("admin")),
):
    q = await mine_only(_build_query(user_id, action, entity_type, date_from, date_to), user)
    total = await db.activity_logs.count_documents(q)
    items = (
        await db.activity_logs.find(q, {"_id": 0})
        .sort("timestamp", -1)
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list(page_size)
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/logs/meta")
async def logs_meta(user: dict = Depends(require_roles("admin"))):
    mine = await mine_only({}, user)
    actions = await db.activity_logs.distinct("action", mine)
    entity_types = [e for e in await db.activity_logs.distinct("entity_type", mine) if e]
    users_agg = await db.activity_logs.aggregate([
        {"$match": mine},
        {"$group": {"_id": "$user_id", "name": {"$first": "$user_name"}, "email": {"$first": "$user_email"}}},
        {"$sort": {"name": 1}},
    ]).to_list(500)
    users = [{"id": u["_id"], "name": u.get("name"), "email": u.get("email")} for u in users_agg if u["_id"]]

    last_run = await db.purge_runs.find_one({}, {"_id": 0}, sort=[("run_at", -1)])
    from datetime import datetime, timezone, timedelta
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
    purgeable = await db.activity_logs.count_documents({"$and": [mine, {"timestamp": {"$lt": cutoff}}]})
    total_logs = await db.activity_logs.count_documents(mine)

    return {
        "actions": sorted(actions),
        "entity_types": sorted(entity_types),
        "users": users,
        "total_logs": total_logs,
        "purge": {
            "retention_days": RETENTION_DAYS,
            "last_run": last_run,
            "next_run": get_next_run(),
            "purgeable_count": purgeable,
        },
    }


@router.post("/logs/purge")
async def manual_purge(user: dict = Depends(require_roles("admin", key="logs.delete"))):
    run = await purge_old_logs(trigger="manual")
    await log_activity(user, "logs_purged", "logs", run["id"], f"Purged {run['deleted_count']} logs older than {RETENTION_DAYS} days")
    run.pop("_id", None)
    return run
