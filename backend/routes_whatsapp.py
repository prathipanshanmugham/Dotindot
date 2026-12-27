"""v4.8 WhatsApp: the chats with our number, who may ask Dot there, and setting it up. What happens with a message is in wa_chat.py.

  chats    GET /whatsapp/chats[/{id}] · POST …/{id}/messages | read | done | who | block | connect | ticket | english · GET /whatsapp/files/{message}
  people   GET /whatsapp/people · PUT /whatsapp/people[/{client}]
  set-up   GET /whatsapp · GET /whatsapp/setup · PUT /whatsapp/settings · POST /whatsapp/connect
Reading and answering: whoever manages client logins or works at the support desk; people in Sales see the chats with new people. Each only for their locations.
"""
import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

import regional
import wa_chat as w
from auth import get_current_user, log_activity
from database import db
from messaging import get_settings, whatsapp_ready
from meta_api import Elsewhere, MetaError, public_app
from permissions import has_permission, scoped_client_ids
from scope import outside, visible

router = APIRouter()
EVERYONE = ("client", "contact", "new", "team", "")


def _sees(user: dict) -> tuple:
    if has_permission(user, "client_portal", "support"):
        return EVERYONE
    if has_permission(user, "sales.pipeline"):
        return ("new",)
    raise HTTPException(status_code=403, detail="Reading WhatsApp chats needs the client login, Support or Sales pipeline permission")


def _people_only(user: dict):
    if user.get("is_agent"):
        raise HTTPException(status_code=403, detail="Writing to people on WhatsApp is for people, not AI connections")


async def _chat(user: dict, cid: str) -> dict:
    kinds = _sees(user)
    c = await db.wa_chats.find_one({"id": cid}, {"_id": 0})
    if c:
        c = await w.fresh(c)
    if not c or c.get("kind", "") not in kinds:
        raise HTTPException(status_code=404, detail="Chat not found")
    if await outside("wa_chats", c, user):
        raise HTTPException(status_code=403, detail="This belongs to a location outside your access")
    return c


def shown(phone: str) -> str:
    p = phone or ""
    return f"+91 {p[2:7]} {p[7:]}" if len(p) == 12 and p.startswith("91") else f"+{p}" if p else ""


async def _rows(chats: List[dict]) -> List[dict]:
    names = {c["id"]: c["name"] for c in await db.clients.find({"id": {"$in": [c["client_id"] for c in chats if c.get("client_id")]}}, {"_id": 0, "id": 1, "name": 1}).to_list(5000)}
    people = {u["id"]: u["name"] for u in await db.users.find({"id": {"$in": [c["taken_by"] for c in chats if c.get("taken_by")]}}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    dot = (await w.assistant.settings())["name"]
    out = []
    for c in chats:
        ours = w._team_has_it(c)
        out.append({**{k: c.get(k) for k in ("id", "kind", "client_id", "lead_id", "last_text", "last_role", "last_at", "unread", "waiting", "waiting_since", "blocked", "username", "ad")},
                    "name": c["name"], "phone": shown(c.get("phone")), "client_name": names.get(c.get("client_id"), ""), "why": w.WHY.get(c.get("waiting_why") or "", "").replace("{name}", dot) if c.get("waiting") else "",
                    "answers": "team" if ours else "dot", "taken_by": people.get(c.get("taken_by"), "") if ours else "", "until": c.get("until") if ours else None, "window": w.window(c)})
    return out


@router.get("/whatsapp")
async def overview(user: dict = Depends(get_current_user)):
    if not has_permission(user, "client_portal", "support", "sales.pipeline", "integrations"):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")
    cfg, ms = await w.settings(), await get_settings()
    reads = has_permission(user, "client_portal", "support", "sales.pipeline")
    mine = (await visible(user)).only("wa_chats", await db.wa_chats.find({"kind": {"$in": list(_sees(user))}, "blocked": {"$ne": True}}, {"_id": 0}).to_list(20000)) if reads else []
    return {"name": (await w.assistant.settings())["name"], "enabled": cfg["enabled"], "ready": whatsapp_ready(ms), "connected": bool(cfg["connected_at"]), "number": cfg["number"] or "", "display": cfg["display"] or None, "last_error": cfg["last_error"],
            "counts": {"waiting": sum(1 for c in mine if c.get("waiting")), "clients": sum(1 for c in mine if c["kind"] in ("client", "contact")), "new": sum(1 for c in mine if c["kind"] == "new"), "all": len(mine)},
            "can_read": reads, "can_let_in": has_permission(user, "client_portal") and not user.get("is_agent"), "can_set_up": has_permission(user, "integrations") and not user.get("is_agent"),
            "can_make_tickets": has_permission(user, "support")}


# ------------------------------------------------------------------ chats
@router.get("/whatsapp/chats")
async def chats(only: str = "", q: str = "", limit: int = 100, user: dict = Depends(get_current_user)):
    """only: waiting | clients | new | blocked."""
    kinds = _sees(user)
    f: dict = {"kind": {"$in": list(kinds)}, "blocked": {"$ne": True}}
    if only == "waiting":
        f["waiting"] = True
    elif only == "clients":
        f["kind"] = {"$in": [k for k in ("client", "contact") if k in kinds]}
    elif only == "new":
        f["kind"] = "new"
    elif only == "blocked":
        f["blocked"] = True
    if q.strip():
        rx, digits = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}, re.sub(r"\D", "", q)
        ids = [c["id"] for c in await db.clients.find({"name": rx}, {"_id": 0, "id": 1}).to_list(500)]
        f["$or"] = [{"name": rx}, {"username": rx}, {"client_id": {"$in": ids}}] + ([{"phone": {"$regex": digits}}] if len(digits) > 3 else [])
    rows = (await visible(user)).only("wa_chats", await db.wa_chats.find(f, {"_id": 0}).sort([("waiting", -1), ("last_at", -1)]).to_list(2000))
    return await _rows(rows[:max(1, min(limit, 300))])


@router.get("/whatsapp/chats/{cid}")
async def one(cid: str, before: str = "", user: dict = Depends(get_current_user)):
    c = await _chat(user, cid)
    rows = await db.wa_messages.find({"chat_id": cid, **({"at": {"$lt": before}} if before else {})}, {"_id": 0}).sort("at", -1).to_list(61)
    more, rows = len(rows) > 60, list(reversed(rows[:60]))
    out = (await _rows([c]))[0]
    out["messages"] = [{**{k: m.get(k) for k in ("id", "role", "type", "text", "at", "status", "error", "lang", "by_name", "reaction", "reply_to", "heard", "english", "known", "mode") if m.get(k) not in (None, "")},
                        "dir": regional.direction(m.get("lang") or ""), **({"file": {k: m["file"].get(k) for k in ("kind", "name", "size", "ext", "problem")} | {"there": bool(m["file"].get("path"))}} if m.get("file") else {})} for m in rows]
    out["more"] = more
    out["companies"] = [x["name"] for x in await db.clients.find({"id": {"$in": c.get("client_ids") or []}}, {"_id": 0, "name": 1}).sort("name", 1).to_list(50)] if len(c.get("client_ids") or []) > 1 else []
    lead = await db.leads.find_one({"id": c["lead_id"]}, {"_id": 0, "id": 1, "name": 1, "stage": 1}) if c.get("lead_id") else None
    out["lead"] = lead if lead and has_permission(user, "sales.pipeline") else None
    out["foreign"] = any((m.get("lang") or "en") != "en" and not m.get("english") for m in rows if m["role"] != "note")
    out["can_delete"] = has_permission(user, "clients.delete")
    return out


class WriteIn(BaseModel):
    text: str
    key: Optional[str] = None            # the app's own number for this message, so that it isn't sent twice


@router.post("/whatsapp/chats/{cid}/messages")
async def write(cid: str, body: WriteIn, user: dict = Depends(get_current_user)):
    _people_only(user)
    c = await _chat(user, cid)
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write a message first")
    if len(text) > 4000:
        raise HTTPException(status_code=400, detail="WhatsApp takes at most 4,000 characters in one message")
    if c.get("blocked"):
        raise HTTPException(status_code=400, detail="This number is blocked. Unblock it to write.")
    if not w.window(c)["open"]:
        raise HTTPException(status_code=400, detail="WhatsApp lets us write freely only within 24 hours of their last message. Write to them from your own WhatsApp, or wait until they write again.")
    if body.key and await db.wa_messages.find_one({"chat_id": cid, "app_key": body.key[:60]}, {"_id": 0, "id": 1}):
        return await one(cid, user=user)
    row = await w.team_writes(c, text, user)
    if body.key:
        await db.wa_messages.update_one({"id": row["id"]}, {"$set": {"app_key": body.key[:60]}})
    if row["status"] == "failed":
        raise HTTPException(status_code=502, detail=row.get("error") or "WhatsApp didn't take the message")
    await log_activity(user, "whatsapp_answered", "client" if c.get("client_id") else "lead", c.get("client_id") or c.get("lead_id"), c["name"])
    return await one(cid, user=user)


@router.post("/whatsapp/chats/{cid}/read")
async def opened(cid: str, user: dict = Depends(get_current_user)):
    _people_only(user)
    await w.read_by_team(await _chat(user, cid))
    return {"ok": True}


@router.post("/whatsapp/chats/{cid}/done")
async def done(cid: str, user: dict = Depends(get_current_user)):
    """Nothing to answer here any more."""
    _people_only(user)
    c = await _chat(user, cid)
    await db.wa_chats.update_one({"id": cid}, {"$set": {"waiting": False, "waiting_why": "", "waiting_since": None, "unread": 0}, "$unset": {"told_at": ""}})
    if c.get("waiting"):
        await w.note(cid, f"{user['name']} marked it as done")
    return await one(cid, user=user)


class WhoIn(BaseModel):
    answers: str                         # dot | team


@router.post("/whatsapp/chats/{cid}/who")
async def who_answers(cid: str, body: WhoIn, user: dict = Depends(get_current_user)):
    _people_only(user)
    c = await _chat(user, cid)
    if body.answers not in ("dot", "team"):
        raise HTTPException(status_code=400, detail="Pick who answers here")
    ours, name = w._team_has_it(c), (await w.assistant.settings())["name"]
    if (body.answers == "team") != ours:
        team = body.answers == "team"
        await db.wa_chats.update_one({"id": cid}, {"$set": {"answers": body.answers, "until": None, "taken_by": user["id"] if team else None}})
        await w.note(cid, f"{user['name']} answers now" if team else f"{user['name']} let {name} answer again")
    return await one(cid, user=user)


class BlockIn(BaseModel):
    blocked: bool


@router.post("/whatsapp/chats/{cid}/block")
async def block(cid: str, body: BlockIn, user: dict = Depends(get_current_user)):
    _people_only(user)
    c = await _chat(user, cid)
    await db.wa_chats.update_one({"id": cid}, {"$set": {"blocked": body.blocked, **({"waiting": False, "waiting_why": "", "unread": 0} if body.blocked else {})}})
    await w.note(cid, f"{user['name']} {'blocked' if body.blocked else 'unblocked'} this number")
    await log_activity(user, "whatsapp_blocked" if body.blocked else "whatsapp_unblocked", "client" if c.get("client_id") else "lead", c.get("client_id") or c.get("lead_id"), c["name"])
    return await one(cid, user=user)


class TicketIn(BaseModel):
    subject: str
    body: str
    category: str = "other"


@router.post("/whatsapp/chats/{cid}/ticket")
async def ticket(cid: str, body: TicketIn, user: dict = Depends(get_current_user)):
    """Work that has to be followed up: a ticket on the support desk, with the conversation as a note of ours."""
    from routes_support import _add_message, _create
    _people_only(user)
    c = await _chat(user, cid)
    if not has_permission(user, "support"):
        raise HTTPException(status_code=403, detail="Making a ticket for a client needs the Support permission")
    if not c.get("client_id"):
        raise HTTPException(status_code=400, detail="Connect this chat to a client first")
    t = await _create("client", body.subject, body.body, body.category, "normal", {"type": "user", "id": user["id"], "name": user["name"], "email": user.get("email", "")}, client_id=c["client_id"], actor=user)
    said = list(reversed(await db.wa_messages.find({"chat_id": cid, "role": {"$ne": "note"}}, {"_id": 0}).sort("at", -1).to_list(12)))
    dot = (await w.assistant.settings())["name"]
    lines = [f"{c['name'] if m['role'] == 'user' else dot if m['role'] == 'assistant' else m.get('by_name') or 'We'}: {m['text'] or w.preview('', m.get('file'))}" for m in said]
    await _add_message(t, {"type": "user", "id": "assistant", "name": dot}, f"From WhatsApp ({c['name']}). Answer them there: open WhatsApp in the menu.\n\nThe conversation:\n" + "\n".join(lines), internal=True, from_team=True)
    await w.note(cid, f"{user['name']} made ticket {t['number']}: {t['subject']}")
    return {"id": t["id"], "number": t["number"]}


@router.post("/whatsapp/chats/{cid}/english")
async def in_english(cid: str, user: dict = Depends(get_current_user)):
    from routes_ai import AIUnavailable
    _people_only(user)
    chat = await _chat(user, cid)
    rows = [m for m in await db.wa_messages.find({"chat_id": cid, "role": {"$ne": "note"}, "text": {"$ne": ""}}, {"_id": 0}).sort("at", -1).to_list(40) if (m.get("lang") or "en") != "en" and not m.get("english")][:30]
    if rows:
        try:
            done_ = await w.assistant._in_english(await w.assistant.settings(), [m["text"] for m in rows], (chat or {}).get("client_id"))
        except AIUnavailable as e:
            raise HTTPException(status_code=502, detail=str(e))
        for m, text in zip(rows, done_):
            await db.wa_messages.update_one({"id": m["id"]}, {"$set": {"english": text}})
    return await one(cid, user=user)


@router.get("/whatsapp/files/{mid}")
async def file(mid: str, user: dict = Depends(get_current_user)):
    from storage import get_object
    m = await db.wa_messages.find_one({"id": mid}, {"_id": 0})
    if not m or not (m.get("file") or {}).get("path"):
        raise HTTPException(status_code=404, detail="File not found")
    await _chat(user, m["chat_id"])
    f = m["file"]
    try:
        data, _ = await asyncio.to_thread(get_object, f["path"])
    except Exception:  # noqa: BLE001 — gone from the disk, or the store doesn't answer
        raise HTTPException(status_code=404, detail="The file isn't there any more")
    inside = w.SHOWN_INSIDE.get(f.get("ext") or "")
    name = re.sub(r"[^\w.\- ]+", "", f.get("name") or "").strip() or f"whatsapp-{m['at'][:10]}.{f.get('ext') or 'bin'}"
    return Response(content=data, media_type=inside or "application/octet-stream",
                    headers={"Content-Disposition": f"{'inline' if inside else 'attachment'}; filename=\"{name.encode('ascii', 'ignore').decode() or 'file'}\"", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"})


class ConnectIn(BaseModel):
    client_id: str
    name: str = Field("", max_length=120)
    let_in: bool = True


@router.post("/whatsapp/chats/{cid}/connect")
async def connect_chat(cid: str, body: ConnectIn, user: dict = Depends(get_current_user)):
    """"This is Vimal of Serene Soul Hut": the number goes onto the client, and (let_in) Dot may answer there. The lead made for the chat goes, if nobody worked on it."""
    _people_only(user)
    if not has_permission(user, "client_portal"):
        raise HTTPException(status_code=403, detail="Letting somebody in needs the permission to manage client logins")
    c = await _chat(user, cid)
    client = await _client(user, body.client_id)
    name = " ".join((body.name or c["name"]).split())[:120]
    if c.get("phone") and not any(p["phone"] == c["phone"] for p in w.people_of(client)):
        await db.clients.update_one({"id": client["id"]}, {"$push": {"contacts": {"name": name, "email": "", "phone": f"+{c['phone']}", "role": ""}}})
    if body.let_in:
        await _let(client["id"], {"phone": c.get("phone") or "", "user_id": c.get("user_id") or "", "name": name}, True, user)
    lead = await db.leads.find_one({"id": c["lead_id"]}) if c.get("lead_id") else None
    if lead and lead.get("via") == "whatsapp" and lead["stage"] == "new" and not await db.lead_activities.count_documents({"lead_id": lead["id"]}) and not await db.billing_docs.count_documents({"lead_id": lead["id"]}):
        from routes_records import hard_delete
        await hard_delete("leads", lead, user, action="lead_deleted")
        await db.wa_chats.update_one({"id": cid}, {"$set": {"lead_id": None}})
    # while their number is hidden, the chat itself remembers which client it belongs to
    known = {"name": name, "client_id": client["id"], "branch_id": None, "linked": None if c.get("phone") else client["id"]}
    await w._know({**c, **known}, await w.who_writes({**c, **known}))
    await db.wa_chats.update_one({"id": cid}, {"$set": known})
    await w.note(cid, f"{user['name']} connected this chat to {client['name']}" + (" and let them ask" if body.let_in else ""))
    await w.go_on(await db.wa_chats.find_one({"id": cid}, {"_id": 0}))
    await log_activity(user, "whatsapp_connected", "client", client["id"], f"{name} · {client['name']}")
    return await one(cid, user=user)


# ------------------------------------------------------------------ who may ask
async def _client(user: dict, client_id: str) -> dict:
    allowed = await scoped_client_ids(user)
    c = await db.clients.find_one({"id": client_id}, w.CLIENT)
    if not c:
        raise HTTPException(status_code=404, detail="Client not found")
    if allowed is not None and client_id not in allowed:
        raise HTTPException(status_code=403, detail="This client belongs to a location outside your access")
    return c


async def _let(client_id: str, who: dict, on: bool, user: dict) -> None:
    same = {"phone": who["phone"]} if who["phone"] else {"user_id": who["user_id"]}
    await db.clients.update_one({"id": client_id}, {"$pull": {"wa_people": same}})
    if on:
        await db.clients.update_one({"id": client_id}, {"$push": {"wa_people": {"phone": who["phone"], "user_id": who["user_id"], "name": who["name"], "by": user["name"], "at": datetime.now(timezone.utc).isoformat()}}})


def _listed(c: dict, off_for: list) -> dict:
    let = c.get("wa_people") or []
    on = {e["phone"]: e for e in let if e.get("phone")}
    people = [{**p, "shown": shown(p["phone"]), "on": p["phone"] in on, "by": (on.get(p["phone"]) or {}).get("by") or ""} for p in w.people_of(c)]
    hidden = [{"user_id": e["user_id"], "name": e.get("name") or "Somebody", "on": True, "by": e.get("by") or ""} for e in let if not e.get("phone") and e.get("user_id")]
    return {"id": c["id"], "name": c["name"], "off": c["id"] in off_for, "language": w.assistant.home_of(c) or "en", "people": people, "hidden": hidden}


@router.get("/whatsapp/people")
async def people(user: dict = Depends(get_current_user)):
    if not has_permission(user, "client_portal", "support"):
        raise HTTPException(status_code=403, detail="This needs the client login permission")
    allowed, ac = await scoped_client_ids(user), await w.assistant.settings()
    rows = await db.clients.find({} if allowed is None else {"id": {"$in": allowed}}, w.CLIENT).sort("name", 1).to_list(20000)
    return [_listed(c, ac["off_for"]) for c in rows]


class PersonIn(BaseModel):
    phone: str = ""
    user_id: str = ""
    on: bool = True
    everyone: bool = False


@router.put("/whatsapp/people/{client_id}")
async def let_in(client_id: str, body: PersonIn, user: dict = Depends(get_current_user)):
    if not has_permission(user, "client_portal") or user.get("is_agent"):
        raise HTTPException(status_code=403, detail="Letting somebody in needs the permission to manage client logins")
    c = await _client(user, client_id)
    if body.everyone:
        for p in w.people_of(c):
            await _let(client_id, {"phone": p["phone"], "user_id": "", "name": p["name"]}, body.on, user)
        what = "everyone"
    else:
        digits = re.sub(r"\D", "", body.phone)
        p = next((p for p in w.people_of(c) if p["phone"] == digits), None)
        if body.on and not p:
            raise HTTPException(status_code=400, detail="Add this number to one of the client's contacts first")
        if not digits and not body.user_id:
            raise HTTPException(status_code=400, detail="Say who")
        await _let(client_id, {"phone": digits, "user_id": body.user_id, "name": (p or {}).get("name") or ""}, body.on, user)
        what = (p or {}).get("name") or shown(digits) or "somebody"
    if body.on:
        await w.let_in_now([client_id])
    await log_activity(user, "whatsapp_let_in" if body.on else "whatsapp_let_out", "client", client_id, f"{what} · {c['name']}")
    return _listed(await _client(user, client_id), (await w.assistant.settings())["off_for"])


class EveryoneIn(BaseModel):
    client_ids: List[str]


@router.put("/whatsapp/people")
async def let_all_in(body: EveryoneIn, user: dict = Depends(get_current_user)):
    """Everybody with a number, at these clients."""
    if not has_permission(user, "client_portal") or user.get("is_agent"):
        raise HTTPException(status_code=403, detail="Letting somebody in needs the permission to manage client logins")
    n = 0
    for cid in body.client_ids[:2000]:
        c = await _client(user, cid)
        have = {e.get("phone") for e in c.get("wa_people") or []}
        for p in w.people_of(c):
            if p["phone"] not in have:
                await _let(cid, {"phone": p["phone"], "user_id": "", "name": p["name"]}, True, user)
                n += 1
    if n:
        await w.let_in_now(body.client_ids[:2000])
        await log_activity(user, "whatsapp_let_in", "client", None, f"{n} people")
    return {"added": n}


# ------------------------------------------------------------------ set-up
def _may_set_up(user: dict):
    if not has_permission(user, "integrations") or user.get("is_agent"):
        raise HTTPException(status_code=403, detail="Setting up WhatsApp needs Messages & payments access")


@router.get("/whatsapp/setup")
async def setup(user: dict = Depends(get_current_user)):
    from routes_ai import pick_provider, who_can_hear
    from locations_util import branch_names
    _may_set_up(user)
    cfg, ms = await w.settings(), await get_settings()
    wa = ms["whatsapp"]
    owners = [{"id": u["id"], "name": u["name"]} for u in await db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0}).sort("name", 1).to_list(2000) if has_permission(u, "sales.pipeline")]
    return {"settings": {k: cfg[k] for k in w.DEFAULTS}, "number": {"id": bool(wa["phone_number_id"]), "token": bool(wa.get("token_enc")), "business": bool(wa.get("business_id")), "on": bool(wa["enabled"])}, "ready": whatsapp_ready(ms),
            "display": cfg["display"], "connected_at": cfg["connected_at"], "last_error": cfg["last_error"], "meta": await public_app(), "sent_this_month": await w.sent_this_month(),
            "ai": bool(await pick_provider((await w.assistant.settings())["provider"])), "hears": bool(await who_can_hear()), "owners": owners, "branches": [{"id": k, "name": v} for k, v in (await branch_names()).items()]}


class SetupIn(BaseModel):
    enabled: Optional[bool] = None
    new_people: Optional[str] = None
    voice: Optional[bool] = None
    quiet_hours: Optional[int] = Field(None, ge=0, le=168)
    lead_owner: Optional[str] = None
    lead_branch: Optional[str] = None


@router.put("/whatsapp/settings")
async def save(body: SetupIn, user: dict = Depends(get_current_user)):
    from locations_util import valid_branch
    _may_set_up(user)
    d = body.model_dump(exclude_unset=True)
    if d.get("new_people") is not None and d["new_people"] not in w.NEW_PEOPLE:
        raise HTTPException(status_code=400, detail="Pick what new people get")
    if d.get("enabled") and not whatsapp_ready(await get_settings()):
        raise HTTPException(status_code=400, detail="Connect the WhatsApp number first (Settings → Messages & payments)")
    if d.get("lead_owner") and not await db.users.find_one({"id": d["lead_owner"], "is_active": {"$ne": False}}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="Pick somebody of the team")
    if d.get("lead_branch"):
        d["lead_branch"] = await valid_branch(d["lead_branch"])
    if d:
        await db.settings.update_one({"id": "whatsapp_chat"}, {"$set": {"id": "whatsapp_chat", **{k: (v or None) if k in ("lead_owner", "lead_branch") else v for k, v in d.items() if v is not None or k in ("lead_owner", "lead_branch")}}}, upsert=True)
        await log_activity(user, "whatsapp_settings", "settings", "whatsapp_chat", "switched on" if d.get("enabled") else "switched off" if d.get("enabled") is False else "settings")
    return await setup(user)


class ReplaceIn(BaseModel):
    replace: bool = False


@router.post("/whatsapp/connect")
async def connect(body: ReplaceIn, user: dict = Depends(get_current_user)):
    _may_set_up(user)
    try:
        await w.connect(body.replace)
    except Elsewhere as e:
        raise HTTPException(status_code=409, detail=e.text)
    except MetaError as e:
        raise HTTPException(status_code=400, detail=e.text)
    await log_activity(user, "whatsapp_connected", "settings", "whatsapp_chat", "messages to our number come here")
    return await setup(user)
