"""v4.8 Sales → Ad leads: which Facebook pages' leads come in, and where they go. How a lead comes in is in ad_leads.py.

  GET  /ad-leads                    the pages in use, what came in lately, and (with `integrations`) the keys that are saved
  PUT  /ad-leads/key                the key that lists our pages (checked with Meta first, encrypted, never shown again)
  GET  /ad-leads/pages              the pages this key reaches
  PUT  /ad-leads/pages/{page_id}    switch a page on or off, and say where its leads go
  POST /ad-leads/pages/{page_id}/look · POST /ad-leads/{lead_id}/again
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import ad_leads as a
from auth import get_current_user, log_activity
from clock import ist_span, ist_today
from database import db
from messaging import get_settings, public_settings, valid_email
from meta_api import Elsewhere, MetaError, public_app
from permissions import has_permission
from scope import keep_in_sight, outside, visible

router = APIRouter()
log = logging.getLogger(__name__)


def _may_set_up(user: dict) -> bool:
    return has_permission(user, "integrations") and not user.get("is_agent")


def _set_up(user: dict):
    if not _may_set_up(user):
        raise HTTPException(status_code=403, detail="Setting up ad leads needs Messages & payments access")


async def _page(user: dict, page_id: str) -> dict:
    p = await db.lead_pages.find_one({"page_id": page_id}, {"_id": 0})
    if not p or not (await visible(user)).only("lead_pages", [p]):
        raise HTTPException(status_code=404, detail="This page isn't switched on")
    return p


@router.get("/ad-leads")
async def overview(user: dict = Depends(get_current_user)):
    if not has_permission(user, "integrations", "sales.pipeline", "lead_flow"):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")
    sales, flow = has_permission(user, "sales.pipeline"), has_permission(user, "lead_flow")
    setting = _may_set_up(user)
    rows = (await visible(user)).only("lead_pages", await db.lead_pages.find({}, {"_id": 0}).sort("name", 1).to_list(500))
    rows = [p for p in rows if setting or (flow if p.get("client_id") else sales)]
    clients = {c["id"]: c["name"] for c in await db.clients.find({"id": {"$in": [p["client_id"] for p in rows if p.get("client_id")]}}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    people = {u["id"]: u["name"] for u in await db.users.find({"id": {"$in": [p["owner_id"] for p in rows if p.get("owner_id")]}}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    month = ist_span(ist_today().replace(day=1).isoformat(), None)
    pages = []
    for p in rows:
        n = await db.ad_leads_in.count_documents({"page": p["id"], "state": "done", "at": month})
        pages.append({**{k: p.get(k) for k in ("id", "page_id", "name", "on", "client_id", "owner_id", "branch_id", "last_lead_at", "last_look_at", "tested_at", "last_error")}, "tell_email": p.get("tell_email") or "",
                      "client_name": clients.get(p.get("client_id"), "a deleted client" if p.get("client_id") else ""), "owner_name": people.get(p.get("owner_id"), ""), "this_month": n, "count": p.get("count") or 0,
                      "forms": sorted((f["name"] for f in (p.get("forms") or {}).values() if f.get("live") and f.get("name")), key=str.lower)})
    names = {p["id"]: p["name"] for p in rows}
    recent = await db.ad_leads_in.find({"page": {"$in": list(names)}}, {"_id": 0}).sort([("at", -1), ("came_at", -1)]).to_list(40)
    out = {"pages": pages, "can_set_up": setting, "recent": [{**{k: r.get(k) for k in ("id", "name", "form", "ad", "platform", "at", "state", "error", "is_new")}, "page": names[r["page"]], "client_name": clients.get(r.get("client_id"), ""),
                                                              "link": f"/sales/leads/{r['lead_id']}" if r.get("lead_id") and sales else f"/lead-flow?client={r['client_id']}" if r.get("client_id") and flow else ""} for r in recent]}
    if setting:
        s, ms = await a.settings(), public_settings(await get_settings())
        out |= {"meta": await public_app(), "key": {"saved": bool(s.get("token_enc")), "hint": s.get("token_hint") or "", "until": s.get("until"), "saved_at": s.get("saved_at")}, "needs": list(a.NEEDS),
                "email_ready": ms["email"]["ready"], "hello": bool(ms["whatsapp"]["templates"].get("lead_hello") and ms["whatsapp"]["ready"])}
    return out


class KeyIn(BaseModel):
    token: str = Field(..., max_length=2000)


@router.put("/ad-leads/key")
async def save_key(body: KeyIn, user: dict = Depends(get_current_user)):
    _set_up(user)
    try:
        r = await a.save_key(body.token)
    except MetaError as e:
        raise HTTPException(status_code=400, detail=e.text)
    await log_activity(user, "ad_leads_key", "settings", "ad_leads", f"new key · {r['pages']} pages")
    return {**await overview(user), "found": r["pages"]}


@router.get("/ad-leads/pages")
async def reachable(user: dict = Depends(get_current_user)):
    _set_up(user)
    try:
        rows = await a.our_pages()
    except MetaError as e:
        raise HTTPException(status_code=400, detail=e.text)
    known, sees = {p["page_id"]: p for p in await db.lead_pages.find({}, {"_id": 0}).to_list(500)}, await visible(user)
    return [{"page_id": p["id"], "name": p["name"], "on": bool(k.get("on")), "elsewhere": bool(k.get("on")) and not sees.has("lead_pages", k)} for p in rows for k in [known.get(p["id"]) or {}]]


class PageIn(BaseModel):
    on: bool = True
    client_id: Optional[str] = None        # None = our own sales
    owner_id: Optional[str] = None
    branch_id: Optional[str] = None
    tell_email: str = Field("", max_length=200)
    days: int = Field(0, ge=0, le=90)      # when it is switched on: also the leads of the last … days
    replace: bool = False


@router.put("/ad-leads/pages/{page_id}")
async def put_page(page_id: str, body: PageIn, user: dict = Depends(get_current_user)):
    from locations_util import valid_branch
    _set_up(user)
    was = await db.lead_pages.find_one({"page_id": page_id}, {"_id": 0})
    if was and was.get("on") and await outside("lead_pages", was, user):
        raise HTTPException(status_code=403, detail="The leads of this page go to a location outside your access")
    if not body.on:
        if was:
            await a.switch_off(was)
            await log_activity(user, "ad_leads_page_off", "client" if was.get("client_id") else "lead", was.get("client_id"), was["name"])
        return await overview(user)
    if body.client_id and not await db.clients.find_one({"id": body.client_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="Pick a client from the list")
    if body.owner_id and not await db.users.find_one({"id": body.owner_id, "is_active": {"$ne": False}}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="Pick somebody of the team")
    if body.tell_email and not valid_email(body.tell_email):
        raise HTTPException(status_code=400, detail="That email address isn't complete")
    where = {"client_id": body.client_id or None, "owner_id": None if body.client_id else body.owner_id or None, "branch_id": None if body.client_id else await valid_branch(body.branch_id),
             "tell_email": body.tell_email.strip() if body.client_id else ""}
    await keep_in_sight("lead_pages", where, user)                         # somebody who looks after one location: our own leads of this page go there
    if was and was.get("on"):
        await db.lead_pages.update_one({"page_id": page_id}, {"$set": where, "$unset": {"last_error": ""}})
        await a.wake_failed({"page": was["id"]})                           # what waited for this is tried again
        found = 0
    else:
        try:
            found = (await a.switch_on(page_id, where, user, body.days, body.replace))["found"]
        except Elsewhere as e:
            raise HTTPException(status_code=409, detail=e.text)
        except MetaError as e:
            raise HTTPException(status_code=400, detail=e.text)
    p = await db.lead_pages.find_one({"page_id": page_id}, {"_id": 0})
    await log_activity(user, "ad_leads_page_on" if not (was or {}).get("on") else "ad_leads_page_changed", "client" if body.client_id else "lead", body.client_id, p["name"])
    return {**await overview(user), "found": found}


@router.post("/ad-leads/pages/{page_id}/look")
async def look_now(page_id: str, user: dict = Depends(get_current_user)):
    _set_up(user)
    p = await _page(user, page_id)
    if not p.get("on"):
        raise HTTPException(status_code=400, detail="Switch the page on first")
    await a.wake_failed({"page": p["id"]})
    found = await a.look(p, since=datetime.fromisoformat(p["on_since"])) + await a.try_again()
    return {**await overview(user), "found": found}


@router.post("/ad-leads/{lead_id}/again")
async def again(lead_id: str, user: dict = Depends(get_current_user)):
    _set_up(user)
    e = await db.ad_leads_in.find_one({"id": lead_id}, {"_id": 0})
    if not e or await outside("lead_pages", await db.lead_pages.find_one({"id": e["page"]}, {"_id": 0}), user):
        raise HTTPException(status_code=404, detail="Not found")
    state = await a.bring(lead_id)
    if state == "failed":
        raise HTTPException(status_code=400, detail=(await db.ad_leads_in.find_one({"id": lead_id}, {"_id": 0}))["error"])
    return await overview(user)
