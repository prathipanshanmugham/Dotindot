"""v4.8 Somebody got in touch by himself (WhatsApp, an ad's form): one lead in Sales → Pipeline, and the right people hear about it at once.
arrived_for_client does the same for the leads we bring in for a client (Lead Flow → Client leads).

The same person again, by phone or email, while the first lead is still open: what's new is added to that lead instead of making a second one.
"""
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from clock import ist_day, ist_today
from database import db
from messaging import notify, users_with, wa_number

OPEN_STAGES = ["new", "contacted", "qualified", "proposal"]


def number_pattern(phone: str) -> dict:
    """A database filter that finds this number however somebody typed it: "+91 98422 12345", "98422-12345"."""
    return {"$regex": r"\D*".join(re.sub(r"\D", "", phone or "")[-10:]) + r"(?!\d)"}


def _text(v, most: int) -> str:
    return re.sub(r"[ \t]+", " ", str(v if v is not None and not isinstance(v, (dict, list)) else "")).strip()[:most]


async def who_hears(owner_id: Optional[str], branch_id: Optional[str]) -> list:
    """The lead's owner, or everyone who works with leads there."""
    if owner_id and await db.users.find_one({"id": owner_id, "is_active": {"$ne": False}}, {"_id": 0, "id": 1}):
        return [owner_id]
    return await users_with("sales.pipeline", branch_id)


def _same_person(phone: str, email: str, phone_field: str, email_field: str) -> list:
    return ([{phone_field: number_pattern(phone)}] if wa_number(phone) else []) + ([{email_field: {"$regex": f"^{re.escape(email)}$", "$options": "i"}}] if email else [])


async def arrived(d: dict, *, via: str, source: str, by: str, owner_id: Optional[str] = None, branch_id: Optional[str] = None, extra: Optional[dict] = None,
                  tell: bool = True, link: str = "", at: str = "") -> dict:
    """d: name, phone, email, company, city, service, value, notes. by: what brought it ("WhatsApp", "the ad Diwali offer"). at: when, if it wasn't just now. → {id, new, name}"""
    now = at or datetime.now(timezone.utc).isoformat()
    name, phone, email = _text(d.get("name"), 120), _text(d.get("phone"), 40), _text(d.get("email"), 120)
    notes = str(d.get("notes") or "").strip()[:6000]
    ways = _same_person(phone, email, "contact_phone", "contact_email")
    old = (await db.leads.find({"$or": ways, "stage": {"$in": OPEN_STAGES}}, {"_id": 0}).sort("created_at", -1).to_list(1) or [None])[0] if ways else None
    if old:
        fill = {k: v for k, v in {"contact_phone": phone, "contact_email": email, "company": _text(d.get("company"), 120), "city": _text(d.get("city"), 80)}.items() if v and not old.get(k)}
        await db.leads.update_one({"id": old["id"]}, {"$set": {**fill, **{k: v for k, v in (extra or {}).items() if not old.get(k)}, "updated_at": max(now, old.get("updated_at") or "")}})
        await db.lead_activities.insert_one({"id": str(uuid.uuid4()), "lead_id": old["id"], "kind": "note", "text": f"Got in touch again through {by}." + (f"\n{notes}" if notes else ""),
                                             "date": ist_day(now), "follow_up_date": None, "created_by": None, "created_at": now})
        if tell:
            await notify(await who_hears(old.get("owner_id"), old.get("branch_id")), f"{old.get('company') or old['name']} got in touch again", f"Through {by}", link or f"/sales/leads/{old['id']}",
                         kind="leads", icon="followup", topic=f"lead:{old['id']}")
        return {"id": old["id"], "new": False, "name": old["name"]}
    lead = {"id": str(uuid.uuid4()), "name": name or phone or email or "New lead", "company": _text(d.get("company"), 120), "contact_email": email, "contact_phone": phone, "source": source,
            "service_interest": _text(d.get("service"), 80), "estimated_value": float(d.get("value") or 0), "stage": "new", "notes": notes, "owner_id": owner_id, "branch_id": branch_id,
            "follow_up_date": None, "created_at": now, "updated_at": now, "region": "", "state": _text(d.get("state"), 80), "city": _text(d.get("city"), 80), "currency": "INR", "converted_client_id": None,
            "created_by": "intake", "stage_history": [{"stage": "new", "at": now, "by": "intake"}], "via": via, **(extra or {})}
    await db.leads.insert_one(dict(lead))
    if tell:
        about = " · ".join(x for x in (lead["service_interest"], lead["city"], phone or email) if x)
        await notify(await who_hears(owner_id, branch_id), f"New lead: {lead['company'] or lead['name']}", f"Through {by}" + (f" · {about}" if about else ""), link or f"/sales/leads/{lead['id']}",
                     kind="leads", icon="followup", topic=f"lead:{lead['id']}")
    return {"id": lead["id"], "new": True, "name": lead["name"]}


_TOLD: Dict[str, float] = {}


async def arrived_for_client(client: dict, d: dict, *, via: str, source: str, by: str, campaign: str = "", extra: Optional[dict] = None, tell: bool = True, at: str = "") -> dict:
    """A lead we brought in for this client. → {id, new, name}"""
    now = at or datetime.now(timezone.utc).isoformat()
    name, phone, email, notes = _text(d.get("name"), 120), _text(d.get("phone"), 40), _text(d.get("email"), 120), str(d.get("notes") or "").strip()[:2000]
    ways = _same_person(phone, email, "phone", "email")
    since = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    old = (await db.client_leads.find({"client_id": client["id"], "$or": ways, "stage": {"$in": ["new", "contacted", "qualified"]}, "created_at": {"$gte": since}}, {"_id": 0}).sort("created_at", -1).to_list(1) or [None])[0] if ways else None
    if old:
        text = "\n".join(x for x in (old.get("notes") or "", f"Got in touch again through {by} on {ist_day(now)}.", notes if notes not in (old.get("notes") or "") else "") if x)[-2000:]
        await db.client_leads.update_one({"id": old["id"]}, {"$set": {"notes": text, "updated_at": now, **({"phone": phone} if phone and not old.get("phone") else {}), **({"email": email} if email and not old.get("email") else {})}})
        return {"id": old["id"], "new": False, "name": old["name"]}
    lead = {"id": str(uuid.uuid4()), "client_id": client["id"], "name": name or phone or email or "Unnamed lead", "phone": phone, "email": email, "source": source, "campaign": _text(campaign, 120), "stage": "new",
            "value": 0.0, "date": ist_day(now), "notes": notes, "created_by": "intake", "created_at": now, "updated_at": now, "stage_history": [{"stage": "new", "at": now}], "via": via, **(extra or {})}
    await db.client_leads.insert_one(dict(lead))
    if tell:
        today = await db.client_leads.count_documents({"client_id": client["id"], "date": ist_today().isoformat()})
        m = client.get("account_manager_id")
        who = [m] if m and await db.users.find_one({"id": m, "is_active": {"$ne": False}}, {"_id": 0, "id": 1}) else await users_with("lead_flow.manage", client.get("branch_id"))
        quiet = time.time() - _TOLD.get(client["id"], 0) < 600            # a campaign can bring many in an hour: one phone alert in ten minutes, and one line in the bell
        if not quiet:
            _TOLD[client["id"]] = time.time()
        await notify(who, f"New lead for {client['name']}", " · ".join(x for x in (lead["name"], phone or email, f"{today} today" if today > 1 else "") if x), f"/lead-flow?client={client['id']}",
                     kind="leads", icon="followup", topic=f"client-leads:{client['id']}", push=not quiet)
    return {"id": lead["id"], "new": True, "name": lead["name"]}
