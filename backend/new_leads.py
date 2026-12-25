"""v4.8 Somebody got in touch by himself (WhatsApp, an ad's form): one lead in Sales → Pipeline, and the right people hear about it at once.

The same person again, by phone or email, while the first lead is still open: what's new is added to that lead instead of making a second one.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from clock import ist_today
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


async def arrived(d: dict, *, via: str, source: str, by: str, owner_id: Optional[str] = None, branch_id: Optional[str] = None, extra: Optional[dict] = None,
                  tell: bool = True, link: str = "") -> dict:
    """d: name, phone, email, company, city, service, value, notes. by: what brought it ("WhatsApp", "the ad Diwali offer"). → {id, new, name}"""
    now = datetime.now(timezone.utc).isoformat()
    name, phone, email = _text(d.get("name"), 120), _text(d.get("phone"), 40), _text(d.get("email"), 120)
    notes = str(d.get("notes") or "").strip()[:6000]
    ways = ([{"contact_phone": number_pattern(phone)}] if wa_number(phone) else []) + ([{"contact_email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}}] if email else [])
    old = (await db.leads.find({"$or": ways, "stage": {"$in": OPEN_STAGES}}, {"_id": 0}).sort("created_at", -1).to_list(1) or [None])[0] if ways else None
    if old:
        fill = {k: v for k, v in {"contact_phone": phone, "contact_email": email, "company": _text(d.get("company"), 120), "city": _text(d.get("city"), 80)}.items() if v and not old.get(k)}
        await db.leads.update_one({"id": old["id"]}, {"$set": {**fill, **(extra or {}), "updated_at": now}})
        await db.lead_activities.insert_one({"id": str(uuid.uuid4()), "lead_id": old["id"], "kind": "note", "text": f"Got in touch again through {by}." + (f"\n{notes}" if notes else ""),
                                             "date": ist_today().isoformat(), "follow_up_date": None, "created_by": None, "created_at": now})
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
