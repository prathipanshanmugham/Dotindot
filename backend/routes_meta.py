"""v4.8 The door Meta knocks on (WhatsApp messages, new ad leads), and the keys of our app at Meta.

  GET  /intake/meta          Meta asks whether this address is ours: it has to know the word we made up (meta_api.our_app)
  POST /intake/meta          the news itself. Signed with our app's secret; anything else is turned away. Kept at once, dealt with afterwards.
  GET|PUT /messaging/meta-app   the App ID and secret (permission `integrations`); the secret is never shown again
"""
import hmac
import logging
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

import meta_api
from auth import get_current_user, log_activity
from messaging import _need

router = APIRouter()
log = logging.getLogger(__name__)


@router.get("/intake/meta", include_in_schema=False)
async def is_this_you(request: Request):
    q, a = request.query_params, await meta_api.our_app()
    word, challenge = q.get("hub.verify_token") or "", q.get("hub.challenge") or ""
    if q.get("hub.mode") != "subscribe" or not hmac.compare_digest(word.encode(), a["verify"].encode()) or not re.fullmatch(r"[\w.\-]{1,200}", challenge):
        raise HTTPException(status_code=403, detail="Not known here")
    await meta_api.db.settings.update_one({"id": "meta_app"}, {"$set": {"verified_at": meta_api.datetime.now(meta_api.timezone.utc).isoformat()}})
    return PlainTextResponse(challenge)


@router.post("/intake/meta", include_in_schema=False)
async def news(request: Request):
    raw = await request.body()
    if len(raw) > 4_000_000 or not await meta_api.signed(raw, request.headers.get("x-hub-signature-256") or ""):
        raise HTTPException(status_code=403, detail="Not signed by Meta")
    try:
        d = meta_api.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="That isn't readable")
    obj = str(d.get("object") or "")
    for entry in d.get("entry") or []:
        for change in (entry.get("changes") or []) if isinstance(entry, dict) else []:
            if not isinstance(change, dict):
                continue
            value = change["value"] if isinstance(change.get("value"), dict) else {}
            if obj == "whatsapp_business_account" and change.get("field") == "messages":
                from wa_chat import take_in
                await take_in(value)
            elif obj == "page" and change.get("field") == "leadgen":
                from ad_leads import take_in as lead_in
                await lead_in(value, str(entry.get("id") or ""))
    await meta_api.heard_from(re.sub(r"[^a-z_]", "", obj)[:40] or "other")
    return {"ok": True}


class AppIn(BaseModel):
    app_id: Optional[str] = None
    secret: Optional[str] = None        # only when changing it


@router.get("/messaging/meta-app")
async def get_app(user: dict = Depends(get_current_user)):
    _need(user)
    return await meta_api.public_app()


@router.put("/messaging/meta-app")
async def put_app(body: AppIn, user: dict = Depends(get_current_user)):
    _need(user, True)
    try:
        out = await meta_api.save_app(body.app_id, body.secret)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await log_activity(user, "messaging_settings", "settings", "meta_app", "app at Meta" + (" · new secret" if body.secret else ""))
    return out
