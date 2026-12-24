"""v3.9 Tutorial — each person's progress through "Learn dotindot", the in-app lessons from Beginner to Expert.

The lessons live in the app (frontend/src/pages/learn/lessons.js). The server keeps only what follows a person across
devices: which lessons they finished (and when), and their best score on each level check. Managers with HR or
user-management access can see how their team is getting on, limited to the locations they look after.
"""
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user
from database import db
from locations_util import branch_names
from permissions import branch_scope, has_permission

router = APIRouter()

LESSON_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,59}$")
LEVELS = ("beginner", "intermediate", "advanced", "expert")
PASS_MARK = 0.8          # 4 of 5 right passes a level check
MAX_DONE = 400           # far more than there are lessons; stops a script filling the record


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _shape(doc: dict) -> dict:
    doc = doc or {}
    return {"done": doc.get("done") or {}, "checks": doc.get("checks") or {}, "updated_at": doc.get("updated_at")}


def _lesson_id(lesson_id: str) -> str:
    if not LESSON_ID.match(lesson_id or ""):
        raise HTTPException(404, "That lesson doesn't exist")
    return lesson_id


def _level(level: str) -> str:
    if level not in LEVELS:
        raise HTTPException(404, "That level doesn't exist")
    return level


@router.get("/tutorial/progress")
async def my_progress(user: dict = Depends(get_current_user)):
    """The signed-in person's lessons done and level-check scores."""
    return _shape(await db.tutorial_progress.find_one({"user_id": user["id"]}, {"_id": 0}))


class LessonMark(BaseModel):
    done: bool = True


@router.put("/tutorial/progress/{lesson_id}")
async def mark_lesson(lesson_id: str, body: LessonMark, user: dict = Depends(get_current_user)):
    """Mark a lesson done (keeps the first date it was finished) or not done."""
    _lesson_id(lesson_id)
    doc = await db.tutorial_progress.find_one({"user_id": user["id"]}, {"_id": 0}) or {}
    done = doc.get("done") or {}
    now = _now()
    if body.done:
        if lesson_id in done:
            return _shape(doc)
        if len(done) >= MAX_DONE:
            raise HTTPException(400, "Too many lessons marked done")
        update = {"$set": {f"done.{lesson_id}": now, "updated_at": now}}
    else:
        update = {"$unset": {f"done.{lesson_id}": ""}, "$set": {"updated_at": now}}
    update.setdefault("$setOnInsert", {"id": user["id"], "user_id": user["id"], "created_at": now})
    await db.tutorial_progress.update_one({"user_id": user["id"]}, update, upsert=True)
    return _shape(await db.tutorial_progress.find_one({"user_id": user["id"]}, {"_id": 0}))


class CheckResult(BaseModel):
    score: int = Field(ge=0, le=50)
    total: int = Field(ge=1, le=50)


@router.put("/tutorial/checks/{level}")
async def save_check(level: str, body: CheckResult, user: dict = Depends(get_current_user)):
    """Record a level-check attempt. The best score is kept; passing needs 80%."""
    _level(level)
    if body.score > body.total:
        raise HTTPException(400, "The score can't be more than the number of questions")
    doc = await db.tutorial_progress.find_one({"user_id": user["id"]}, {"_id": 0}) or {}
    prev = (doc.get("checks") or {}).get(level) or {}
    now = _now()
    ratio = body.score / body.total
    best_ratio = ((prev.get("best") or 0) / prev["total"]) if prev.get("total") else -1
    passed = ratio >= PASS_MARK
    rec = {
        "best": body.score if ratio >= best_ratio else prev["best"],
        "total": body.total if ratio >= best_ratio else prev["total"],
        "last": body.score, "last_total": body.total, "last_at": now,
        "attempts": int((prev.get("attempts") or 0)) + 1,
        "passed": bool(prev.get("passed")) or passed,
        "passed_at": prev.get("passed_at") or (now if passed else None),
    }
    await db.tutorial_progress.update_one(
        {"user_id": user["id"]},
        {"$set": {f"checks.{level}": rec, "updated_at": now}, "$setOnInsert": {"id": user["id"], "user_id": user["id"], "done": {}, "created_at": now}},
        upsert=True)
    return {**_shape(await db.tutorial_progress.find_one({"user_id": user["id"]}, {"_id": 0})), "result": {"score": body.score, "total": body.total, "passed": passed}}


@router.delete("/tutorial/progress")
async def start_over(user: dict = Depends(get_current_user)):
    """Clear the signed-in person's own progress."""
    await db.tutorial_progress.delete_one({"user_id": user["id"]})
    return _shape({})


@router.get("/tutorial/team")
async def team_progress(user: dict = Depends(get_current_user)):
    """How far each active teammate has got, for people who run HR or logins (limited to their locations)."""
    if not has_permission(user, "hr", "user_management"):
        raise HTTPException(403, "You don't have permission for this module")
    q = {"is_active": True, "deleted": {"$ne": True}}
    scope = branch_scope(user)
    if scope is not None:
        q["branch_id"] = {"$in": scope}
    people = await db.users.find(q, {"_id": 0, "id": 1, "name": 1, "role": 1, "designation": 1, "branch_id": 1}).sort("name", 1).to_list(20000)
    ids = [p["id"] for p in people]
    progress = {d["user_id"]: d async for d in db.tutorial_progress.find({"user_id": {"$in": ids}}, {"_id": 0})}
    names = await branch_names()
    rows = []
    for p in people:
        d = progress.get(p["id"]) or {}
        checks = d.get("checks") or {}
        rows.append({
            "id": p["id"], "name": p.get("name"), "role": p.get("role"), "designation": p.get("designation"),
            "location": names.get(p.get("branch_id")) if p.get("branch_id") else None,
            "done": len(d.get("done") or {}),
            "levels_passed": [lv for lv in LEVELS if (checks.get(lv) or {}).get("passed")],
            "last_active": d.get("updated_at"),
        })
    rows.sort(key=lambda r: (-r["done"], (r["name"] or "").lower()))
    return {"people": rows, "levels": list(LEVELS)}
