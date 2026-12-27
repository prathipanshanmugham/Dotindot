"""v4.8 Dot on WhatsApp: a client writes to our number and gets an answer about their own account, without signing in.

Who is writing?  WhatsApp vouches for the number (Meta signs what it sends us), and our own records say whose number it is:
  client    a client's contact who was let in under "Who can ask": Dot answers from that client's records, with the rules of the client login
  contact   a client's contact who wasn't let in: "our team will answer you here", and the team is told
  new       a number we don't know: a lead in Sales → Pipeline, a greeting (with an AI key a talk about what we do), and the team is told
  team      one of us: a hint how to try it
The number has to be on that client every time: take it off the contact, and the answers stop.

Who answers?  Dot, until somebody of the team writes in the chat. Then Dot keeps quiet there for the hours in the settings, or until the chat is handed back.
What Dot can't answer goes to the team by itself: they have already written to us, so nobody is asked "shall I send this to the team?".

WhatsApp's rules: free text only within 24 hours of their last message (window). Meta may send the same message twice, so each is kept once (wamid).
Every message is kept first and answered after that (todo), so a restart in between loses nothing (pick_up).

wa_chats     one per person: phone, user_id (Meta's own number for somebody who hides theirs), name, kind, client_id, lead_id, who answers, what waits for us
wa_messages  chat_id, wamid, role user | assistant | team | note, text, file, status sent | delivered | read | failed
"""
import asyncio
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from pymongo.errors import DuplicateKeyError

import regional
import routes_portal_assistant as assistant
from clock import ist_day, ist_span, ist_today
from database import db
from meta_api import GRAPH, MetaError, graph, in_words, listen
from messaging import get_settings, notify, users_with, wa_number, whatsapp_post, whatsapp_ready
from new_leads import arrived, number_pattern, who_hears

log = logging.getLogger(__name__)

DEFAULTS = {"enabled": False, "new_people": "answer", "voice": True, "quiet_hours": 12, "lead_owner": None, "lead_branch": None}
NEW_PEOPLE = ("answer", "greet", "off")
PAUSE = float(os.environ.get("WA_PAUSE") or 3)       # people send "hi", "bill" and "evlo?" as three messages: wait until they pause, then answer once
WINDOW = timedelta(hours=24)
TOO_OLD = timedelta(hours=6)                         # Meta kept it for us while we were away: a person looks at it instead of a late automatic answer
AN_HOUR, A_DAY = 30, 120                             # answers to one person: two machines writing to each other stop here
REMEMBERS, DAYS = 12, 7                              # messages of the chat the AI gets to read
MEDIA = {"image": "Photo", "video": "Video", "audio": "Voice message", "document": "Document", "sticker": "Sticker"}
FILE_MOST = 25 * 1024 * 1024
HEAR_MOST = 5 * 1024 * 1024
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac", "audio/amr": "amr", "video/mp4": "mp4",
       "video/3gpp": "3gp", "application/pdf": "pdf", "text/plain": "txt", "text/csv": "csv", "application/msword": "doc", "application/vnd.ms-excel": "xls", "application/vnd.ms-powerpoint": "ppt",
       "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
       "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx", "application/zip": "zip"}
SHOWN_INSIDE = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "ogg": "audio/ogg", "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "mp4": "video/mp4", "3gp": "video/3gpp"}
WHY = {"asked": "{name} couldn't answer this", "person": "Wants to talk to you", "file": "Sent a file", "voice": "Sent a voice message", "contact": "Isn't let in yet", "before": "Asked before they were let in", "new": "New person", "message": "Wrote again",
       "off": "{name} is off here", "late": "Came in while the app was away", "trouble": "Something went wrong with the answer", "not_sent": "An answer couldn't be sent", "loop": "Many messages in a short time", "other": "Sent something this app can't show"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _when(iso) -> datetime:
    try:
        d = datetime.fromisoformat(str(iso))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime(2000, 1, 1, tzinfo=timezone.utc)


def _ago(iso) -> timedelta:
    return datetime.now(timezone.utc) - _when(iso)


async def settings() -> dict:
    d = await db.settings.find_one({"id": "whatsapp_chat"}, {"_id": 0}) or {}
    return {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS and v is not None}, **{k: d.get(k) for k in ("number", "display", "connected_at", "last_error")}}


# ------------------------------------------------------------------ whose number is this?
def numbers_in(text) -> List[str]:
    """"98422 12345 / +91 98433 54321" → both, the way WhatsApp writes them."""
    out: List[str] = []
    for part in re.split(r"[,;/|\n&]|\bor\b|\band\b", str(text or "")):
        n = wa_number(part)
        if n and n not in out:
            out.append(n)
    return out


def people_of(c: dict) -> List[dict]:
    """The people of a client who can be reached on WhatsApp: [{phone, name, role}]."""
    out: Dict[str, dict] = {}
    for x in c.get("contacts") or []:
        if isinstance(x, dict):
            for n in numbers_in(x.get("phone")):
                out.setdefault(n, {"phone": n, "name": (x.get("name") or "").strip(), "role": (x.get("role") or "").strip()})
    for n in numbers_in((c.get("billing") or {}).get("phone")):
        out.setdefault(n, {"phone": n, "name": "", "role": "Bills"})
    return list(out.values())


def _lets_in(e: dict, phone: str, user_id: str, there: dict) -> bool:
    if e.get("phone"):
        return e["phone"] in there and (e["phone"] == phone or bool(user_id and e.get("user_id") == user_id))
    return bool(user_id and e.get("user_id") == user_id)                   # somebody who hides their number, let in by hand from their chat


CLIENT = {"_id": 0, "id": 1, "name": 1, "state": 1, "billing": 1, "contacts": 1, "wa_people": 1, "branch_id": 1, "account_manager_id": 1}


async def who_is(phone: str, user_id: str) -> dict:
    """{may: clients they can ask about, knows: clients whose contact they are, person: their name there, colleague}"""
    ways = ([{"contacts.phone": number_pattern(phone)}, {"billing.phone": number_pattern(phone)}] if phone else []) + ([{"wa_people.user_id": user_id}] if user_id else [])
    may, knows, person = [], [], None
    for c in await db.clients.find({"$or": ways}, CLIENT).sort("name", 1).to_list(100) if ways else []:
        there = {p["phone"]: p for p in people_of(c)}
        let = next((e for e in c.get("wa_people") or [] if _lets_in(e, phone, user_id, there)), None)
        me = there.get(phone) or there.get((let or {}).get("phone") or "") or ({"name": let.get("name") or "", "role": ""} if let else None)
        if not me:
            continue                                                       # the digits only looked alike
        (may if let else knows).append(c)
        if me.get("name") and not person:
            person = me["name"]
        if let and phone and user_id and let.get("phone") == phone and let.get("user_id") != user_id:      # so they are known later too, when WhatsApp hides the number
            await db.clients.update_one({"id": c["id"], "wa_people.phone": phone}, {"$set": {"wa_people.$.user_id": user_id}})
    colleague = await db.users.find_one({"phone": number_pattern(phone), "is_active": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1}) if phone and not may and not knows else None
    return {"may": may, "knows": knows, "person": person, "colleague": colleague}


async def who_writes(chat: dict) -> dict:
    """who_is, and for a chat that somebody connected by hand: that client, also while WhatsApp hides the person's number."""
    who = await who_is(chat.get("phone") or "", chat.get("user_id") or "")
    if chat.get("linked") and not who["may"] and not who["knows"]:
        c = await db.clients.find_one({"id": chat["linked"]}, CLIENT)
        if c:
            who["knows"], who["person"] = [c], chat["name"]
    return who


# ------------------------------------------------------------------ news from Meta
async def take_in(value: dict) -> None:
    """One piece of news from WhatsApp: messages people wrote, and what became of ours."""
    ours = (await get_settings())["whatsapp"]["phone_number_id"]
    if not ours or str((value.get("metadata") or {}).get("phone_number_id") or "") != ours:
        return                                                             # another number of the same account
    for s in value.get("statuses") or []:
        await _became(s)
    for m in value.get("messages") or []:
        try:
            await _keep(m, [p for p in value.get("contacts") or [] if isinstance(p, dict)])
        except DuplicateKeyError:
            pass                                                           # Meta sends it again when it isn't sure that it arrived
        except (AttributeError, KeyError, TypeError, ValueError):
            log.exception("A WhatsApp message couldn't be read (%s)", m.get("type") if isinstance(m, dict) else type(m))


RANK = {"sent": 1, "delivered": 2, "read": 3, "played": 3, "failed": 4}


async def _became(s: dict) -> None:
    """Sent, delivered, read, not delivered: for our answers here and for the reminders sent from elsewhere in the app."""
    wamid, status = str(s.get("id") or ""), str(s.get("status") or "")
    if not wamid or status not in RANK:
        return
    lower = [k for k, n in RANK.items() if n < RANK[status]]
    why = in_words((s.get("errors") or [{}])[0]).text if status == "failed" else ""
    status = "read" if status == "played" else status
    m = await db.wa_messages.find_one_and_update({"wamid": wamid, "status": {"$in": lower}}, {"$set": {"status": status, **({"error": why} if why else {})}}, {"_id": 0})
    await db.message_log.update_one({"wamid": wamid, "delivery": {"$nin": [status, "read"]}}, {"$set": {"delivery": status, **({"status": "failed", "error": why} if why else {})}})
    if m and status == "failed" and m["role"] in ("assistant", "team"):
        await _waits(m["chat_id"], "not_sent")


def _said(m: dict) -> Tuple[str, Optional[dict], str]:
    """(text, file, what they tapped) of one message."""
    kind = str(m.get("type") or "")
    b = m.get(kind) if isinstance(m.get(kind), dict) else {}
    if kind == "text":
        return str(b.get("body") or ""), None, ""
    if kind == "button":
        return str(b.get("text") or ""), None, ""
    if kind == "interactive":
        r = b.get("list_reply") or b.get("button_reply") or {}
        return str(r.get("title") or ""), None, str(r.get("id") or "")
    if kind in MEDIA:
        name = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", " ", str(b.get("filename") or "")).strip()[-120:]
        return str(b.get("caption") or ""), {"kind": kind, "media": str(b.get("id") or ""), "mime": str(b.get("mime_type") or "").split(";")[0].strip()[:100], "name": name}, ""
    if kind == "location":
        place = " · ".join(str(b[k]) for k in ("name", "address") if b.get(k))
        return f"📍 {place + ' ' if place else ''}https://maps.google.com/?q={float(b.get('latitude') or 0)},{float(b.get('longitude') or 0)}", None, ""
    if kind == "contacts":
        rows = m.get("contacts") if isinstance(m.get("contacts"), list) else []
        return "\n".join(f"👤 {(c.get('name') or {}).get('formatted_name') or ''} {', '.join(str(p.get('phone') or '') for p in c.get('phones') or [])}".strip() for c in rows[:10] if isinstance(c, dict)), None, ""
    return "", None, ""


_MAKING = asyncio.Lock()


async def _chat_for(phone: str, user_id: str, name: str, username: str) -> dict:
    async with _MAKING:
        ways = ([{"phone": phone}] if phone else []) + ([{"user_id": user_id}] if user_id else [])
        rows = await db.wa_chats.find({"$or": ways}, {"_id": 0}).to_list(5)
        chat = next((r for r in rows if phone and r.get("phone") == phone), rows[0] if rows else None)
        seen = {k: v for k, v in {"phone": phone, "user_id": user_id, "profile": name, "username": username}.items() if v}
        if chat:
            if any(chat.get(k) != v for k, v in seen.items()):
                await db.wa_chats.update_one({"id": chat["id"]}, {"$set": seen})
            return {**chat, **seen}
        chat = {"id": str(uuid.uuid4()), "phone": phone, "user_id": user_id, "profile": name, "username": username, "name": name or username or (f"+{phone}" if phone else "Somebody"), "kind": "", "client_id": None,
                "lead_id": None, "branch_id": None, "answers": "dot", "until": None, "taken_by": None, "waiting": False, "waiting_since": None, "waiting_why": "", "unread": 0, "asked": 0, "blocked": False,
                "lang": "", "last_in_at": None, "last_at": now(), "last_text": "", "last_role": "", "created_at": now(), "updated_at": now()}
        await db.wa_chats.insert_one(dict(chat))
        return chat


def preview(text: str, file: Optional[dict]) -> str:
    what = MEDIA.get((file or {}).get("kind"), "")
    return " · ".join(x for x in (what, " ".join((text or (file or {}).get("name") or "").split())) if x)[:140]


async def _keep(m: dict, people: List[dict]) -> None:
    kind, wamid = str(m.get("type") or ""), str(m.get("id") or "")[:250]
    phone, uid = re.sub(r"\D", "", str(m.get("from") or ""))[:15], str(m.get("from_user_id") or "")[:140]
    if not wamid or not (phone or uid) or m.get("group_id"):
        return
    if kind == "reaction":
        r = m.get("reaction") or {}
        await db.wa_messages.update_one({"wamid": str(r.get("message_id") or "-")}, {"$set": {"reaction": str(r.get("emoji") or "")[:16]}})
        return
    if kind == "system":                                                   # they changed their number: the new one is let in once it is on the client's contact
        chat = await db.wa_chats.find_one({"$or": ([{"phone": phone}] if phone else []) + ([{"user_id": uid}] if uid else [])}, {"_id": 0, "id": 1})
        if chat:
            await note(chat["id"], "WhatsApp says: " + (" ".join(str((m.get("system") or {}).get("body") or "They changed their number").split())[:200]), wamid=wamid)
        return
    if await db.wa_messages.find_one({"wamid": wamid}, {"_id": 0, "id": 1}):
        return
    card = next((p for p in people if (phone and p.get("wa_id") == m.get("from")) or (uid and p.get("user_id") == uid)), people[0] if len(people) == 1 else {})
    profile = card.get("profile") or {}
    chat = await _chat_for(phone, uid, " ".join(str(profile.get("name") or "").split())[:80], str(profile.get("username") or "")[:60])
    if chat.get("blocked"):
        return
    text, file, picked = _said(m)
    text = assistant._without_cards(text.replace("\x00", "").strip())[:4000]
    sent = str(m.get("timestamp") or "")
    sent_at = datetime.fromtimestamp(int(sent), timezone.utc).isoformat() if re.fullmatch(r"\d{9,11}", sent) else now()
    sent_at = min(sent_at, now())
    row = {"id": str(uuid.uuid4()), "chat_id": chat["id"], "wamid": wamid, "role": "user", "type": kind, "text": text, "at": now(), "sent_at": sent_at, "todo": True, "client_id": None,
           **({"file": file} if file else {}), **({"picked": picked[:100]} if picked else {}), **await _reply_to(m.get("context") or {})}
    await db.wa_messages.insert_one(dict(row))
    ad, first = m.get("referral") if isinstance(m.get("referral"), dict) else None, not chat.get("last_in_at")
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"last_in_at": max(sent_at, chat.get("last_in_at") or ""), "last_at": row["at"], "last_text": preview(text, file) or "…", "last_role": "user", "updated_at": row["at"],
                                                               **({"ad": {"headline": str(ad.get("headline") or "")[:200], "id": str(ad.get("source_id") or "")[:60], "kind": str(ad.get("source_type") or "")[:20],
                                                                          "url": str(ad.get("source_url") or "")[:400], "at": row["at"]}} if ad and (first or not chat.get("ad")) else {})},
                                                      "$inc": {"unread": 1, "asked": 1}})
    wake(chat["id"])


async def _reply_to(context: dict) -> dict:
    """The message of ours they answered to, when it came from elsewhere in the app (a payment reminder, a form)."""
    wamid = str(context.get("id") or "")
    if not wamid:
        return {}
    ours = await db.wa_messages.find_one({"wamid": wamid}, {"_id": 0, "text": 1, "role": 1, "file": 1})
    if ours:
        return {"reply_to": {"text": preview(ours.get("text") or "", ours.get("file")), "ours": ours["role"] != "user"}}
    sent = await db.message_log.find_one({"wamid": wamid}, {"_id": 0, "kind": 1, "ref_id": 1, "at": 1})
    if not sent:
        return {}
    bill = await db.billing_docs.find_one({"id": sent.get("ref_id")}, {"_id": 0, "number": 1}) if sent.get("ref_id") else None
    what = {"invoice": "Our bill", "invoice_reminder": "Our payment reminder", "reminder": "Our payment reminder", "approval": "Our question for approval", "welcome": "Our welcome form"}.get(sent.get("kind"), "Our message")
    return {"reply_to": {"text": " ".join(x for x in (what, (bill or {}).get("number") or "", f"of {regional.day('en', ist_day(sent['at']))}") if x), "ours": True}}


# ------------------------------------------------------------------ one worker for each chat, so answers come in order
_BUSY: Dict[str, asyncio.Task] = {}
_LAST: Dict[str, float] = {}


def wake(chat_id: str) -> None:
    _LAST[chat_id] = time.monotonic()
    t = _BUSY.get(chat_id)
    if t is None or t.done():
        _BUSY[chat_id] = asyncio.create_task(_look_after(chat_id))


async def _look_after(chat_id: str) -> None:
    try:
        while True:
            while (left := _LAST.get(chat_id, 0) + PAUSE - time.monotonic()) > 0:
                await asyncio.sleep(left)
            looked = time.monotonic()
            rows = await db.wa_messages.find({"chat_id": chat_id, "todo": True}, {"_id": 0}).sort("at", 1).to_list(50)
            if not rows:
                if _LAST.get(chat_id, 0) <= looked:
                    return
                continue
            try:
                await _handle(chat_id, rows)
            except Exception:  # noqa: BLE001 — whatever it was, a person sees the message
                log.exception("Answering on WhatsApp failed")
                await _waits(chat_id, "trouble")
            await db.wa_messages.update_many({"id": {"$in": [r["id"] for r in rows]}}, {"$set": {"todo": False}, "$unset": {"again": ""}})
    finally:
        _BUSY.pop(chat_id, None)
        _LAST.pop(chat_id, None)


async def pick_up() -> int:
    """Messages that were kept but not looked at yet (the app was restarted in between)."""
    before = (datetime.now(timezone.utc) - timedelta(seconds=45)).isoformat()
    ids = [i for i in await db.wa_messages.distinct("chat_id", {"todo": True, "at": {"$lt": before}}) if i not in _BUSY]
    for i in ids:
        wake(i)
    return len(ids)


def _team_has_it(chat: dict) -> bool:
    return chat.get("answers") == "team" and (not chat.get("until") or chat["until"] > now())


async def _handle(chat_id: str, rows: List[dict]) -> None:
    cfg, ms = await settings(), await get_settings()
    chat = await db.wa_chats.find_one({"id": chat_id}, {"_id": 0})
    if not chat:
        return
    for r in rows:
        if (r.get("file") or {}).get("media") and not r["file"].get("path"):
            await _fetch(r, ms)
    who = await who_writes(chat)
    chat = await _know(chat, who)
    if chat.get("answers") == "team" and not _team_has_it(chat):           # the team's turn is over: Dot is back
        await db.wa_chats.update_one({"id": chat_id}, {"$set": {"answers": "dot", "until": None, "taken_by": None}})
        chat |= {"answers": "dot", "until": None, "taken_by": None}
    if _team_has_it(chat):
        return None if all(r.get("again") for r in rows) else await _waits(chat_id, "message")      # one of us was faster than Dot
    if not cfg["enabled"]:
        if chat["kind"] == "new" and cfg["new_people"] != "off":
            await _lead(cfg, chat, rows)
        return await _waits(chat_id, "off")
    if all(_ago(r["sent_at"]) > TOO_OLD and not r.get("again") for r in rows):
        return await _waits(chat_id, "late")
    if await _too_many(chat_id):
        return await _waits(chat_id, "loop")
    if chat["kind"] == "team":
        return await _hint(chat, who["colleague"], ms)
    if chat["kind"] == "new":
        return await _new_person(cfg, ms, chat, rows)
    if chat["kind"] == "contact":
        text, files, _ = await _words_of(rows, None)
        lang = _lang(chat, text, who["knows"][0])
        if text and not files:                                             # "ok", "thank you", mostly to a reminder of ours: nobody has to answer that
            if _just_ok(text):
                return await _seen(chat)
            if len(text.split()) <= 5 and regional.subject(text, lang) == "thanks":
                await say(chat, regional.say(lang, "a_thanks"), "assistant", ms=ms, lang=lang, key="thanks")
                return await _seen(chat)
        await _say_once(chat, "wa_got", lang, ms, timedelta(hours=12))
        return await _waits(chat_id, "contact")
    await _client_asks(cfg, ms, chat, who["may"], rows)


async def _know(chat: dict, who: dict) -> dict:
    """Who it is, looked up again with every message: contacts change, and so does who may ask."""
    kind = "client" if who["may"] else "contact" if who["knows"] else "team" if who["colleague"] else "new"
    ids = [c["id"] for c in who["may"] or who["knows"]]
    sets = {"kind": kind, "client_id": chat.get("client_id") if chat.get("client_id") in ids else ids[0] if ids else None, "client_ids": ids,
            "name": who["person"] or (who["colleague"] or {}).get("name") or chat.get("said_name") or chat.get("profile") or chat.get("username") or (f"+{chat['phone']}" if chat.get("phone") else chat["name"])}
    if chat.get("client_id") not in ids:
        sets["client_at"] = None
    if ids:
        sets["branch_id"] = None                                           # it belongs where the client does
    if any(chat.get(k) != v for k, v in sets.items()):
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": sets})
    return {**chat, **sets}


async def fresh(chat: dict) -> dict:
    """The chat with who it is today: a number may have come onto a client, or left it, since they last wrote."""
    return await _know(chat, await who_writes(chat))


async def go_on(chat: dict) -> None:
    """Somebody was let in, or connected to a client. What they asked before that goes to Dot now, so they needn't ask again; if it can't, the list says why it still waits."""
    chat = await fresh(chat)
    if not chat.get("waiting") or chat.get("waiting_why") not in ("contact", "new") or chat["kind"] not in ("client", "contact"):
        return
    asked = []
    if chat["kind"] == "client" and window(chat)["open"] and not chat.get("blocked") and not _team_has_it(chat) and (await settings())["enabled"]:
        # after our last real answer: "it has arrived" and "tell us what you need" aren't one
        last = await db.wa_messages.find({"chat_id": chat["id"], "role": {"$in": ["assistant", "team"]}, "key": {"$nin": ["wa_got", "wa_new"]}}, {"_id": 0, "at": 1}).sort("at", -1).to_list(1)
        since = max((datetime.now(timezone.utc) - WINDOW).isoformat(), last[0]["at"] if last else "")
        asked = [m["id"] for m in await db.wa_messages.find({"chat_id": chat["id"], "role": "user", "at": {"$gt": since}}, {"_id": 0, "id": 1}).sort("at", -1).to_list(10)]
    if not asked:
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"waiting_why": "contact" if chat["kind"] == "contact" else "before"}})
        return
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"waiting": False, "waiting_why": "", "waiting_since": None}, "$unset": {"told_at": ""}})
    await db.wa_messages.update_many({"id": {"$in": asked}}, {"$set": {"todo": True, "again": True}})
    wake(chat["id"])


async def let_in_now(client_ids: List[str]) -> None:
    """The chats of the people who were just let in at these clients."""
    clients = await db.clients.find({"id": {"$in": client_ids}}, CLIENT).to_list(len(client_ids) or 1)
    phones = [e["phone"] for c in clients for e in c.get("wa_people") or [] if e.get("phone")]
    for chat in await db.wa_chats.find({"kind": {"$in": ["contact", "new"]}, "$or": [{"client_ids": {"$in": client_ids}}, {"phone": {"$in": phones}}]}, {"_id": 0}).to_list(5000):
        await go_on(chat)


async def _too_many(chat_id: str) -> bool:
    q = {"chat_id": chat_id, "role": "assistant"}
    return await db.wa_messages.count_documents({**q, "at": {"$gte": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}}) >= AN_HOUR or \
        await db.wa_messages.count_documents({**q, "at": {"$gte": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}}) >= A_DAY


# ------------------------------------------------------------------ what they said
OK_WORDS = {regional.norm(w) for w in """ok okay okey oki k kk okk done fine good great super nice cool noted alright sure yes yeah ya yep yup no nope hmm hm mm mmm hmmm sari seri sariya sarinka aama amam aamaa haan haa han ji
 theek thik hai acha accha achha achcha sare sarey alage avunu howdu aytu aythu aythu athe sheri hyan ache barabar changa hoi sir madam mam bro anna ji
 சரி ஓகே ஆமா ஆம் ஆமாம் சார் மேடம் ठीक है हाँ हां जी अच्छा ओके सर मैडम సరే అలాగే అవును ఓకే సార్ మేడమ్ ಸರಿ ಆಯ್ತು ಹೌದು ಓಕೆ ಸರ್ ശരി അതെ ഓകെ ഓക്കേ സർ आहे हो ঠিক আছে হ্যাঁ আচ্ছা ওকে હા ઓકે બરાબર ਠੀਕ ਹੈ ਹਾਂ ਜੀ ଠିକ୍ ଅଛି ହଁ হয় ٹھیک ہے جی ہاں اچھا""".split()}


def _just_ok(text: str) -> bool:
    """"ok", "சரி சார்", "👍": nothing to answer."""
    said = regional.norm(text).split()
    return len(said) <= 4 and all(w in OK_WORDS for w in said)


async def _words_of(rows: List[dict], cfg: Optional[dict], client_id: Optional[str] = None) -> Tuple[str, List[dict], bool]:
    """(everything they said in these messages, the files, whether a voice message couldn't be written down). cfg None: files aren't looked into."""
    said, files, unheard = [], [], False
    for r in rows:
        f = r.get("file")
        if f and f["kind"] == "audio" and cfg is not None:
            if not r.get("text"):
                r["text"] = await _hear(r, cfg, client_id)
            if not r["text"]:
                unheard = True
        elif f and f["kind"] != "sticker":
            files.append(r)
        if r.get("text"):
            said.append(r["text"])
    return "\n".join(said)[:assistant.MAX_TEXT * 2].strip(), files, unheard


async def _hear(r: dict, cfg: dict, client_id: Optional[str] = None) -> str:
    """A voice message as text: with OpenAI or Gemini connected. Otherwise the team listens to it."""
    from routes_ai import AIUnavailable, llm_hear, who_can_hear
    f = r["file"]
    if not cfg["voice"] or not f.get("path") or f.get("size", 0) > HEAR_MOST or not await who_can_hear():
        return ""
    from storage import get_object
    try:
        data, _ = await asyncio.to_thread(get_object, f["path"])
        text = assistant._without_cards(" ".join((await llm_hear(data, f["mime"], used=("voice", client_id))).split()))[:2000]
    except (AIUnavailable, OSError) as e:
        log.warning("A voice message wasn't written down: %s", e)
        await _trouble(str(e))
        return ""
    if text:
        await db.wa_messages.update_one({"id": r["id"]}, {"$set": {"text": text, "heard": True}})
        await db.wa_chats.update_one({"id": r["chat_id"]}, {"$set": {"last_text": preview(text, f)}})
    return text


async def _fetch(r: dict, ms: dict) -> None:
    """Meta keeps a file only for a while, so it is brought here at once."""
    import httpx
    from auth import decrypt_secret
    from storage import APP_NAME, put_object
    f, w = r["file"], ms["whatsapp"]
    if not whatsapp_ready(ms) or not f["media"]:
        return
    token = decrypt_secret(w["token_enc"])
    try:
        info = await graph("GET", f["media"], token, params={"phone_number_id": w["phone_number_id"]})
        url = urlparse(str(info.get("url") or ""))
        home = urlparse(GRAPH)
        if not ((url.scheme == "https" and re.search(r"(^|\.)(fbsbx\.com|facebook\.com|whatsapp\.net)$", url.hostname or "")) or (url.scheme, url.netloc) == (home.scheme, home.netloc)):
            raise MetaError("Meta gave an address for the file that isn't Meta's")
        if int(info.get("file_size") or 0) > FILE_MOST:
            raise MetaError("The file is too large to keep (more than 25 MB)")
        data = bytearray()
        async with httpx.AsyncClient(timeout=60) as cx, cx.stream("GET", str(info["url"]), headers={"Authorization": f"Bearer {token}"}) as res:
            if res.status_code >= 300:
                raise MetaError(f"The file couldn't be fetched ({res.status_code})")
            async for part in res.aiter_bytes():
                data += part
                if len(data) > FILE_MOST:
                    raise MetaError("The file is too large to keep (more than 25 MB)")
        mime = f["mime"] or str(info.get("mime_type") or "").split(";")[0]
        ext = EXT.get(mime) or "bin"
        kept = await asyncio.to_thread(put_object, f"{APP_NAME}/whatsapp/{r['chat_id']}/{r['id']}.{ext}", bytes(data), mime or "application/octet-stream")
        more = {"path": kept["path"], "size": len(data), "mime": mime, "ext": ext}
    except (MetaError, httpx.HTTPError, OSError) as e:
        more = {"problem": getattr(e, "text", "") or "The file couldn't be fetched"}
        log.warning("A WhatsApp file wasn't fetched: %s", e)
    r["file"] = {**f, **more}
    await db.wa_messages.update_one({"id": r["id"]}, {"$set": {"file": r["file"]}})


# ------------------------------------------------------------------ a client asks
def _lang(chat: dict, text: str, client: Optional[dict] = None) -> str:
    heard = regional.detect(text or "", chat.get("lang") or "", assistant.home_of(client) if client else "")
    code = heard.code if heard else chat.get("lang") or ""
    return code if code in regional.LANGS else "en"


def _which(may: List[dict], chat: dict, rows: List[dict], text: str) -> Tuple[Optional[dict], str]:
    """(the company this is about or None, the question). Somebody may run several of our clients."""
    asked = (chat.get("choosing") or {}).get("text") or ""
    if len(may) == 1:
        return may[0], text
    tapped = next((str(r["picked"])[7:] for r in reversed(rows) if str(r.get("picked") or "").startswith("client:")), "")
    one = next((c for c in may if c["id"] == tapped), None)
    n = re.fullmatch(r"(\d{1,2})[.)]?", text.strip())
    if not one and asked and n and 1 <= int(n[1]) <= len(may):
        one = may[int(n[1]) - 1]
    if one:
        return one, asked or text
    said = regional.norm(text)
    named = sorted((c for c in may if regional.norm(c["name"]) and regional.norm(c["name"]) in said), key=lambda c: -len(c["name"]))
    if named:
        return named[0], asked if asked and said == regional.norm(named[0]["name"]) else text
    if chat.get("client_at") and _ago(chat["client_at"]) < timedelta(hours=12):
        return next((c for c in may if c["id"] == chat.get("client_id")), None), text
    return None, text


async def _ask_which(ms: dict, chat: dict, may: List[dict], text: str) -> None:
    lang = _lang(chat, text, may[0])
    question = regional.say(lang, "wa_which")
    if len(may) <= 3 and all(len(c["name"]) <= 20 for c in may):
        what = {"type": "button", "body": {"text": question}, "action": {"buttons": [{"type": "reply", "reply": {"id": f"client:{c['id']}", "title": c["name"]}} for c in may]}}
    elif len(may) <= 10:
        what = {"type": "list", "body": {"text": question}, "action": {"button": regional.say(lang, "wa_choose"), "sections": [{"rows": [
            {"id": f"client:{c['id']}", "title": c["name"][:24], **({"description": c["name"][:72]} if len(c["name"]) > 24 else {})} for c in may]}]}}
    else:
        what = None
    shown = question + "\n" + "\n".join(f"{i}. {c['name']}" for i, c in enumerate(may, 1))
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"choosing": {"text": text, "at": now()}, "lang": lang}})
    await say(chat, shown, "assistant", ms=ms, body={"type": "interactive", "interactive": what} if what else None, lang=lang, key="which")


async def _client_asks(cfg: dict, ms: dict, chat: dict, may: List[dict], rows: List[dict]) -> None:
    text, files, unheard = await _words_of(rows, cfg, may[0]["id"] if len(may) == 1 else chat.get("client_id"))
    client, text = _which(may, chat, rows, text)
    if any(r["type"] not in MEDIA and not r.get("text") for r in rows) and not text and not files:      # a poll, an order …: nothing this app can read
        return await _waits(chat["id"], "other")
    if not client and text and not _just_ok(text) and not files:
        return await _ask_which(ms, chat, may, text)
    client = client or may[0]
    lang = _lang(chat, text, client)
    await db.wa_messages.update_many({"id": {"$in": [r["id"] for r in rows]}}, {"$set": {"client_id": client["id"], "lang": lang}})
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"client_id": client["id"], "client_at": now(), "lang": lang}, "$unset": {"choosing": ""}})
    chat |= {"client_id": client["id"], "lang": lang}
    ac = await assistant.settings()
    if files or unheard or (not text and any(r.get("file") for r in rows)):
        if any(r["file"]["kind"] != "sticker" for r in rows if r.get("file")):
            await _say_once(chat, "wa_got", lang, ms, timedelta(minutes=30))
            await _waits(chat["id"], "voice" if unheard and not files else "file")
        return
    if client["id"] in ac["off_for"]:
        await _say_once(chat, "wa_got", lang, ms, timedelta(hours=12))
        return await _waits(chat["id"], "off")
    last = await _last_answer(chat["id"])
    if not text or _just_ok(text):
        from routes_ai import pick_provider
        if not (text and last and "?" in last["text"][-80:] and await pick_provider(ac["provider"])):      # "ok" to a question of the AI's own is an answer
            return await _seen(chat)
    about = regional.subject(text, lang)
    await _reading(ms, rows[-1]["wamid"], typing=True)
    if about in ("hello", "thanks") and len(text.split()) <= 5:
        await say(chat, regional.say(lang, f"a_{about}"), "assistant", ms=ms, lang=lang, key=about)
        return await _seen(chat)
    facts = await assistant.client_facts(client["id"])
    history = await _history(chat, [r["id"] for r in rows], client["id"])
    heard = regional.detect(text, chat.get("lang") or "", assistant.home_of(client))
    reply_to = next((r["reply_to"]["text"] for r in rows if (r.get("reply_to") or {}).get("ours")), "")
    asks = f"(answering to: {reply_to}) {text}" if reply_to else text
    out = await assistant.answer(ac, client, f"wa:{chat['id']}", chat["name"], [*history, {"role": "user", "text": asks}], "auto", lang, heard, facts=facts, whatsapp=True)
    pass_on = out["team"]
    if out["mode"] == "basic":                                             # it knows the subject, not the question: what it can't show goes to the team at once
        pass_on = not out["known"] or out["about"] in ("person", "request", "report") or (out["about"] == "team" and not facts["team"])
        out["open"] = "bills" if out["open"] == "billing" else "approvals" if out["open"] == "overview" and facts["waiting"] else ""
        if pass_on:
            if await _say_once(chat, "wa_passed", out["lang"], ms, timedelta(minutes=30)):
                await note(chat["id"], f"{ac['name']} passed this on to you")
            return await _waits(chat["id"], "person" if out["about"] == "person" else "asked")
    lines = ([f"*{client['name']}*"] if len(may) > 1 else []) + [out["text"]] + ([regional.say(out["lang"], "check")] if out["check"] else [])
    links = await _links(client["id"], facts, out)
    r = await say(chat, "\n".join(lines) + ("\n\n" + "\n".join(links) if links else ""), "assistant", ms=ms, lang=out["lang"], key="passed" if pass_on else "", mode=out["mode"], known=out["known"])
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"lang": out["lang"]}})
    if pass_on:
        await note(chat["id"], f"{ac['name']} passed this on to you")
        return await _waits(chat["id"], "person" if out["write"] else "asked")
    if r["status"] != "failed":
        await _seen(chat)


async def _links(client_id: str, facts: dict, out: dict) -> List[str]:
    """The pages that belong to the answer, as private links: no sign-in needed."""
    from routes_reminders import public_base
    base, lines = await public_base(), []
    if out["open"] == "bills":
        named = [b for b in facts["bills"] if b["number"] in out["text"]]
        want = [b["number"] for b in named or [b for b in facts["bills"] if b["balance"] > 0] or facts["quotes"]][:3]
        docs = {d["number"]: d for d in await db.billing_docs.find({"client_id": client_id, "number": {"$in": want}, "status": {"$nin": ["draft", "cancelled"]}}, {"_id": 0, "number": 1, "share_token": 1}).to_list(10)}
        lines += [f"{n}: {base}/app/share/{docs[n]['share_token']}" for n in want if (docs.get(n) or {}).get("share_token")]
    if out["open"] == "approvals" or (out["open"] == "bills" and not lines):
        lines += [f"{w['title']}: {base}/app/approve/{w['token']}" for w in facts["waiting"][:3] if w.get("token")]
    if out["open"] == "form":
        from welcome import OPEN
        f = await db.welcome_forms.find_one({"client_id": client_id, "status": {"$in": list(OPEN)}}, {"_id": 0, "token": 1})
        lines += [f"{base}/app/welcome/{f['token']}"] if f else []
    return lines


async def _history(chat: dict, but: List[str], client_id: Optional[str]) -> List[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat()
    rows = await db.wa_messages.find({"chat_id": chat["id"], "role": {"$in": ["user", "assistant", "team"]}, "at": {"$gte": since}, "id": {"$nin": but}, "key": {"$ne": "which"}, "status": {"$ne": "failed"},
                                      "client_id": {"$in": [None, client_id]}, "text": {"$ne": ""}}, {"_id": 0, "role": 1, "text": 1, "lang": 1}).sort("at", -1).to_list(REMEMBERS)
    return [{"role": "user" if r["role"] == "user" else "assistant", "text": ("(our team) " if r["role"] == "team" else "") + r["text"], "lang": r.get("lang") or ""} for r in reversed(rows)]


async def _last_answer(chat_id: str) -> Optional[dict]:
    rows = await db.wa_messages.find({"chat_id": chat_id, "role": {"$in": ["assistant", "team"]}}, {"_id": 0, "text": 1, "at": 1, "key": 1}).sort("at", -1).to_list(1)
    return rows[0] if rows else None


# ------------------------------------------------------------------ somebody new
async def _lead(cfg: dict, chat: dict, rows: List[dict]) -> Optional[dict]:
    """The lead of this chat: made with the first message (or the open one with this number), its note kept up to date with the conversation."""
    lead = await db.leads.find_one({"id": chat["lead_id"]}, {"_id": 0}) if chat.get("lead_id") else None
    if chat.get("lead_id") and not lead:
        return None                                                        # somebody deleted it: it isn't made again
    said = await db.wa_messages.find({"chat_id": chat["id"], "role": {"$in": ["user", "assistant", "team"]}}, {"_id": 0, "role": 1, "text": 1, "file": 1}).sort("at", 1).to_list(60)
    who = {"user": chat["name"], "assistant": (await assistant.settings())["name"], "team": "We"}
    ad = chat.get("ad") or {}
    notes = "\n".join(["Wrote on WhatsApp" + (f", after the {ad.get('kind') or 'ad'} “{ad['headline']}”" if ad.get("headline") else ", after one of our ads" if ad else "") + "." + ("" if chat.get("phone") else " WhatsApp hides their number, so answer them in the chat."), "",
                       *[f"{who[m['role']]}: {m['text'] or preview('', m.get('file'))}" for m in said]])[:6000]
    if not lead:
        r = await arrived({"name": chat["name"], "phone": f"+{chat['phone']}" if chat.get("phone") else "", "notes": notes}, via="whatsapp", source="ads" if ad else "whatsapp",
                          by="WhatsApp", owner_id=cfg["lead_owner"], branch_id=cfg["lead_branch"], extra={"campaign": ad["headline"]} if ad.get("headline") else None, tell=False)
        lead = await db.leads.find_one({"id": r["id"]}, {"_id": 0})
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"lead_id": r["id"], "branch_id": lead.get("branch_id"), "lead_note": notes if r["new"] else ""}})
        chat |= {"lead_id": r["id"], "branch_id": lead.get("branch_id"), "lead_note": notes if r["new"] else ""}
    elif chat.get("lead_note") and lead.get("notes") == chat["lead_note"] and notes != lead["notes"]:      # as long as nobody changed the note by hand
        await db.leads.update_one({"id": lead["id"]}, {"$set": {"notes": notes, "updated_at": now()}})
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"lead_note": notes}})
        chat["lead_note"] = notes
    return lead


async def _new_person(cfg: dict, ms: dict, chat: dict, rows: List[dict]) -> None:
    text, files, unheard = await _words_of(rows, cfg)
    lang = _lang(chat, text)
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"lang": lang}})
    chat["lang"] = lang
    if cfg["new_people"] == "off":
        return await _waits(chat["id"], "new")
    lead = await _lead(cfg, chat, rows)
    if text and _just_ok(text) and await _last_answer(chat["id"]):
        return await _seen(chat)
    said = None
    if cfg["new_people"] == "answer" and text and not files and not unheard:
        await _reading(ms, rows[-1]["wamid"], typing=True)
        said = await _talk(chat, rows, text)
    if said:
        await say(chat, said, "assistant", ms=ms, lang=lang, mode="ai")
    elif not files and not unheard:
        from routes_billing import company_profile
        co = await company_profile()
        await _say_once(chat, "wa_new", lang, ms, timedelta(days=2), company=co.get("trade_name") or co.get("legal_name") or "Dotindot Creative")
    else:
        await _say_once(chat, "wa_got", lang, ms, timedelta(minutes=30))
    if lead:
        await _lead(cfg, chat, rows)
    await _waits(chat["id"], "new")


async def _talk(chat: dict, rows: List[dict], text: str) -> str:
    """With an AI key: the website's assistant, about what we do. It only knows what the website says, and nothing about any client."""
    from routes_ai import pick_provider
    from routes_chat import _ai, _settings
    web = await _settings()
    if not await pick_provider(web.get("provider") or ""):
        return ""
    history = await _history(chat, [r["id"] for r in rows], None)
    s = {"channel": "whatsapp", "messages": [*history, {"role": "user", "text": text}], "lead": {**(chat.get("about") or {}), "name": chat["name"], "phone": f"+{chat['phone']}" if chat.get("phone") else ""}}
    out = await _ai(s, {**web, "name": (await assistant.settings())["name"]})
    if not out:
        return ""
    got = {k: v for k, v in s["lead"].items() if k in ("name", "company", "interest", "budget", "country", "timeline") and v}
    if got != {**(chat.get("about") or {}), "name": chat["name"]}:
        name = got.get("name") or chat["name"]
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"about": got, "said_name": name, "name": name}})
        fill = {"name": name, "company": got.get("company"), "service_interest": (got.get("interest") or "")[:80]}
        lead = await db.leads.find_one({"id": chat.get("lead_id")}, {"_id": 0}) if chat.get("lead_id") else None
        if lead and lead.get("via") == "whatsapp":
            better = {k: v for k, v in fill.items() if v and (not lead.get(k) or (k == "name" and lead["name"] in (chat.get("profile"), f"+{chat.get('phone')}")))}
            if better:
                await db.leads.update_one({"id": lead["id"]}, {"$set": better})
        chat |= {"about": got, "name": name}
    return out["reply"]


async def _hint(chat: dict, colleague: Optional[dict], ms: dict) -> None:
    last = await _last_answer(chat["id"])
    if not last or _ago(last["at"]) > timedelta(minutes=5):
        first = assistant._first((colleague or {}).get("name") or "")
        await say(chat, f"Hi {first}, WhatsApp works. You're writing from a team member's number, so I don't open any client's account here. To see what a client gets: put your number on a client's contact and "
                        "switch it on under WhatsApp → Who can ask.", "assistant", ms=ms, lang="en", key="hint")
    await _seen(chat)


# ------------------------------------------------------------------ sending, and telling the team
async def say(chat: dict, text: str, role: str, *, ms: Optional[dict] = None, body: Optional[dict] = None, by: Optional[dict] = None, lang: str = "", **more) -> dict:
    """Send it and keep it. role: assistant (Dot) or team."""
    ms = ms or await get_settings()
    text = text.strip()[:4000]
    to = {"to": chat["phone"]} if chat.get("phone") else {"recipient": chat["user_id"]}
    r = await whatsapp_post(ms, {"recipient_type": "individual", **to, **(body or {"type": "text", "text": {"body": text, "preview_url": False}})}) if whatsapp_ready(ms) \
        else {"ok": False, "wamid": "", "error": "WhatsApp isn't set up (Settings → Messages & payments)"}
    row = {"id": str(uuid.uuid4()), "chat_id": chat["id"], "wamid": r["wamid"] or f"none:{uuid.uuid4().hex}", "role": role, "type": "text", "text": text, "at": now(), "status": "sent" if r["ok"] else "failed",
           "client_id": chat.get("client_id"), "lang": lang, **({"error": r["error"]} if r["error"] else {}), **({"by": by["id"], "by_name": by["name"]} if by else {}), **{k: v for k, v in more.items() if v not in ("", None)}}
    await db.wa_messages.insert_one(dict(row))
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"last_at": row["at"], "last_text": preview(text, None), "last_role": role, "updated_at": row["at"]}})
    if not r["ok"]:
        await _trouble(r["error"])
        if role == "assistant":
            await _waits(chat["id"], "not_sent")
    return row


async def _say_once(chat: dict, key: str, lang: str, ms: dict, again: timedelta, **fill) -> bool:
    """A standard sentence, not again and again: once in this time. True when it was said now."""
    since = (datetime.now(timezone.utc) - again).isoformat()
    if await db.wa_messages.count_documents({"chat_id": chat["id"], "key": key, "at": {"$gte": since}}):
        return False
    await say(chat, regional.say(lang, key, **fill), "assistant", ms=ms, lang=lang, key=key)
    return True


async def note(chat_id: str, text: str, wamid: str = "") -> None:
    """Something that happened in the chat; only the team sees it."""
    await db.wa_messages.insert_one({"id": str(uuid.uuid4()), "chat_id": chat_id, "wamid": wamid or f"note:{uuid.uuid4().hex}", "role": "note", "type": "note", "text": text, "at": now(), "client_id": None})


async def _reading(ms: dict, wamid: str, typing: bool = False) -> None:
    """Two blue ticks, and "typing…" while the answer is written."""
    if whatsapp_ready(ms) and wamid and not wamid.startswith(("none:", "note:")):
        await whatsapp_post(ms, {"status": "read", "message_id": wamid, **({"typing_indicator": {"type": "text"}} if typing else {})})


async def _seen(chat: dict) -> None:
    """Dot dealt with it: nothing new for the team, unless something waited already."""
    await db.wa_chats.update_one({"id": chat["id"], "waiting": {"$ne": True}}, {"$set": {"unread": 0}})


async def _trouble(text: str) -> None:
    await db.settings.update_one({"id": "whatsapp_chat"}, {"$set": {"id": "whatsapp_chat", "last_error": {"text": text[:300], "at": now()}}}, upsert=True)


async def team_for(chat: dict) -> List[str]:
    if chat.get("taken_by"):
        return [chat["taken_by"]]
    if chat.get("client_id"):
        c = await db.clients.find_one({"id": chat["client_id"]}, {"_id": 0, "branch_id": 1, "account_manager_id": 1}) or {}
        m = c.get("account_manager_id")
        if m and await db.users.find_one({"id": m, "is_active": {"$ne": False}}, {"_id": 0, "id": 1}):
            return [m]
        return list(dict.fromkeys(await users_with("client_portal", c.get("branch_id")) + await users_with("support", c.get("branch_id"))))
    lead = await db.leads.find_one({"id": chat["lead_id"]}, {"_id": 0, "owner_id": 1, "branch_id": 1}) if chat.get("lead_id") else None
    return await who_hears((lead or {}).get("owner_id"), (lead or {}).get("branch_id"))


async def _waits(chat_id: str, why: str) -> None:
    """The team's turn: it goes to the top of the list, and the people concerned are told (not for every line of a longer message)."""
    chat = await db.wa_chats.find_one({"id": chat_id}, {"_id": 0})
    if not chat:
        return
    first = not chat.get("waiting")
    keep = chat.get("waiting_why") if chat.get("waiting") and why in ("message", "new") and chat.get("waiting_why") else why
    await db.wa_chats.update_one({"id": chat_id}, {"$set": {"waiting": True, "waiting_why": keep, **({"waiting_since": now()} if first else {}), **({"unread": 1} if first and not chat.get("unread") else {})}})
    if not first and chat.get("told_at") and _ago(chat["told_at"]) < timedelta(minutes=2):
        return
    c = await db.clients.find_one({"id": chat.get("client_id")}, {"_id": 0, "name": 1}) if chat.get("client_id") else None
    who = f"{chat['name']}, {c['name']}" if c and chat["name"] != c["name"] else chat["name"]
    last = await db.wa_messages.find({"chat_id": chat_id, "role": "user"}, {"_id": 0, "text": 1, "file": 1}).sort("at", -1).to_list(1)
    title = f"New on WhatsApp: {who}" if why == "new" and first else f"WhatsApp: {who}"
    await notify(await team_for(chat), title, preview(last[0].get("text") or "", last[0].get("file")) if last else "", f"/whatsapp?chat={chat_id}", kind="whatsapp", icon="whatsapp", topic=f"wa:{chat_id}")
    await db.wa_chats.update_one({"id": chat_id}, {"$set": {"told_at": now()}})


# ------------------------------------------------------------------ what the team does in a chat
def window(chat: dict) -> dict:
    """WhatsApp lets a business write freely for 24 hours after the person's last message."""
    end = _when(chat["last_in_at"]) + WINDOW if chat.get("last_in_at") else None
    return {"open": bool(end and end > datetime.now(timezone.utc)), "until": end.isoformat() if end else None}


async def team_writes(chat: dict, text: str, user: dict) -> dict:
    """Somebody of us answers: Dot keeps quiet in this chat for a while."""
    cfg = await settings()
    row = await say(chat, text, "team", by=user)
    if row["status"] == "failed":
        return row
    until = (datetime.now(timezone.utc) + timedelta(hours=cfg["quiet_hours"])).isoformat() if cfg["quiet_hours"] else None
    await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"answers": "team", "until": until, "taken_by": user["id"], "waiting": False, "waiting_why": "", "waiting_since": None, "unread": 0}, "$unset": {"told_at": ""}})
    if chat.get("answers") != "team":
        await note(chat["id"], f"{user['name']} answers now")
    if chat.get("kind") == "new":
        await _lead(cfg, chat, [])
    return row


async def read_by_team(chat: dict) -> None:
    """Opened by somebody: the person sees the blue ticks."""
    if chat.get("unread"):
        last = await db.wa_messages.find({"chat_id": chat["id"], "role": "user"}, {"_id": 0, "wamid": 1}).sort("at", -1).to_list(1)
        await db.wa_chats.update_one({"id": chat["id"]}, {"$set": {"unread": 0}})
        if last and window(chat)["open"]:
            await _reading(await get_settings(), last[0]["wamid"])


async def sent_this_month() -> int:
    """Our free-form messages this month: Meta counts them per number (in India the first ones of a month are free)."""
    first = ist_today().replace(day=1).isoformat()
    return await db.wa_messages.count_documents({"role": {"$in": ["assistant", "team"]}, "status": {"$ne": "failed"}, "at": ist_span(first, None)})


# ------------------------------------------------------------------ setting it up
async def connect(replace: bool = False) -> dict:
    """Everything at Meta in one go: messages to our number come to this app from now on."""
    from auth import decrypt_secret
    ms = await get_settings()
    w = ms["whatsapp"]
    if not (w["phone_number_id"] and w.get("token_enc")):
        raise MetaError("Add our WhatsApp number first: Settings → Messages & payments → WhatsApp")
    if not w.get("business_id"):
        raise MetaError("Add the WhatsApp Business Account ID too: Settings → Messages & payments → WhatsApp")
    token = decrypt_secret(w["token_enc"])
    number = await graph("GET", w["phone_number_id"], token, params={"fields": "display_phone_number,verified_name"})      # also shows that the token is good
    await listen("whatsapp_business_account", ["messages"], replace)
    await graph("POST", f"{w['business_id']}/subscribed_apps", token)
    d = {"number": re.sub(r"\D", "", str(number.get("display_phone_number") or "")), "display": {"number": str(number.get("display_phone_number") or "")[:30], "name": str(number.get("verified_name") or "")[:80]},
         "connected_at": now()}
    await db.settings.update_one({"id": "whatsapp_chat"}, {"$set": {"id": "whatsapp_chat", **d}, "$unset": {"last_error": ""}}, upsert=True)
    return d


async def purge_files() -> int:
    """Once a day: files of chats that are gone for good (not of those in the recycle bin)."""
    import json
    import shutil
    from pathlib import Path
    from storage import APP_NAME, UPLOAD_DIR
    root, n = Path(UPLOAD_DIR) / APP_NAME / "whatsapp", 0
    if not root.is_dir():
        return 0
    keep = {c["id"] for c in await db.wa_chats.find({}, {"_id": 0, "id": 1}).to_list(200000)}
    bin_ = json.dumps(await db.deleted_records.find({"coll": {"$in": ["wa_chats", "clients", "leads", "branches"]}}, {"_id": 0}).to_list(1000), default=str)
    for d in root.iterdir():
        if d.is_dir() and d.name not in keep and d.name not in bin_:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


async def ensure_indexes() -> None:
    from server import ensure_index
    await ensure_index("wa_chats", "id", unique=True)
    await ensure_index("wa_chats", "phone")
    await ensure_index("wa_chats", "user_id")
    await ensure_index("wa_chats", "client_id")
    await ensure_index("wa_chats", [("last_at", -1)])
    await ensure_index("wa_messages", "id", unique=True)
    await ensure_index("wa_messages", "wamid", unique=True)
    await ensure_index("wa_messages", [("chat_id", 1), ("at", -1)])
    await ensure_index("wa_messages", "todo")
    await ensure_index("message_log", "wamid")
