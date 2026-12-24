"""v4.4 Team chat (permission `chat`): channels and direct messages between people in the company, @mentions, unread
counts, phone alerts, and one-tap meeting links (Google Meet, Zoom, Microsoft Teams or Jitsi). Text only — no files.

Collections
  chat_conversations {id, kind: channel | direct, name, topic, private, everyone, members, formers, admins, reads {uid: seq},
                      muted, key (direct: sorted member ids), last_seq, last_at, last_author, last_text, rev, archived,
                      created_by, created_at}
  chat_messages      {id, conversation_id, seq, rev, author_id, kind: text | meeting | task | system, text, mentions,
                      meeting {provider, url, title}, task (a snapshot of the task or follow-up the card shows), created_at,
                      edited_at, deleted}
  chat_tasks         tasks and follow-ups — see routes_chat_tasks (v4.5)
  chat_prefs         {user_id, meeting_url, alerts: all | mentions | none}
  chat_presence      {user_id, at, chat_at}
  counters           {_id: "team-chat", seq}

Delivery: the app long-polls GET /team-chat/updates?after=<cursor>. It answers as soon as something changes for this
person (at most ~2 s late across server processes) or after `wait` seconds with nothing. Every change takes the next number
from one counter (`rev`); replies include a short look-back so a change written out of order is never lost.
Private: only members read a conversation (public channels can be read before joining); admins can't read other
people's direct messages; AI connections can't use team chat at all (ai_connector.refusal).
"""
import asyncio
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from auth import log_activity
from changes import Changes
from database import db
from permissions import has_permission, require_permission

router = APIRouter()
chat_user = require_permission("chat")

MAX_TEXT = 4000
LOOKBACK = 25            # revs re-sent on every reply so a change committed out of order still arrives
ONLINE_SECONDS = 75      # seen this recently = online
CHAT_ACTIVE_SECONDS = 35  # the chat screen polled this recently = no phone alert needed
PROVIDERS = {
    "google": ("Google Meet", re.compile(r"^https://meet\.google\.com/[a-z0-9][a-z0-9-]{5,60}(\?[^\s]*)?$", re.I)),
    "zoom": ("Zoom", re.compile(r"^https://([a-z0-9-]+\.)?zoom\.us/(j|my|w|s)/[^\s]{3,200}$", re.I)),
    "teams": ("Microsoft Teams", re.compile(r"^https://teams\.(microsoft|live)\.com/[^\s]{3,1500}$", re.I)),
    "jitsi": ("Jitsi Meet", re.compile(r"^https://meet\.jit\.si/[A-Za-z0-9_-]{6,80}$")),
    "other": ("Meeting", re.compile(r"^https://[a-z0-9.-]+\.[a-z]{2,}(/[^\s]*)?$", re.I)),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ago(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


async def _next() -> int:
    c = await db.counters.find_one_and_update({"_id": "team-chat"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return int(c["seq"])


async def _cursor() -> int:
    c = await db.counters.find_one({"_id": "team-chat"})
    return int((c or {}).get("seq") or 0)


# ---------------------------------------------------------------- waking long-polls in this process
_waiters: set = set()


def _wake():
    for f in list(_waiters):
        if not f.done():
            f.set_result(True)


async def _sleep_until_change(seconds: float):
    fut = asyncio.get_event_loop().create_future()
    _waiters.add(fut)
    try:
        await asyncio.wait_for(fut, timeout=seconds)
    except asyncio.TimeoutError:
        pass
    finally:
        _waiters.discard(fut)


# ---------------------------------------------------------------- people
async def people_map() -> Dict[str, dict]:
    """Everyone who can use team chat (active staff with the permission)."""
    rows = await db.users.find({"is_active": {"$ne": False}, "deleted": {"$ne": True}, "role": {"$nin": ["client", "investor"]}},
                               {"_id": 0, "id": 1, "name": 1, "role": 1, "ceo_of": 1, "permission_overrides": 1, "branch_id": 1,
                                "branch_assignments": 1, "designation": 1}).to_list(20000)
    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    out = {}
    for u in rows:
        if not has_permission(u, "chat"):
            continue
        home = u.get("branch_id") or next((a.get("branch_id") for a in u.get("branch_assignments") or [] if a.get("branch_id")), None)
        out[u["id"]] = {"id": u["id"], "name": u.get("name") or "", "role": u.get("role"), "designation": u.get("designation") or "",
                        "location": bnames.get(home, ""), "branch_id": home}
    return out


async def _online() -> Dict[str, bool]:
    since = _ago(ONLINE_SECONDS)
    return {p["user_id"]: True for p in await db.chat_presence.find({"at": {"$gte": since}}, {"_id": 0, "user_id": 1}).to_list(5000)}


async def _seen(user_id: str, chat: bool = False, open_id: Optional[str] = None):
    now = _now()
    s = {"at": now}
    if chat:
        s.update({"chat_at": now, "open": (open_id or "")[:64]})
    await db.chat_presence.update_one({"user_id": user_id}, {"$set": s}, upsert=True)


# ---------------------------------------------------------------- conversations
def _is_admin(user: dict) -> bool:
    return user.get("role") in ("super_admin", "admin")


def _can_read(c: dict, user: dict) -> bool:
    return user["id"] in (c.get("members") or []) or (c.get("kind") == "channel" and not c.get("private"))


def _can_manage(c: dict, user: dict) -> bool:
    return c.get("kind") == "channel" and (user["id"] in (c.get("admins") or []) or _is_admin(user))


async def _conv(cid: str, user: dict, member: bool = False) -> dict:
    c = await db.chat_conversations.find_one({"id": cid}, {"_id": 0})
    if not c or not _can_read(c, user):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if member and user["id"] not in (c.get("members") or []):
        raise HTTPException(status_code=403, detail="Join the channel first")
    return c


async def _unread(c: dict, uid: str) -> dict:
    if uid not in (c.get("members") or []):
        return {"unread": 0, "mentions": 0}
    last = int((c.get("reads") or {}).get(uid, 0))
    if int(c.get("last_seq") or 0) <= last:
        return {"unread": 0, "mentions": 0}
    q = {"conversation_id": c["id"], "seq": {"$gt": last}, "author_id": {"$ne": uid}, "deleted": {"$ne": True}, "kind": {"$ne": "system"}}
    n = await db.chat_messages.count_documents(q)
    m = await db.chat_messages.count_documents({**q, "$or": [{"mentions": uid}, {"kind": "meeting"}]}) if n else 0
    return {"unread": n, "mentions": m}


async def _public(c: dict, uid: str) -> dict:
    """A conversation as this person sees it."""
    out = {k: c.get(k) for k in ("id", "kind", "name", "topic", "private", "members", "admins", "last_seq", "last_at", "last_author",
                                 "last_text", "rev", "archived", "created_by", "everyone")}
    out["member"] = uid in (c.get("members") or [])
    out["muted"] = uid in (c.get("muted") or [])
    out["hidden"] = uid in (c.get("hidden") or [])
    reads = c.get("reads") or {}
    out["read_seq"] = int(reads.get(uid, 0))
    if c.get("kind") == "direct":    # who has seen what — for "Seen" under your last message
        out["reads"] = {m: int(reads.get(m, 0)) for m in c.get("members") or []}
    out.update(await _unread(c, uid) if out["member"] else {"unread": 0, "mentions": 0})
    return out


async def _bump(cid: str, extra: Optional[dict] = None, push: Optional[dict] = None, pull: Optional[dict] = None, add: Optional[dict] = None) -> int:
    rev = await _next()
    upd: dict = {"$set": {"rev": rev, **(extra or {})}}
    if push:
        upd["$push"] = push
    if pull:
        upd["$pull"] = pull
    if add:
        upd["$addToSet"] = add
    await db.chat_conversations.update_one({"id": cid}, upd)
    _wake()
    return rev


async def _ensure_general(uid: str):
    """The company-wide #general channel exists and everyone who hasn't left it is in it."""
    g = await db.chat_conversations.find_one({"everyone": True}, {"_id": 0, "id": 1, "members": 1, "formers": 1})
    if not g:
        rev = await _next()
        await db.chat_conversations.update_one({"everyone": True}, {"$setOnInsert": {
            "id": str(uuid.uuid4()), "kind": "channel", "name": "general", "topic": "Everyone at Dotindot", "private": False, "everyone": True,
            "members": [uid], "formers": [], "admins": [], "reads": {}, "muted": [], "last_seq": 0, "last_at": None, "rev": rev,
            "archived": False, "created_by": None, "created_at": _now()}}, upsert=True)
        _wake()
        return
    if uid not in (g.get("members") or []) and uid not in (g.get("formers") or []):
        await _bump(g["id"], add={"members": uid})


async def _post(c: dict, author_id: Optional[str], text: str, kind: str = "text", mentions: Optional[List[str]] = None, meeting: Optional[dict] = None,
                task: Optional[dict] = None) -> dict:
    seq = await _next()
    msg = {"id": str(uuid.uuid4()), "conversation_id": c["id"], "seq": seq, "rev": seq, "author_id": author_id, "kind": kind, "text": text,
           "mentions": mentions or [], "meeting": meeting, "created_at": _now(), "edited_at": None, "deleted": False}
    if task is not None:
        msg["task"] = task
    await db.chat_messages.insert_one(dict(msg))
    preview = text if kind == "text" else (f"{(meeting or {}).get('label', 'Meeting')}: {(meeting or {}).get('title') or 'meeting'}" if kind == "meeting" else text)
    extra = {"last_seq": seq, "last_at": msg["created_at"], "last_author": author_id, "last_text": preview[:140]}
    if author_id:
        extra[f"reads.{author_id}"] = seq     # your own message is read
    await _bump(c["id"], extra=extra)
    return msg


async def direct_conversation(uid: str, others: List[str]) -> dict:
    """The direct conversation between you and these people — the existing one, or a new one."""
    members = sorted({uid, *others})
    key = "|".join(members)
    found = await db.chat_conversations.find_one({"kind": "direct", "key": key}, {"_id": 0})
    if found:
        if found.get("archived"):
            await _bump(found["id"], extra={"archived": False})
            found = await db.chat_conversations.find_one({"id": found["id"]}, {"_id": 0})
        return found
    doc = {"id": str(uuid.uuid4()), "kind": "direct", "key": key, "name": "", "topic": "", "private": True, "members": members, "formers": [],
           "admins": [], "reads": {}, "muted": [], "last_seq": 0, "last_at": None, "archived": False, "created_by": uid, "created_at": _now()}
    doc["rev"] = await _next()
    await db.chat_conversations.insert_one(dict(doc))
    _wake()
    return doc


# ---------------------------------------------------------------- phone alerts
async def _alert(c: dict, msg: dict, author_name: str):
    """Direct messages, @mentions and meetings reach people's phones (their choice in Team chat → Alerts); never someone
    who has this chat open right now, or who muted it."""
    from messaging import push_to
    others = [m for m in c.get("members") or [] if m != msg["author_id"] and m not in (c.get("muted") or [])]
    if not others:
        return
    prefs = {p["user_id"]: p.get("alerts", "mentions") for p in await db.chat_prefs.find({"user_id": {"$in": others}}, {"_id": 0}).to_list(500)}
    active = {p["user_id"] for p in await db.chat_presence.find({"user_id": {"$in": others}, "chat_at": {"$gte": _ago(CHAT_ACTIVE_SECONDS)}},
                                                                {"_id": 0, "user_id": 1}).to_list(500)}
    who = []
    for m in others:
        level = prefs.get(m, "mentions")
        if m in active or level == "none":
            continue
        if level == "all" or c["kind"] == "direct" or m in (msg.get("mentions") or []) or msg["kind"] == "meeting":
            who.append(m)
    if not who:
        return
    where = author_name if c["kind"] == "direct" else f"#{c.get('name')}"
    if msg["kind"] == "meeting":
        title, body = f"{author_name} started a meeting", f"{where} · tap to open, then Join"
    else:
        title = author_name if c["kind"] == "direct" else f"{author_name} in #{c.get('name')}"
        body = msg["text"][:180]
    await push_to(who, title, body, url=f"/chat?c={c['id']}", tag=f"chat-{c['id']}", kind="chat")


def _alert_later(c: dict, msg: dict, author_name: str):
    from messaging import _BACKGROUND
    task = asyncio.create_task(_alert(c, msg, author_name))
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)


# ---------------------------------------------------------------- routes
@router.get("/team-chat/bootstrap")
async def bootstrap(user: dict = Depends(chat_user)):
    """Everything the chat screen needs to start: people, your conversations with unread counts, and the cursor."""
    await _ensure_general(user["id"])
    await _seen(user["id"], chat=True)
    cursor = await _cursor()
    people = await people_map()
    online = await _online()
    convs = await db.chat_conversations.find({"members": user["id"], "archived": {"$ne": True}}, {"_id": 0}).to_list(1000)
    prefs = await db.chat_prefs.find_one({"user_id": user["id"]}, {"_id": 0}) or {}
    from routes_chat_tasks import my_tasks
    return {"me": user["id"], "cursor": cursor, "can_admin": _is_admin(user), "can_team": has_permission(user, "chat.team"),
            "tasks": await my_tasks(user),
            "people": [{**p, "online": bool(online.get(pid))} for pid, p in sorted(people.items(), key=lambda kv: kv[1]["name"].lower())],
            "conversations": [await _public(c, user["id"]) for c in convs],
            "prefs": {"meeting_url": prefs.get("meeting_url", ""), "alerts": prefs.get("alerts", "mentions")}}


@router.get("/team-chat/updates")
async def updates(after: int = Query(0, ge=0), wait: int = Query(20, ge=0, le=25), open: Optional[str] = None, away: int = 0,
                  user: dict = Depends(chat_user)):
    """What changed for you since `after` (messages, conversations, who's online). Waits up to `wait` seconds for news.
    away=1: the chat screen is in a background tab, so phone alerts still go to this person."""
    uid = user["id"]
    await _seen(uid, chat=not away, open_id=open)
    loop = asyncio.get_event_loop()
    deadline = loop.time() + wait
    while True:
        convs = await db.chat_conversations.find({"$or": [{"members": uid}, {"formers": uid}]}, {"_id": 0, "id": 1, "rev": 1, "members": 1}).to_list(2000)
        ids = [c["id"] for c in convs if uid in (c.get("members") or [])]     # messages only from conversations you're in
        fresh = any(int(c.get("rev") or 0) > after for c in convs) or (
            bool(ids) and await db.chat_messages.count_documents({"conversation_id": {"$in": ids}, "rev": {"$gt": after}}, limit=1) > 0) or (
            await db.chat_tasks.count_documents({"watchers": uid, "rev": {"$gt": after}}, limit=1) > 0)
        left = deadline - loop.time()
        if fresh or left <= 0:
            break
        await _sleep_until_change(min(2.0, left))
    since = max(0, after - LOOKBACK)
    changed = await db.chat_conversations.find({"$or": [{"members": uid}, {"formers": uid}], "rev": {"$gt": since}}, {"_id": 0}).to_list(500)
    msgs = await db.chat_messages.find({"conversation_id": {"$in": ids}, "rev": {"$gt": since}}, {"_id": 0}).sort("rev", 1).to_list(501)
    reset = len(msgs) > 500
    from routes_chat_tasks import tasks_changed
    tasks = await tasks_changed(user, since)
    cursor = max([after] + [int(c.get("rev") or 0) for c in changed] + [int(m.get("rev") or 0) for m in msgs] + [int(t.get("rev") or 0) for t in tasks])
    online = await _online()
    out = []
    for c in changed:   # a channel you left or were taken out of: just that, nothing of what's said there now
        out.append(await _public(c, uid) if uid in (c.get("members") or []) else {"id": c["id"], "member": False, "rev": c.get("rev")})
    return {"cursor": cursor, "reset": reset, "messages": [] if reset else msgs, "conversations": out, "online": sorted(online), "tasks": tasks}


@router.get("/team-chat/unread")
async def unread(user: dict = Depends(chat_user)):
    """Unread messages for the badge, and your tasks and follow-ups due today or overdue (also marks you online)."""
    await _seen(user["id"])
    total = mentions = 0
    for c in await db.chat_conversations.find({"members": user["id"], "archived": {"$ne": True}, "muted": {"$ne": user["id"]}}, {"_id": 0}).to_list(1000):
        u = await _unread(c, user["id"])
        total += u["unread"]
        mentions += u["mentions"]
    from routes_chat_tasks import due_count
    return {"unread": total, "mentions": mentions, "tasks_due": await due_count(user["id"])}


@router.get("/team-chat/conversations/{cid}/messages")
async def history(cid: str, before: Optional[int] = None, around: Optional[int] = None, limit: int = Query(50, ge=1, le=100), user: dict = Depends(chat_user)):
    await _conv(cid, user)
    q: dict = {"conversation_id": cid}
    if around:
        older = await db.chat_messages.find({**q, "seq": {"$lte": around}}, {"_id": 0}).sort("seq", -1).to_list(limit // 2 + 1)
        newer = await db.chat_messages.find({**q, "seq": {"$gt": around}}, {"_id": 0}).sort("seq", 1).to_list(limit // 2)
        rows = list(reversed(older)) + newer
        return {"messages": rows, "more_before": len(older) > limit // 2, "more_after": len(newer) == limit // 2}
    if before:
        q["seq"] = {"$lt": before}
    rows = await db.chat_messages.find(q, {"_id": 0}).sort("seq", -1).to_list(limit + 1)
    return {"messages": list(reversed(rows[:limit])), "more_before": len(rows) > limit, "more_after": False}


class NewConversation(BaseModel):
    kind: str = "direct"                       # direct | channel
    member_ids: List[str] = Field(default_factory=list)
    name: Optional[str] = ""
    topic: Optional[str] = ""
    private: bool = False


def _channel_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9_-]+", "-", (name or "").strip().lower().lstrip("#")).strip("-")[:40]
    if len(n) < 2:
        raise HTTPException(status_code=400, detail="Give the channel a name of at least 2 letters")
    return n


@router.post("/team-chat/conversations")
async def create_conversation(body: NewConversation, user: dict = Depends(chat_user)):
    people = await people_map()
    others = [m for m in dict.fromkeys(body.member_ids) if m != user["id"]]
    unknown = [m for m in others if m not in people]
    if unknown:
        raise HTTPException(status_code=400, detail="Some of those people can't use team chat")
    if body.kind == "direct":
        if not others:
            raise HTTPException(status_code=400, detail="Pick at least one person to message")
        if len(others) > 15:
            raise HTTPException(status_code=400, detail="A group message is for up to 16 people — make a channel instead")
        return await _public(await direct_conversation(user["id"], others), user["id"])
    elif body.kind == "channel":
        name = _channel_name(body.name)
        if await db.chat_conversations.find_one({"kind": "channel", "name": name, "archived": {"$ne": True}}):
            raise HTTPException(status_code=400, detail=f"There's already a #{name} channel")
        doc = {"id": str(uuid.uuid4()), "kind": "channel", "name": name, "topic": (body.topic or "").strip()[:200], "private": bool(body.private),
               "members": [user["id"], *others], "formers": [], "admins": [user["id"]], "reads": {}, "muted": [], "last_seq": 0, "last_at": None,
               "archived": False, "created_by": user["id"], "created_at": _now()}
    else:
        raise HTTPException(status_code=400, detail="kind is direct or channel")
    doc["rev"] = await _next()
    await db.chat_conversations.insert_one(dict(doc))
    if doc["kind"] == "channel":
        await _post(doc, None, f"{user['name']} created #{doc['name']}", kind="system")
        await log_activity(user, "chat_channel_created", "chat", doc["id"], f"#{doc['name']}")
    _wake()
    return await _public(await db.chat_conversations.find_one({"id": doc["id"]}, {"_id": 0}), user["id"])


@router.get("/team-chat/channels")
async def browse_channels(user: dict = Depends(chat_user)):
    """Public channels you can join, and the ones you're in."""
    rows = await db.chat_conversations.find({"kind": "channel", "archived": {"$ne": True}, "$or": [{"private": False}, {"members": user["id"]}]},
                                            {"_id": 0}).sort("name", 1).to_list(500)
    return [{"id": c["id"], "name": c["name"], "topic": c.get("topic") or "", "private": bool(c.get("private")), "members": len(c.get("members") or []),
             "member": user["id"] in (c.get("members") or []), "last_at": c.get("last_at")} for c in rows]


class ConvUpdate(Changes, of=NewConversation):
    name: Optional[str] = None
    topic: Optional[str] = None
    private: Optional[bool] = None
    archived: Optional[bool] = None


@router.put("/team-chat/conversations/{cid}")
async def update_conversation(cid: str, body: ConvUpdate, user: dict = Depends(chat_user)):
    c = await _conv(cid, user, member=not _is_admin(user))
    if not _can_manage(c, user):
        raise HTTPException(status_code=403, detail="Only the channel's admins can change it")
    s, notes = {}, []
    if body.name is not None and body.name.strip():
        name = _channel_name(body.name)
        if name != c["name"]:
            if await db.chat_conversations.find_one({"kind": "channel", "name": name, "archived": {"$ne": True}, "id": {"$ne": cid}}):
                raise HTTPException(status_code=400, detail=f"There's already a #{name} channel")
            s["name"] = name
            notes.append(f"renamed the channel to #{name}")
    if body.topic is not None and body.topic.strip()[:200] != (c.get("topic") or ""):
        s["topic"] = body.topic.strip()[:200]
        notes.append("changed the description")
    if body.private is not None and not c.get("everyone") and bool(body.private) != bool(c.get("private")):
        s["private"] = bool(body.private)
        notes.append("made the channel private" if body.private else "made the channel public")
    if body.archived is not None and not c.get("everyone"):
        s["archived"] = bool(body.archived)
    if s:
        await _bump(cid, extra=s)
        c.update(s)
        for n in notes:
            await _post(c, None, f"{user['name']} {n}", kind="system")
    return await _public(await db.chat_conversations.find_one({"id": cid}, {"_id": 0}), user["id"])


class Members(BaseModel):
    add: List[str] = Field(default_factory=list)
    remove: List[str] = Field(default_factory=list)


@router.post("/team-chat/conversations/{cid}/members")
async def change_members(cid: str, body: Members, user: dict = Depends(chat_user)):
    c = await _conv(cid, user, member=True)
    if c["kind"] != "channel":
        raise HTTPException(status_code=400, detail="Start a new group message to talk with different people")
    people = await people_map()
    add = [m for m in dict.fromkeys(body.add) if m in people and m not in c["members"]]
    remove = [m for m in dict.fromkeys(body.remove) if m in c["members"] and m != user["id"]]
    if remove and not _can_manage(c, user):
        raise HTTPException(status_code=403, detail="Only the channel's admins can remove people")
    if c.get("private") and add and not _can_manage(c, user):
        raise HTTPException(status_code=403, detail="Only the channel's admins can add people to a private channel")
    for m in add:
        await _bump(cid, add={"members": m}, pull={"formers": m})
        await _post(c, None, f"{user['name']} added {people[m]['name']}", kind="system")
    for m in remove:
        await _bump(cid, pull={"members": m, "admins": m}, add={"formers": m})
        await _post(c, None, f"{user['name']} removed {people.get(m, {}).get('name', 'someone')}", kind="system")
    return await _public(await db.chat_conversations.find_one({"id": cid}, {"_id": 0}), user["id"])


@router.post("/team-chat/conversations/{cid}/join")
async def join(cid: str, user: dict = Depends(chat_user)):
    c = await _conv(cid, user)
    if c["kind"] != "channel" or c.get("private"):
        raise HTTPException(status_code=403, detail="Ask a member to add you")
    if user["id"] not in c["members"]:
        await _bump(cid, add={"members": user["id"]}, pull={"formers": user["id"]}, extra={f"reads.{user['id']}": int(c.get("last_seq") or 0)})
        await _post(c, None, f"{user['name']} joined", kind="system")
    return await _public(await db.chat_conversations.find_one({"id": cid}, {"_id": 0}), user["id"])


@router.post("/team-chat/conversations/{cid}/leave")
async def leave(cid: str, user: dict = Depends(chat_user)):
    c = await _conv(cid, user, member=True)
    if c["kind"] == "direct":       # a direct chat just leaves your list until someone writes again
        await _bump(cid, add={"hidden": user["id"]})
        return {"ok": True}
    await _bump(cid, pull={"members": user["id"], "admins": user["id"]}, add={"formers": user["id"]})
    await _post(c, None, f"{user['name']} left", kind="system")
    return {"ok": True}


class Mute(BaseModel):
    muted: bool


@router.post("/team-chat/conversations/{cid}/mute")
async def mute(cid: str, body: Mute, user: dict = Depends(chat_user)):
    await _conv(cid, user, member=True)
    if body.muted:
        await _bump(cid, add={"muted": user["id"]})
    else:
        await _bump(cid, pull={"muted": user["id"]})
    return await _public(await db.chat_conversations.find_one({"id": cid}, {"_id": 0}), user["id"])


class ReadIn(BaseModel):
    seq: int


@router.post("/team-chat/conversations/{cid}/read")
async def mark_read(cid: str, body: ReadIn, user: dict = Depends(chat_user)):
    c = await _conv(cid, user, member=True)
    seq = min(int(body.seq), int(c.get("last_seq") or 0))
    if seq > int((c.get("reads") or {}).get(user["id"], 0)):
        await _bump(cid, extra={f"reads.{user['id']}": seq})
    return {"ok": True, "read_seq": max(seq, int((c.get("reads") or {}).get(user["id"], 0)))}


class MessageIn(BaseModel):
    text: str
    mentions: List[str] = Field(default_factory=list)


def _clean(text: str) -> str:
    t = (text or "").replace("\r\n", "\n").strip()
    if not t:
        raise HTTPException(status_code=400, detail="Type a message first")
    if len(t) > MAX_TEXT:
        raise HTTPException(status_code=400, detail=f"Keep a message under {MAX_TEXT} characters")
    return t


@router.post("/team-chat/conversations/{cid}/messages")
async def send(cid: str, body: MessageIn, user: dict = Depends(chat_user)):
    c = await _conv(cid, user, member=True)
    if c.get("archived"):
        raise HTTPException(status_code=400, detail="This channel is archived")
    text = _clean(body.text)
    mentions = [m for m in dict.fromkeys(body.mentions) if m in c["members"] and m != user["id"]]
    if c["kind"] == "direct" and c.get("hidden"):
        await _bump(cid, extra={"hidden": []})
    msg = await _post(c, user["id"], text, mentions=mentions)
    _alert_later(c, msg, user["name"])
    return msg


@router.put("/team-chat/messages/{mid}")
async def edit(mid: str, body: MessageIn, user: dict = Depends(chat_user)):
    m = await db.chat_messages.find_one({"id": mid}, {"_id": 0})
    if not m or m.get("deleted"):
        raise HTTPException(status_code=404, detail="Message not found")
    c = await _conv(m["conversation_id"], user, member=True)
    if m["author_id"] != user["id"] or m["kind"] != "text":
        raise HTTPException(status_code=403, detail="You can only edit your own messages")
    text = _clean(body.text)
    mentions = [x for x in dict.fromkeys(body.mentions) if x in c["members"] and x != user["id"]]
    rev = await _next()
    await db.chat_messages.update_one({"id": mid}, {"$set": {"text": text, "mentions": mentions, "edited_at": _now(), "rev": rev}})
    if int(c.get("last_seq") or 0) == m["seq"]:
        await _bump(c["id"], extra={"last_text": text[:140]})
    _wake()
    return await db.chat_messages.find_one({"id": mid}, {"_id": 0})


@router.delete("/team-chat/messages/{mid}")
async def delete(mid: str, user: dict = Depends(chat_user)):
    m = await db.chat_messages.find_one({"id": mid}, {"_id": 0})
    if not m or m.get("deleted"):
        raise HTTPException(status_code=404, detail="Message not found")
    c = await _conv(m["conversation_id"], user)
    if m.get("kind") == "task":
        raise HTTPException(status_code=400, detail="Remove the task itself (from its ⋯ menu) and the card goes with it")
    if m["author_id"] != user["id"] and not _can_manage(c, user):
        raise HTTPException(status_code=403, detail="You can only delete your own messages")
    rev = await _next()
    await db.chat_messages.update_one({"id": mid}, {"$set": {"text": "", "mentions": [], "meeting": None, "deleted": True, "rev": rev}})
    if int(c.get("last_seq") or 0) == m["seq"]:
        await _bump(c["id"], extra={"last_text": "Message deleted"})
    _wake()
    if m["author_id"] != user["id"]:
        await log_activity(user, "chat_message_deleted", "chat", mid, f"in #{c.get('name')}")
    return {"ok": True}


class MeetingIn(BaseModel):
    provider: str = "google"
    url: Optional[str] = ""
    title: Optional[str] = ""


def meeting_link(provider: str, url: str) -> str:
    if provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail="Pick Google Meet, Zoom, Microsoft Teams, Jitsi or another link")
    if provider == "jitsi" and not (url or "").strip():
        return "https://meet.jit.si/Dotindot-" + secrets.token_urlsafe(9).replace("_", "x").replace("-", "y")
    u = (url or "").strip()
    if not PROVIDERS[provider][1].match(u):
        examples = {"google": "https://meet.google.com/abc-defg-hij", "zoom": "https://zoom.us/j/1234567890", "teams": "https://teams.microsoft.com/l/meetup-join/…",
                    "jitsi": "https://meet.jit.si/YourRoom", "other": "https://…"}
        raise HTTPException(status_code=400, detail=f"That doesn't look like a {PROVIDERS[provider][0]} link (like {examples[provider]})")
    return u


@router.post("/team-chat/conversations/{cid}/meeting")
async def start_meeting(cid: str, body: MeetingIn, user: dict = Depends(chat_user)):
    """Share a meeting link in the conversation as a card everyone can join with one tap."""
    c = await _conv(cid, user, member=True)
    if c.get("archived"):
        raise HTTPException(status_code=400, detail="This channel is archived")
    url = meeting_link(body.provider, body.url or "")
    meeting = {"provider": body.provider, "label": PROVIDERS[body.provider][0], "url": url, "title": (body.title or "").strip()[:120] or "Meeting"}
    msg = await _post(c, user["id"], f"started a {meeting['label']} meeting", kind="meeting", meeting=meeting)
    _alert_later(c, msg, user["name"])
    return msg


class PrefsIn(BaseModel):
    meeting_url: Optional[str] = None
    alerts: Optional[str] = None


def provider_of(url: str) -> Optional[str]:
    for k in ("google", "zoom", "teams", "jitsi", "other"):
        if PROVIDERS[k][1].match(url or ""):
            return k
    return None


@router.put("/team-chat/prefs")
async def save_prefs(body: PrefsIn, user: dict = Depends(chat_user)):
    s = {}
    if body.meeting_url is not None:
        u = body.meeting_url.strip()
        if u and not provider_of(u):
            raise HTTPException(status_code=400, detail="Paste your meeting link as it starts: https://…")
        s["meeting_url"] = u
    if body.alerts is not None:
        if body.alerts not in ("all", "mentions", "none"):
            raise HTTPException(status_code=400, detail="Alerts are all, mentions or none")
        s["alerts"] = body.alerts
    if s:
        await db.chat_prefs.update_one({"user_id": user["id"]}, {"$set": {"user_id": user["id"], **s}}, upsert=True)
    p = await db.chat_prefs.find_one({"user_id": user["id"]}, {"_id": 0}) or {}
    return {"meeting_url": p.get("meeting_url", ""), "meeting_provider": provider_of(p.get("meeting_url", "")), "alerts": p.get("alerts", "mentions")}


@router.get("/team-chat/search")
async def search(q: str = Query(..., min_length=2, max_length=80), user: dict = Depends(chat_user)):
    convs = {c["id"]: c for c in await db.chat_conversations.find({"members": user["id"]}, {"_id": 0, "id": 1, "kind": 1, "name": 1, "members": 1}).to_list(1000)}
    rows = await db.chat_messages.find({"conversation_id": {"$in": list(convs)}, "deleted": {"$ne": True}, "kind": "text",
                                        "text": {"$regex": re.escape(q.strip()), "$options": "i"}}, {"_id": 0}).sort("seq", -1).to_list(40)
    return [{"id": m["id"], "conversation_id": m["conversation_id"], "seq": m["seq"], "author_id": m["author_id"], "text": m["text"][:240],
             "created_at": m["created_at"]} for m in rows]
