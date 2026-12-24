"""v4.5 Tasks and follow-ups in Team chat (permission `chat`; each person's list for managers: `chat.team`).

A task is work someone has to do: what, who, a due date (and time, if it matters). A follow-up is a nudge to come back to
something at a set time. Both are made from any message (⋯ → Make it a task / Follow up), from the Task button in a
conversation, or from Tasks & follow-ups.

  • Given to someone else, it is posted in the conversation as a card (from Tasks: in your direct messages with them)
    and they get an alert. Given to yourself, only you (and your managers) see it.
  • Alerts (bell + phone, alert kind `tasks`): when it's given, on the morning it's due (tasks, 9:30 am India time, or
    30 minutes before a time set earlier than that), at the time set (follow-ups), and to whoever gave it when it's done.
  • The person, whoever gave it and an admin can mark it done; whoever gave it (or an admin) can change or remove it;
    the person can move a follow-up to later.
  • Managers with `chat.team` see the lists of the people in their locations — the tasks, never the chat around them.

Collection chat_tasks {id, kind: task | followup, title, notes, assignee_id, created_by, watchers (everyone who should
  hear about changes: you, the person, anyone it was taken from), created_at, updated_at, due_date (India date),
  due_time (HH:MM), due_at (UTC), remind_at, reminded_at, status: open | done, done_at, done_by, conversation_id,
  source {message_id, author_id, text, seq}, card_message_id, card_seq, rev (the team-chat counter), deleted}
"""
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from auth import log_activity
from changes import Changes
from database import db
from permissions import branch_scope, has_permission
from routes_team_chat import _bump, _conv, _is_admin, _next, _post, _wake, chat_user, direct_conversation, people_map

router = APIRouter()

IST = timezone(timedelta(hours=5, minutes=30))
MORNING = "09:30"                 # tasks due today: the morning alert
FOLLOWUP_TIME = "10:00"           # a follow-up with a day but no time
KINDS = {"task": "Task", "followup": "Follow-up"}
MAX_TITLE, MAX_NOTES = 200, 1000
DONE_DAYS = 14                    # done items stay in your list this long
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today(now: Optional[datetime] = None) -> str:
    return (now or _utc_now()).astimezone(IST).date().isoformat()


def _local(d: str, t: str) -> datetime:
    return datetime.fromisoformat(f"{d}T{t}:00").replace(tzinfo=IST)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def _due(kind: str, due_date: Optional[str], due_time: Optional[str], now: datetime) -> dict:
    """When it's due (UTC) and when its alert goes out."""
    if not due_date:
        return {"due_at": None, "remind_at": None}
    if kind == "followup":
        at = _local(due_date, due_time or FOLLOWUP_TIME)
        return {"due_at": _iso(at), "remind_at": _iso(at)}            # a time already past: the alert goes out now
    at = _local(due_date, due_time) if due_time else _local(due_date, "23:59")
    remind = _local(due_date, MORNING)
    if due_time:
        remind = min(remind, at - timedelta(minutes=30))
    return {"due_at": _iso(at), "remind_at": _iso(remind) if remind > now else None}   # given on the day: the "given" alert covers it


def _when(due_date: Optional[str], due_time: Optional[str], now: Optional[datetime] = None) -> str:
    """"today", "tomorrow at 4:00 pm", "Fri 25 Dec" — for alerts and cards."""
    if not due_date:
        return ""
    today = date.fromisoformat(_today(now))
    d = date.fromisoformat(due_date)
    if d == today:
        day = "today"
    elif d == today + timedelta(days=1):
        day = "tomorrow"
    elif d == today - timedelta(days=1):
        day = "yesterday"
    else:
        day = f"{d.strftime('%a')} {d.day} {d.strftime('%b')}" + ("" if d.year == today.year else f" {d.year}")
    if not due_time:
        return day
    h, m = (int(x) for x in due_time.split(":"))
    return f"{day} at {(h % 12) or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def _clean_date(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip()
    if not v:
        return None
    try:
        if not _DATE.match(v):
            raise ValueError
        date.fromisoformat(v)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pick the day as YYYY-MM-DD")
    return v


def _clean_time(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip()
    if not v:
        return None
    if not _TIME.match(v):
        raise HTTPException(status_code=400, detail="Pick the time as HH:MM (24-hour)")
    return v


def _clean_title(v: Optional[str], kind: str) -> str:
    t = re.sub(r"\s+", " ", (v or "").strip())
    if not t:
        raise HTTPException(status_code=400, detail="Say what needs doing" if kind == "task" else "Say what to follow up on")
    return t[:MAX_TITLE]


# ---------------------------------------------------------------- who sees what
async def _homes(ids: List[str]) -> Dict[str, Optional[str]]:
    rows = await db.users.find({"id": {"$in": list(set(ids))}}, {"_id": 0, "id": 1, "branch_id": 1, "branch_assignments": 1}).to_list(20000)
    return {u["id"]: u.get("branch_id") or next((a.get("branch_id") for a in u.get("branch_assignments") or [] if a.get("branch_id")), None) for u in rows}


def _in_scope(viewer: dict, home: Optional[str]) -> bool:
    scope = branch_scope(viewer)
    return scope is None or home in scope


async def _sees(t: dict, viewer: dict) -> bool:
    if viewer["id"] in (t.get("assignee_id"), t.get("created_by")):
        return True
    if not has_permission(viewer, "chat.team"):
        return False
    return _in_scope(viewer, (await _homes([t["assignee_id"]])).get(t["assignee_id"]))


def _rights(t: dict, viewer: dict) -> dict:
    me = viewer["id"]
    edit = me == t.get("created_by") or _is_admin(viewer)
    return {"can_edit": edit, "can_delete": edit, "can_done": edit or me == t.get("assignee_id"),
            "can_snooze": edit or (t.get("kind") == "followup" and me == t.get("assignee_id"))}


def _snap(t: dict) -> dict:
    """What a card in the conversation shows (everyone in the conversation sees it)."""
    return {k: t.get(k) for k in ("id", "kind", "title", "notes", "assignee_id", "created_by", "due_date", "due_time", "due_at", "status",
                                  "done_at", "done_by", "deleted", "source")}


async def _public(t: dict, viewer: dict, convs: Optional[Dict[str, dict]] = None) -> dict:
    """A task as this person sees it: the chat around it only if they can read that conversation."""
    out = {k: t.get(k) for k in ("id", "kind", "title", "notes", "assignee_id", "created_by", "created_at", "updated_at", "due_date", "due_time",
                                 "due_at", "status", "done_at", "done_by", "conversation_id", "source", "card_message_id", "card_seq", "rev")}
    cid = t.get("conversation_id")
    c = (convs or {}).get(cid) if cid else None
    if cid and c is None and convs is None:
        c = await db.chat_conversations.find_one({"id": cid}, {"_id": 0, "id": 1, "kind": 1, "name": 1, "private": 1, "members": 1})
    readable = bool(c) and (viewer["id"] in (c.get("members") or []) or (c.get("kind") == "channel" and not c.get("private")))
    out["where"] = None if not c else (f"#{c.get('name')}" if c.get("kind") == "channel" and (readable or not c.get("private"))
                                       else "a private channel" if c.get("kind") == "channel" else "direct messages")
    if not readable:
        out.update({"conversation_id": None, "source": None, "card_message_id": None, "card_seq": None})
    out["private"] = not t.get("card_message_id")
    out.update(_rights(t, viewer))
    return out


async def _conv_map(tasks: List[dict]) -> Dict[str, dict]:
    ids = list({t["conversation_id"] for t in tasks if t.get("conversation_id")})
    if not ids:
        return {}
    return {c["id"]: c for c in await db.chat_conversations.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "kind": 1, "name": 1, "private": 1, "members": 1}).to_list(len(ids))}


async def _publics(tasks: List[dict], viewer: dict) -> List[dict]:
    convs = await _conv_map(tasks)
    return [await _public(t, viewer, convs) for t in tasks]


def _sort_open(rows: List[dict]) -> List[dict]:
    return sorted(rows, key=lambda t: (t.get("due_at") is None, t.get("due_at") or "", t.get("created_at") or ""))


# ---------------------------------------------------------------- used by routes_team_chat
async def my_tasks(user: dict) -> List[dict]:
    """Open tasks and follow-ups you have or gave, and those done in the last two weeks."""
    since = (_utc_now() - timedelta(days=DONE_DAYS)).isoformat()
    me = user["id"]
    rows = await db.chat_tasks.find({"deleted": {"$ne": True}, "$or": [{"assignee_id": me}, {"created_by": me}],
                                     "$and": [{"$or": [{"status": "open"}, {"done_at": {"$gte": since}}]}]}, {"_id": 0}).to_list(1000)
    return await _publics(rows, user)


async def tasks_changed(user: dict, since: int) -> List[dict]:
    """Tasks that changed for you after `since` — removed ones (or ones taken off you) as {id, gone: true}."""
    me = user["id"]
    rows = await db.chat_tasks.find({"watchers": me, "rev": {"$gt": since}}, {"_id": 0}).sort("rev", 1).to_list(300)
    keep = [t for t in rows if not t.get("deleted") and me in (t.get("assignee_id"), t.get("created_by"))]
    out = await _publics(keep, user)
    out += [{"id": t["id"], "gone": True, "rev": t.get("rev")} for t in rows if t not in keep]
    return out


async def due_count(uid: str) -> int:
    """Your open tasks and follow-ups due today or already overdue."""
    end = _iso(_local(_today(), "23:59"))
    return await db.chat_tasks.count_documents({"assignee_id": uid, "status": "open", "deleted": {"$ne": True}, "due_at": {"$ne": None, "$lte": end}})


# ---------------------------------------------------------------- alerts
def _link(t: dict) -> str:
    if t.get("card_message_id"):
        return f"/chat?c={t['conversation_id']}&m={t['card_message_id']}&seq={t.get('card_seq') or ''}"
    return f"/chat?view=tasks&t={t['id']}"


async def _tell(uids: List[str], title: str, body: str, t: dict, icon: str = "task", background: bool = True):
    from messaging import notify
    await notify([u for u in uids if u], title, body, _link(t), kind="tasks", icon=icon, background=background)


async def _tell_given(t: dict, by: dict):
    when = _when(t.get("due_date"), t.get("due_time"))
    if t["kind"] == "task":
        await _tell([t["assignee_id"]], f"{by['name']} gave you a task", t["title"] + (f" · due {when}" if when else ""), t)
    else:
        await _tell([t["assignee_id"]], f"{by['name']} asked you to follow up", t["title"] + (f" · {when}" if when else ""), t, icon="reminder")


async def run_task_reminders(trigger: str = "scheduled") -> int:
    """Send the alerts that are due: tasks on the morning they're due, follow-ups at their time. Runs every minute."""
    now = _utc_now().isoformat()
    sent = 0
    rows = await db.chat_tasks.find({"status": "open", "deleted": {"$ne": True}, "reminded_at": None, "remind_at": {"$ne": None, "$lte": now}},
                                    {"_id": 0}).to_list(500)
    names = {p["id"]: p["name"] for p in (await people_map()).values()} if rows else {}
    for t in rows:
        if not await db.chat_tasks.find_one_and_update({"id": t["id"], "reminded_at": None}, {"$set": {"reminded_at": now}}):
            continue        # another server process took it
        by = "" if t["created_by"] == t["assignee_id"] else f" · from {names.get(t['created_by'], 'a teammate')}"
        if t["kind"] == "followup":
            await _tell([t["assignee_id"]], "Time to follow up", t["title"] + by, t, icon="reminder", background=False)
        else:
            when = _when(t.get("due_date"), t.get("due_time"))
            await _tell([t["assignee_id"]], f"Due {when}", t["title"] + by, t, background=False)
        sent += 1
    return sent


# ---------------------------------------------------------------- the card in the conversation
async def _sync_card(t: dict):
    """Keep the card in the conversation in step with the task (who it's for, what, when, done)."""
    if t.get("card_message_id"):
        who = (await people_map()).get(t["assignee_id"], {}).get("name", "someone")
        await db.chat_messages.update_one({"id": t["card_message_id"]}, {"$set": {
            "task": _snap(t), "text": f"{KINDS[t['kind']]} for {who}: {t['title']}",
            "mentions": [t["assignee_id"]] if t["assignee_id"] != t["created_by"] else [], "rev": await _next()}})
        _wake()


async def _post_card(t: dict, c: dict, by: dict) -> dict:
    """Post the task in its conversation as a card and tell the person it's for."""
    names = await people_map()
    if c.get("kind") == "direct" and c.get("hidden"):
        await _bump(c["id"], extra={"hidden": []})
    who = names.get(t["assignee_id"], {}).get("name", "someone")
    msg = await _post(c, by["id"], f"{KINDS[t['kind']]} for {who}: {t['title']}", kind="task", mentions=[t["assignee_id"]], task=_snap(t))
    t.update({"conversation_id": c["id"], "card_message_id": msg["id"], "card_seq": msg["seq"]})
    await db.chat_tasks.update_one({"id": t["id"]}, {"$set": {"conversation_id": c["id"], "card_message_id": msg["id"], "card_seq": msg["seq"]}})
    return msg


async def _note(t: dict, text: str):
    """A one-line note under the card's conversation ("Karan marked … done")."""
    if t.get("card_message_id"):
        c = await db.chat_conversations.find_one({"id": t["conversation_id"]}, {"_id": 0})
        if c and not c.get("archived"):
            await _post(c, None, text, kind="system")


async def _task(tid: str, user: dict) -> dict:
    t = await db.chat_tasks.find_one({"id": tid, "deleted": {"$ne": True}}, {"_id": 0})
    if not t or not await _sees(t, user):
        raise HTTPException(status_code=404, detail="That task isn't there any more")
    return t


# ---------------------------------------------------------------- routes
class TaskIn(BaseModel):
    kind: str = "task"                         # task | followup
    title: str = ""
    notes: Optional[str] = ""
    assignee_id: Optional[str] = None          # empty: you
    due_date: Optional[str] = None             # YYYY-MM-DD (India)
    due_time: Optional[str] = None             # HH:MM
    conversation_id: Optional[str] = None      # made in a conversation
    message_id: Optional[str] = None           # made from a message (its conversation is used)


@router.post("/team-chat/tasks")
async def create_task(body: TaskIn, user: dict = Depends(chat_user)):
    if body.kind not in KINDS:
        raise HTTPException(status_code=400, detail="kind is task or followup")
    title = _clean_title(body.title, body.kind)
    notes = (body.notes or "").strip()[:MAX_NOTES]
    people = await people_map()
    assignee = body.assignee_id or user["id"]
    if assignee not in people:
        raise HTTPException(status_code=400, detail="Pick someone who uses Team chat")
    due_date, due_time = _clean_date(body.due_date), _clean_time(body.due_time)
    if body.kind == "followup":
        if not due_date:
            raise HTTPException(status_code=400, detail="Pick when to follow up")
        due_time = due_time or FOLLOWUP_TIME
    elif due_time and not due_date:
        raise HTTPException(status_code=400, detail="Pick a day for that time")

    c, source = None, None
    if body.message_id:
        m = await db.chat_messages.find_one({"id": body.message_id}, {"_id": 0})
        if not m or m.get("deleted"):
            raise HTTPException(status_code=404, detail="That message isn't there any more")
        c = await _conv(m["conversation_id"], user, member=True)
        text = m.get("text") if m.get("kind") in ("text", "task") else (m.get("meeting") or {}).get("title") or m.get("text") or ""
        source = {"message_id": m["id"], "author_id": m.get("author_id"), "text": (text or "")[:300], "seq": m.get("seq")}
    elif body.conversation_id:
        c = await _conv(body.conversation_id, user, member=True)
    if c and c.get("archived"):
        raise HTTPException(status_code=400, detail="This channel is archived")
    for_someone = assignee != user["id"]
    if for_someone and c and assignee not in (c.get("members") or []):
        raise HTTPException(status_code=400, detail=f"{people[assignee]['name']} isn't in this conversation. Add them first, or give it from "
                                                    "Tasks & follow-ups — it goes to your direct messages with them.")
    if for_someone and not c:
        c = await direct_conversation(user["id"], [assignee])

    now = _utc_now()
    t = {"id": str(uuid.uuid4()), "kind": body.kind, "title": title, "notes": notes, "assignee_id": assignee, "created_by": user["id"],
         "watchers": sorted({assignee, user["id"]}), "created_at": now.isoformat(), "updated_at": now.isoformat(),
         "due_date": due_date, "due_time": due_time, **_due(body.kind, due_date, due_time, now), "reminded_at": None,
         "status": "open", "done_at": None, "done_by": None, "conversation_id": c["id"] if c else None, "source": source,
         "card_message_id": None, "card_seq": None, "deleted": False, "rev": await _next()}
    await db.chat_tasks.insert_one(dict(t))
    msg = None
    if for_someone:
        msg = await _post_card(t, c, user)
        await _tell_given(t, user)
    t["rev"] = await _next()
    await db.chat_tasks.update_one({"id": t["id"]}, {"$set": {"rev": t["rev"]}})
    _wake()
    return {"task": await _public(t, user), "message": msg}


class TaskPatch(Changes, of=TaskIn):
    title: Optional[str] = None
    notes: Optional[str] = None
    assignee_id: Optional[str] = None
    due_date: Optional[str] = None             # "" clears (tasks)
    due_time: Optional[str] = None             # "" clears
    status: Optional[str] = None               # open | done


@router.put("/team-chat/tasks/{tid}")
async def update_task(tid: str, body: TaskPatch, user: dict = Depends(chat_user)):
    t = await _task(tid, user)
    r = _rights(t, user)
    patch = body.model_dump(exclude_unset=True) if hasattr(body, "model_dump") else body.dict(exclude_unset=True)
    if not patch:
        return await _public(t, user)
    if {"title", "notes", "assignee_id"} & set(patch) and not r["can_edit"]:
        raise HTTPException(status_code=403, detail="Only the person who gave it (or an admin) can change it")
    if {"due_date", "due_time"} & set(patch) and not r["can_snooze"]:
        raise HTTPException(status_code=403, detail="Only the person who gave it (or an admin) can change when it's due")
    if "status" in patch and not r["can_done"]:
        raise HTTPException(status_code=403, detail="Only the person it's for, the person who gave it or an admin can tick it off")

    now = _utc_now()
    s: dict = {"updated_at": now.isoformat()}
    if patch.get("title") is not None:
        s["title"] = _clean_title(patch["title"], t["kind"])
    if patch.get("notes") is not None:
        s["notes"] = patch["notes"].strip()[:MAX_NOTES]
    if "due_date" in patch or "due_time" in patch:
        d = _clean_date(patch["due_date"]) if "due_date" in patch else t.get("due_date")
        tm = _clean_time(patch["due_time"]) if "due_time" in patch else t.get("due_time")
        if t["kind"] == "followup":
            if not d:
                raise HTTPException(status_code=400, detail="Pick when to follow up")
            tm = tm or FOLLOWUP_TIME
        elif tm and not d:
            raise HTTPException(status_code=400, detail="Pick a day for that time")
        s.update({"due_date": d, "due_time": tm, **_due(t["kind"], d, tm, now), "reminded_at": None})

    new_assignee = patch.get("assignee_id") or None
    moved = bool(new_assignee) and new_assignee != t["assignee_id"]
    if moved:
        people = await people_map()
        if new_assignee not in people:
            raise HTTPException(status_code=400, detail="Pick someone who uses Team chat")
        if t.get("conversation_id") and new_assignee != user["id"]:      # it stays where it was made
            c = await db.chat_conversations.find_one({"id": t["conversation_id"]}, {"_id": 0}) or {}
            if new_assignee not in (c.get("members") or []):
                raise HTTPException(status_code=400, detail=f"{people[new_assignee]['name']} isn't in that conversation — add them first")
        s["assignee_id"] = new_assignee

    status = patch.get("status")
    if status is not None and status not in ("open", "done"):
        raise HTTPException(status_code=400, detail="status is open or done")
    finishing = status == "done" and t["status"] != "done"
    reopening = status == "open" and t["status"] == "done"
    if finishing:
        s.update({"status": "done", "done_at": now.isoformat(), "done_by": user["id"]})
    elif reopening:
        s.update({"status": "open", "done_at": None, "done_by": None})

    s["rev"] = await _next()
    upd = {"$set": s}
    if moved:
        upd["$addToSet"] = {"watchers": new_assignee}
    await db.chat_tasks.update_one({"id": tid}, upd)
    t = await db.chat_tasks.find_one({"id": tid}, {"_id": 0})

    if moved and not t.get("card_message_id") and new_assignee != user["id"]:     # was only on your list: now it's posted for them
        c = (await db.chat_conversations.find_one({"id": t["conversation_id"]}, {"_id": 0}) if t.get("conversation_id")
             else await direct_conversation(user["id"], [new_assignee]))
        await _post_card(t, c, user)
    await _sync_card(t)
    names = await people_map()
    nm = lambda uid: names.get(uid, {}).get("name", "Someone")              # noqa: E731
    if moved:
        if new_assignee != user["id"]:
            await _tell_given(t, user)
        await _note(t, f"{user['name']} gave “{t['title']}” to {nm(new_assignee)}")
    if finishing:
        await _note(t, f"{user['name']} marked “{t['title']}” done")
        if t["created_by"] != user["id"]:
            await _tell([t["created_by"]], f"{user['name']} finished a task" if t["kind"] == "task" else f"{user['name']} followed up",
                        t["title"], t, icon="task_done")
    elif reopening:
        await _note(t, f"{user['name']} reopened “{t['title']}”")
        if t["assignee_id"] != user["id"]:
            await _tell([t["assignee_id"]], f"{user['name']} reopened a task", t["title"], t)
    _wake()
    return await _public(t, user)


@router.delete("/team-chat/tasks/{tid}")
async def delete_task(tid: str, user: dict = Depends(chat_user)):
    t = await _task(tid, user)
    if not _rights(t, user)["can_delete"]:
        raise HTTPException(status_code=403, detail="Only the person who gave it (or an admin) can remove it")
    rev = await _next()
    await db.chat_tasks.update_one({"id": tid}, {"$set": {"deleted": True, "rev": rev, "updated_at": _utc_now().isoformat()}})
    t["deleted"] = True
    await _sync_card(t)
    if t["created_by"] != user["id"]:
        await log_activity(user, "chat_task_removed", "chat", tid, t["title"][:80])
    _wake()
    return {"ok": True}


@router.get("/team-chat/tasks")
async def list_tasks(who: str = Query("me", max_length=64), status: str = Query("open", pattern="^(open|done)$"),
                     limit: int = Query(200, ge=1, le=500), user: dict = Depends(chat_user)):
    """who: me (yours), given (ones you gave others) or a person's id (yours, or someone in your locations with `chat.team`)."""
    me = user["id"]
    person = None
    if who == "me":
        q: dict = {"assignee_id": me}
    elif who == "given":
        q = {"created_by": me, "assignee_id": {"$ne": me}}
    else:
        if who != me:
            if not has_permission(user, "chat.team"):
                raise HTTPException(status_code=403, detail="Seeing other people's tasks is for managers")
            if not _in_scope(user, (await _homes([who])).get(who)):
                raise HTTPException(status_code=404, detail="That person isn't in your locations")
        person = (await people_map()).get(who)
        if not person:
            raise HTTPException(status_code=404, detail="That person can't use Team chat")
        q = {"assignee_id": who}
    q["deleted"] = {"$ne": True}
    q["status"] = status
    if status == "open":
        rows = _sort_open(await db.chat_tasks.find(q, {"_id": 0}).to_list(limit))
    else:
        rows = await db.chat_tasks.find(q, {"_id": 0}).sort("done_at", -1).to_list(limit)
    return {"items": await _publics(rows, user), "person": person}


@router.get("/team-chat/tasks/team")
async def team(branch: Optional[str] = None, user: dict = Depends(chat_user)):
    """Each person in your locations: open, overdue, due today and done this week."""
    if not has_permission(user, "chat.team"):
        raise HTTPException(status_code=403, detail="The team view is for managers")
    people = [p for p in (await people_map()).values() if _in_scope(user, p.get("branch_id"))]
    branch_ids = sorted({p.get("branch_id") for p in people if p.get("branch_id")})
    if branch:
        people = [p for p in people if p.get("branch_id") == branch]
    ids = [p["id"] for p in people]
    now = _utc_now()
    today = _today(now)
    end_today = _iso(_local(today, "23:59"))
    week = (now - timedelta(days=7)).isoformat()
    rows = await db.chat_tasks.find({"assignee_id": {"$in": ids}, "deleted": {"$ne": True},
                                     "$or": [{"status": "open"}, {"done_at": {"$gte": week}}]}, {"_id": 0}).to_list(10000)
    stats = {pid: {"open": 0, "overdue": 0, "today": 0, "done_week": 0, "next_due": None} for pid in ids}
    for t in rows:
        st = stats[t["assignee_id"]]
        if t["status"] == "done":
            st["done_week"] += 1
            continue
        st["open"] += 1
        due = t.get("due_at")
        if not due:
            continue
        late = due < now.isoformat() if t.get("due_time") or t["kind"] == "followup" else t["due_date"] < today
        if late:
            st["overdue"] += 1
        elif due <= end_today:
            st["today"] += 1
        if not st["next_due"] or due < st["next_due"]:
            st["next_due"] = due
    out = [{**p, **stats[p["id"]]} for p in people]
    out.sort(key=lambda p: (-p["overdue"], -(p["today"]), -p["open"], p["name"].lower()))
    bnames = {b["id"]: b["name"] for b in await db.branches.find({"id": {"$in": branch_ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    return {"today": today, "people": out, "branches": [{"id": b, "name": bnames.get(b, "Location")} for b in branch_ids],
            "totals": {k: sum(p[k] for p in out) for k in ("open", "overdue", "today", "done_week")}}


@router.post("/team-chat/tasks/remind-now")
async def remind_now(user: dict = Depends(chat_user)):
    """Super admins can send the alerts that are due now (the server does this every minute)."""
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can run this by hand")
    return {"sent": await run_task_reminders("manual")}
