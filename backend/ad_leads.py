"""v4.8 Leads from Facebook and Instagram ads (Meta's lead forms) come in by themselves: into Sales, or into a client's leads when the page is theirs.

  1  Meta tells us at once that somebody filled in a form (take_in, through the door in routes_meta). It sends only the lead's number.
  2  We fetch the answers with the page's own key (read), turn them into a lead (understand) and tell the right people.
  3  Every ten minutes we also look whether a form has more leads than we know of (look): news that got lost on the way is brought in too. Meta keeps leads for 90 days.
Every lead is written down once by Meta's number for it (ad_leads_in), so none comes in twice, and one that couldn't be fetched is tried again.

lead_pages    a Facebook page: page_id, name, token_enc (its key, encrypted), on, client_id (None = our own sales), owner_id, branch_id, tell_email, forms {id: {name, count}}
ad_leads_in   what came in: id = Meta's lead number, page, form, ad, state new | done | test | failed, the lead it became
The key that lists our pages is in settings "ad_leads" (encrypted).
"""
import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Dict, List, Optional

from pymongo.errors import DuplicateKeyError

import meta_api
from auth import decrypt_secret, encrypt_secret
from database import db
from meta_api import MetaError, graph, listen, pages_of
from new_leads import arrived, arrived_for_client

log = logging.getLogger(__name__)
NEEDS = {"leads_retrieval": "read the leads", "pages_show_list": "list our pages", "pages_read_engagement": "read the pages", "pages_manage_metadata": "hear about new leads at once"}
FIELDS = "id,created_time,ad_id,ad_name,adset_name,campaign_id,campaign_name,form_id,is_organic,platform,field_data"
PLAIN_FIELDS = "id,created_time,ad_id,form_id,field_data"
KEEPS_DAYS = 90
TRIES = 9
SLOW_DOWN = {4, 17, 32, 613, 80005}
_SAVING = asyncio.Lock()          # one after the other: the same person twice in a second is still one lead
_LATER = set()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def moment(text) -> str:
    """Meta writes 2026-12-25T10:12:00+0000, or a number of seconds."""
    s = str(text or "").strip()
    try:
        if re.fullmatch(r"\d{9,11}", s):
            return min(datetime.fromtimestamp(int(s), timezone.utc).isoformat(), now())
        d = datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s.replace("Z", "+00:00")))
        return min((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(), now())
    except ValueError:
        return now()


# ------------------------------------------------------------------ what somebody wrote in the form
NAMES = {"full_name": "name", "name": "name", "first_name": "first", "last_name": "last", "phone_number": "phone", "phone": "phone", "mobile_number": "phone", "work_phone_number": "phone2", "whatsapp_number": "phone2",
         "email": "email", "work_email": "email2", "company_name": "company", "city": "city", "state": "state", "province": "state"}


def understand(lead: dict, form: str = "", page: str = "") -> dict:
    """The answers of a form as our fields; every other question goes into the note, as it was asked."""
    got: Dict[str, str] = {}
    more: List[str] = []
    test = False
    for f in lead.get("field_data") or []:
        if not isinstance(f, dict):
            continue
        key, value = str(f.get("name") or "").strip(), ", ".join(str(v).strip() for v in f.get("values") or [] if str(v).strip())[:1000]
        test = test or "<test lead:" in value
        ours = NAMES.get(key.lower().strip(" ?:*"))
        if not value:
            continue
        if ours and not got.get(ours):
            got[ours] = value
        else:
            question = " ".join(key.replace("_", " ").split())
            more.append(f"{question[:1].upper() + question[1:]}{'' if question.endswith('?') else ':'} {value.replace('_', ' ') if re.fullmatch(r'[a-z0-9_]+', value) and '_' in value else value}")
    name = got.get("name") or " ".join(x for x in (got.get("first"), got.get("last")) if x)
    organic, ig = lead.get("is_organic") is True, str(lead.get("platform") or "").lower() in ("ig", "instagram")
    where = "Instagram" if ig else "Facebook"
    head = [f"Filled in {f'the form “{form}”' if form else 'a form'} on {where}" + (f" ({page})" if page else "") + "."]
    if lead.get("ad_name") or lead.get("campaign_name"):
        head.append("Ad: " + " · ".join(str(lead[k]) for k in ("campaign_name", "adset_name", "ad_name") if lead.get(k)))
    return {"name": name, "phone": got.get("phone") or got.get("phone2") or "", "email": got.get("email") or got.get("email2") or "", "company": got.get("company", ""), "city": got.get("city", ""), "state": got.get("state", ""),
            "notes": "\n".join(head + ([""] + more if more else [])), "answers": more, "test": test, "organic": organic, "where": where, "campaign": str(lead.get("campaign_name") or lead.get("ad_name") or form or "")[:200],
            "ad": {k: v for k, v in {"campaign": lead.get("campaign_name"), "set": lead.get("adset_name"), "ad": lead.get("ad_name"), "form": form, "page": page, "platform": where}.items() if v}}


# ------------------------------------------------------------------ the key for our pages
async def settings() -> dict:
    return await db.settings.find_one({"id": "ad_leads"}, {"_id": 0}) or {}


async def check_key(token: str) -> dict:
    """{token (a lasting one when Meta gives it), missing permissions, until}. The app's own keys let us ask Meta about it."""
    a = await meta_api.our_app()
    if not a.get("app_id") or not a.get("secret_enc"):
        raise MetaError("Save the App ID and the App secret first")
    secret = decrypt_secret(a["secret_enc"])
    try:                                                                   # a key copied from Meta's explorer lasts an hour: ask for its long-lived twin
        d = await graph("GET", "oauth/access_token", token, params={"grant_type": "fb_exchange_token", "client_id": a["app_id"], "client_secret": secret, "fb_exchange_token": token})
        token = str(d.get("access_token") or token)
    except MetaError:
        pass
    d = (await graph("GET", "debug_token", f"{a['app_id']}|{secret}", params={"input_token": token})).get("data") or {}
    if d.get("is_valid") is False:
        raise MetaError(meta_api.PLAIN[190])
    if d.get("app_id") and str(d["app_id"]) != a["app_id"]:
        raise MetaError("This token belongs to another app at Meta. Make one for the app whose ID is saved here.")
    scopes = set(d.get("scopes") or [])
    until = int(d.get("expires_at") or 0)
    return {"token": token, "missing": [k for k in NEEDS if scopes and k not in scopes], "until": datetime.fromtimestamp(until, timezone.utc).isoformat() if until else None}


async def save_key(token: str) -> dict:
    token = token.strip()
    if len(token) < 20 or re.search(r"\s", token):
        raise MetaError("That doesn't look like an access token")
    k = await check_key(token)
    if k["missing"]:
        raise MetaError("This token may not " + ", ".join(NEEDS[m] for m in k["missing"]) + f". Make it again with these permissions too: {', '.join(k['missing'])}")
    pages = await our_pages(k["token"])
    await db.settings.update_one({"id": "ad_leads"}, {"$set": {"id": "ad_leads", "token_enc": encrypt_secret(k["token"]), "token_hint": f"…{k['token'][-4:]}", "until": k["until"], "saved_at": now()}, "$unset": {"last_error": ""}}, upsert=True)
    await wake_failed({"page": {"$in": [p["id"] async for p in db.lead_pages.find({"on": True, "page_id": {"$in": [x["id"] for x in pages]}}, {"_id": 0, "id": 1})]}})
    return {"pages": len(pages)}


async def wake_failed(q: dict) -> None:
    """What couldn't be fetched gets a fresh start: something was repaired (a new key, a page saved again), or somebody asks to look."""
    await db.ad_leads_in.update_many({**q, "state": "failed"}, {"$set": {"tries": 0, "next_try": now()}})


async def our_pages(token: str = "") -> List[dict]:
    """The Facebook pages this key can reach: [{id, name, token}]. The keys of pages we already use are refreshed on the way."""
    if not token:
        d = await settings()
        if not d.get("token_enc"):
            return []
        token = decrypt_secret(d["token_enc"])
    rows = [{"id": str(p["id"]), "name": str(p.get("name") or "Page")[:120], "token": str(p["access_token"])} for p in await pages_of("me/accounts", token, fields="id,name,access_token") if p.get("id") and p.get("access_token")]
    for p in rows:
        await db.lead_pages.update_one({"page_id": p["id"]}, {"$set": {"token_enc": encrypt_secret(p["token"]), "name": p["name"]}})
    return rows


# ------------------------------------------------------------------ switching a page on and off
async def switch_on(page_id: str, where: dict, user: dict, days: int, replace: bool = False) -> dict:
    """From now on this page's leads come in. days: how many days back to look for leads that are there already."""
    p = next((x for x in await our_pages() if x["id"] == page_id), None)
    if not p:
        raise MetaError("This key can't reach that page any more. Give it access in Meta Business Settings.")
    await listen("page", ["leadgen"], replace)
    await graph("POST", f"{page_id}/subscribed_apps", p["token"], params={"subscribed_fields": "leadgen"})
    await db.lead_pages.update_one({"page_id": page_id}, {"$set": {"name": p["name"], "token_enc": encrypt_secret(p["token"]), "on": True, "on_since": now(), "by": user["name"], **where}, "$unset": {"last_error": ""},
                                                          "$setOnInsert": {"id": str(uuid.uuid4()), "page_id": page_id, "forms": {}, "count": 0, "created_at": now()}}, upsert=True)
    src = await db.lead_pages.find_one({"page_id": page_id}, {"_id": 0})
    found = await look(src, since=datetime.now(timezone.utc) - timedelta(days=min(max(days, 0), KEEPS_DAYS)), quiet=True)
    return {"found": found}


async def switch_off(src: dict) -> None:
    await db.lead_pages.update_one({"id": src["id"]}, {"$set": {"on": False}, "$unset": {"last_error": ""}})
    try:
        await graph("DELETE", f"{src['page_id']}/subscribed_apps", decrypt_secret(src["token_enc"]))
    except MetaError as e:                                                 # we don't listen any more either way
        log.info("Meta keeps telling us about %s: %s", src["name"], e.text)


# ------------------------------------------------------------------ leads coming in
async def _written_down(src: dict, lead_id: str, form_id: str = "", at: str = "") -> bool:
    """False when we know this lead already."""
    try:
        await db.ad_leads_in.insert_one({"id": lead_id, "page": src["id"], "form_id": form_id, "at": at or now(), "came_at": now(), "state": "new", "tries": 0, "next_try": now()})
        return True
    except DuplicateKeyError:
        return False


async def take_in(value: dict, page_id: str = "") -> None:
    """Meta says somebody filled in a form."""
    lead_id, page = str(value.get("leadgen_id") or ""), str(value.get("page_id") or page_id or "")
    if not re.fullmatch(r"[\w-]{3,60}", lead_id):
        return
    src = await db.lead_pages.find_one({"page_id": page, "on": True}, {"_id": 0})
    if src and await _written_down(src, lead_id, str(value.get("form_id") or "")[:60], moment(value.get("created_time"))):
        _soon(bring(lead_id))


async def read(src: dict, lead_id: str) -> dict:
    token = decrypt_secret(src["token_enc"])
    try:
        return await graph("GET", lead_id, token, params={"fields": FIELDS})
    except MetaError as e:
        if e.code not in (10, 100, 200):
            raise
        return await graph("GET", lead_id, token, params={"fields": PLAIN_FIELDS})      # without the ad's name, when the key may not see ads


async def _form_name(src: dict, form_id: str) -> str:
    if not form_id:
        return ""
    known = (src.get("forms") or {}).get(form_id) or {}
    if known.get("name"):
        return known["name"]
    try:
        name = str((await graph("GET", form_id, decrypt_secret(src["token_enc"]), params={"fields": "name"})).get("name") or "")[:120]
    except MetaError:
        return ""
    if re.fullmatch(r"\w+", form_id):
        await db.lead_pages.update_one({"id": src["id"]}, {"$set": {f"forms.{form_id}.name": name}})
    return name


async def bring(lead_id: str, lead: Optional[dict] = None, quiet: bool = False) -> str:
    """One lead, from Meta into our lists. → its state afterwards. quiet: an old one, nobody has to be told."""
    e = await db.ad_leads_in.find_one({"id": lead_id}, {"_id": 0})
    src = await db.lead_pages.find_one({"id": (e or {}).get("page")}, {"_id": 0})
    if not e or not src or e["state"] in ("done", "test"):
        return (e or {}).get("state", "")
    try:
        lead = lead or await read(src, lead_id)
        async with _SAVING:
            e = await db.ad_leads_in.find_one({"id": lead_id}, {"_id": 0})
            if e["state"] in ("done", "test"):
                return e["state"]
            return await _save(src, e, lead, quiet)
    except MetaError as x:
        tries = e["tries"] + 1
        wait = timedelta(minutes=min(2 ** tries, 360))
        gone = x.code == 100 and tries >= 3                                # deleted at Meta, or older than 90 days
        await db.ad_leads_in.update_one({"id": lead_id}, {"$set": {"state": "failed", "tries": TRIES if gone else tries, "error": x.text[:300], "next_try": (datetime.now(timezone.utc) + wait).isoformat()}})
        if x.code not in SLOW_DOWN:
            await _trouble(src, x)
        return "failed"
    except Exception:  # noqa: BLE001 — one odd lead must not stop the others; it stays on the list as failed
        log.exception("An ad lead couldn't be saved")
        await db.ad_leads_in.update_one({"id": lead_id}, {"$set": {"state": "failed", "tries": e["tries"] + 1, "error": "It couldn't be saved", "next_try": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}})
        return "failed"


async def _save(src: dict, e: dict, lead: dict, quiet: bool) -> str:
    form_id = str(lead.get("form_id") or e.get("form_id") or "")
    form = await _form_name(src, form_id)
    d = understand(lead, form, src["name"])
    at = moment(lead.get("created_time") or e["at"])
    row = {"form_id": form_id, "form": form, "at": at, "name": d["name"] or d["phone"] or d["email"], "ad": d["ad"].get("ad") or "", "platform": d["where"], "error": ""}
    if d["test"]:
        await db.ad_leads_in.update_one({"id": e["id"]}, {"$set": {**row, "state": "test", "name": "Test lead"}})
        await db.lead_pages.update_one({"id": src["id"]}, {"$set": {"tested_at": now()}, "$unset": {"last_error": ""}})
        return "test"
    by = f"the ad “{d['ad']['ad']}”" if d["ad"].get("ad") else f"the form “{form}”" if form else f"a form on {d['where']}"
    more = {"campaign": d["campaign"], "ad": d["ad"], "meta_lead_id": e["id"]}
    client = await db.clients.find_one({"id": src["client_id"]}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "account_manager_id": 1, "contacts": 1, "billing": 1}) if src.get("client_id") else None
    if src.get("client_id") and not client:
        raise MetaError("The client of this page was deleted. Pick where its leads go.", code=-2)
    if client:
        source = ("instagram" if d["where"] == "Instagram" else "facebook") if d["organic"] else "meta_ads"
        r = await arrived_for_client(client, d, via="meta_form", source=source, by=by, campaign=d["campaign"], extra={k: v for k, v in more.items() if k != "campaign"}, tell=not quiet, at=at)
        if r["new"] and src.get("tell_email") and not quiet:
            _soon(_tell_client(src["tell_email"], client, d, by))
    else:
        r = await arrived(d, via="meta_form", source="other" if d["organic"] else "ads", by=by, owner_id=src.get("owner_id"), branch_id=src.get("branch_id"), extra=more, tell=not quiet, at=at)
        if r["new"] and not quiet:
            _soon(_say_hello(d))
    await db.ad_leads_in.update_one({"id": e["id"]}, {"$set": {**row, "state": "done", "lead_id": None if client else r["id"], "client_lead_id": r["id"] if client else None, "client_id": (client or {}).get("id"), "is_new": r["new"], "done_at": now()}})
    await db.lead_pages.update_one({"id": src["id"]}, {"$inc": {"count": 1}, "$max": {"last_lead_at": at}, "$unset": {"last_error": ""}})
    return "done"


def _soon(job) -> None:
    """After the lead is saved: a slow mail server mustn't hold up the next lead."""
    t = asyncio.create_task(job)
    _LATER.add(t)
    t.add_done_callback(_LATER.discard)


async def _tell_client(to: str, client: dict, d: dict, by: str) -> None:
    """The client gets the lead by email at once: whoever calls first usually gets the order."""
    from messaging import send_email
    try:
        rows = [("Name", d["name"]), ("Phone", d["phone"]), ("Email", d["email"]), ("Company", d["company"]), ("City", d["city"])]
        lines = [f"{k}: {v}" for k, v in rows if v] + d["answers"]
        tel = re.sub(r"[^\d+]", "", d["phone"])
        call = f'<p style="margin-top:16px"><a href="tel:{tel}" style="background:#F26B21;color:#fff;border-radius:8px;padding:10px 18px;text-decoration:none;font-weight:700">Call now</a></p>' if tel else ""
        await send_email(to, f"New lead: {d['name'] or d['phone'] or d['email']}", "Somebody is interested", f"<p>Through {escape(by)}:</p><p>" + "<br>".join(escape(x) for x in lines) + f"</p>{call}",
                         f"Through {by}:\n\n" + "\n".join(lines), kind="client_lead", ref_id=client["id"])
    except Exception:  # noqa: BLE001 — the lead is saved; only the email failed
        log.exception("The client wasn't told about a lead")


async def _say_hello(d: dict) -> None:
    """Our own leads get a WhatsApp right away, when Meta approved a template for it. What they answer lands under WhatsApp."""
    from messaging import get_settings, send_whatsapp_template, whatsapp_ready
    try:
        ms = await get_settings()
        template = ms["whatsapp"]["templates"].get("lead_hello") or ""
        if template and d["phone"] and whatsapp_ready(ms):
            from routes_billing import company_profile
            co = await company_profile()
            await send_whatsapp_template(d["phone"], template, [(d["name"].split() or ["there"])[0], co.get("trade_name") or co.get("legal_name") or "Dotindot Creative"], kind="lead_hello", settings=ms)
    except Exception:  # noqa: BLE001 — the lead is saved; only the hello failed
        log.exception("A new lead didn't get the WhatsApp hello")


async def _trouble(src: dict, e: MetaError) -> None:
    """Shown on the page; the first time also in the bell of the super admins, because leads get lost after 90 days."""
    from messaging import notify
    first = not (src.get("last_error") or {}).get("text")
    await db.lead_pages.update_one({"id": src["id"]}, {"$set": {"last_error": {"text": e.text[:300], "at": now(), "code": e.code}}})
    if first and e.code in (190, 10, 200, -2):
        bosses = [u["id"] for u in await db.users.find({"role": "super_admin", "is_active": {"$ne": False}}, {"_id": 0, "id": 1}).to_list(50)]
        await notify(bosses, f"Ad leads of {src['name']} don't come in", e.text, "/sales/ad-leads", kind="leads", icon="followup", topic=f"ad-leads:{src['id']}", urgent=True)


# ------------------------------------------------------------------ looking ourselves, in case some news got lost
async def look(src: dict, since: Optional[datetime] = None, quiet: bool = False) -> int:
    """Forms with more leads than last time are read. → how many came in that we didn't know."""
    token, found, seen = decrypt_secret(src["token_enc"]), 0, {}
    try:
        forms = await pages_of(f"{src['page_id']}/leadgen_forms", token, fields="id,name,status,leads_count")
        for f in forms:
            fid, was = str(f["id"]), (src.get("forms") or {}).get(str(f["id"])) or {}
            count = int(f["leads_count"] or 0) if "leads_count" in f else -1      # Meta doesn't say how many: look every time
            if re.fullmatch(r"\w+", fid):
                seen[fid] = {"name": str(f.get("name") or "")[:120], "count": count, "live": f.get("status") == "ACTIVE"}
            if since is None and (was.get("count") == count or not count):
                continue
            start = since or max(datetime.fromisoformat(src.get("last_look_at") or src["on_since"]) - timedelta(days=1), datetime.fromisoformat(src["on_since"]) - timedelta(minutes=5))
            filtering = json.dumps([{"field": "time_created", "operator": "GREATER_THAN", "value": int(start.timestamp())}])
            try:
                rows = await pages_of(f"{fid}/leads", token, most=5000, fields=FIELDS, filtering=filtering)
            except MetaError as e:
                if e.code not in (10, 100, 200):
                    raise
                rows = await pages_of(f"{fid}/leads", token, most=5000, fields=PLAIN_FIELDS, filtering=filtering)
            for x in sorted(rows, key=lambda r: moment(r.get("created_time"))):
                if x.get("id") and (await _written_down(src, str(x["id"]), fid, moment(x.get("created_time"))) or await db.ad_leads_in.find_one({"id": str(x["id"]), "state": "failed"}, {"_id": 1})):
                    if await bring(str(x["id"]), {**x, "form_id": fid}, quiet=quiet) == "done":
                        found += 1
        await db.lead_pages.update_one({"id": src["id"]}, {"$set": {"last_look_at": now(), **{f"forms.{k}": v for k, v in seen.items()}}, "$unset": {"last_error": ""}})
    except MetaError as e:
        if e.code not in SLOW_DOWN:
            await _trouble(src, e)
        log.info("Looking for ad leads of %s: %s", src["name"], e.text)
    return found


async def look_everywhere() -> int:
    return sum([await look(s) for s in await db.lead_pages.find({"on": True}, {"_id": 0}).to_list(500)])


async def try_again() -> int:
    """Leads that couldn't be fetched, and ones written down just before a restart."""
    n = 0
    cut = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    async for e in db.ad_leads_in.find({"$or": [{"state": "failed", "tries": {"$lt": TRIES}, "next_try": {"$lte": now()}}, {"state": "new", "came_at": {"$lt": cut}}]}, {"_id": 0, "id": 1}).limit(100):
        n += await bring(e["id"]) == "done"
    return n


async def ensure_indexes() -> None:
    from server import ensure_index
    await ensure_index("lead_pages", "id", unique=True)
    await ensure_index("lead_pages", "page_id", unique=True)
    await ensure_index("ad_leads_in", "id", unique=True)
    await ensure_index("ad_leads_in", [("page", 1), ("at", -1), ("came_at", -1)])
    await ensure_index("ad_leads_in", [("state", 1), ("next_try", 1)])
