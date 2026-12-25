"""Welcome forms: a new client's details from one private link. How they work: welcome.py.

Team (permission `clients`; sending and taking over details needs the same rights as changing the client):
  GET /welcome-forms, GET /welcome-forms/setup, POST /welcome-forms, GET|PUT /welcome-forms/{id}, POST …/{id}/send | close | reopen | use | seen,
  GET …/{id}/files/{file}, POST /welcome-forms/translate
Client: GET /share/welcome/{token}, POST …/open, PUT …/{part}, POST|DELETE …/files, POST …/done (no login); GET /portal/welcome
"""
import asyncio
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

import welcome as w
from auth import client_ip, get_current_user, log_activity
from database import db
from permissions import check_branch_write, has_permission, may, scoped_client_ids
from routes_client_dashboard import get_portal_user
from routes_clients import WRITE_ROLES
from welcome_questions import ACCOUNTS, SETS

router = APIRouter()
STARTS_WITH = {"parts": ["business", "people", "billing", "brand", "accounts"], "accounts": [k for k in ACCOUNTS if k != "other"], "questions": [], "message": "", "lang": ""}


# ───────────────────────────── the team's side ─────────────────────────────
def _team(user: dict, change: bool = False) -> dict:
    if not has_permission(user, "clients"):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")
    if change and (user.get("is_agent") or not may(user, WRITE_ROLES, "clients")):
        raise HTTPException(status_code=403, detail="Sending forms to clients is for people, not AI connections." if user.get("is_agent") else "Only people who can change clients can do this")
    return user


async def _client(cid: str, user: dict, change: bool = False) -> dict:
    c = await db.clients.find_one({"id": cid}, {"_id": 0, "credentials": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Client not found")
    if change:
        check_branch_write(user, c.get("branch_id"), c.get("created_by"))
    return c


async def _form(fid: str, user: dict, change: bool = False) -> tuple:
    _team(user, change)
    f = await db.welcome_forms.find_one({"id": fid}, {"_id": 0})
    if not f:
        raise HTTPException(status_code=404, detail="Form not found")
    return f, await _client(f["client_id"], user, change)


def _row(f: dict, client: Optional[dict], user: dict) -> Dict[str, Any]:
    p = w.progress(f)
    return {**{k: f.get(k) for k in ("id", "client_id", "name", "status", "lang", "created_at", "created_by_name", "asked_at", "sent_to", "opened_at", "last_at", "done_at", "done_by", "seen_at", "filled")},
            "client_name": (client or {}).get("name") or "", "path": None if user.get("is_agent") else f"/welcome/{f['token']}", "progress": p, "parts": w.parts_of(f)}


async def _saved() -> Dict[str, Any]:
    d = await db.settings.find_one({"id": "welcome_form"}, {"_id": 0}) or {}
    return {**STARTS_WITH, **{k: d[k] for k in STARTS_WITH if k in d}}


@router.get("/welcome-forms/setup")
async def setup(user: dict = Depends(get_current_user)):
    """What a new form starts with, the ready-made questions, and whether we can send and translate by ourselves."""
    _team(user)
    from messaging import get_settings, public_settings
    from routes_ai import pick_provider
    ms = await get_settings()
    ready = public_settings(ms)
    return {"start": await _saved(), "part_names": w.PART_NAMES, "accounts": [{"key": k, "name": v[0]} for k, v in ACCOUNTS.items()], "sets": [{"key": k, "name": v[0], "questions": v[1]} for k, v in SETS.items()],
            "email": ready["email"]["ready"], "whatsapp": ready["whatsapp"]["ready"] and bool(ms["whatsapp"]["templates"].get("welcome_form")), "translate": bool(await pick_provider()) and not user.get("is_agent")}


@router.get("/welcome-forms")
async def list_forms(client_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    _team(user)
    mine = await scoped_client_ids(user)
    q: Dict[str, Any] = {"client_id": client_id} if client_id else {}
    if mine is not None:
        q = {"$and": [q, {"client_id": {"$in": mine}}]}
    rows = await db.welcome_forms.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    names = {c["id"]: c for c in await db.clients.find({"id": {"$in": [r["client_id"] for r in rows]}}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    out = [_row(r, names.get(r["client_id"]), user) for r in rows if r["client_id"] in names]
    return {"forms": out, "waiting": sum(1 for r in out if r["status"] in w.OPEN), "new": sum(1 for r in out if r["status"] == "done" and not r["seen_at"])}


class FormIn(BaseModel):
    client_id: str
    name: str = Field("", max_length=120)                 # ours only; the client never sees it
    parts: List[str] = []
    accounts: List[str] = []
    questions: List[Dict[str, Any]] = []
    message: str = Field("", max_length=1500)
    lang: str = ""
    channels: List[str] = []
    remember: bool = False                                # start with these questions and parts next time


def _shape(body) -> Dict[str, Any]:
    parts = [p for p in w.PARTS if p in body.parts]
    questions = w.read_questions(body.questions)
    accounts = [k for k in ACCOUNTS if k in body.accounts]
    out = {"parts": parts, "accounts": accounts, "questions": questions, "message": w.lines(body.message, 1500), "lang": body.lang if body.lang in ("en", "ta") else ""}
    if not w.parts_of(out):
        raise HTTPException(status_code=400, detail="Choose at least one part, or add a question")
    return out


@router.post("/welcome-forms")
async def create_form(body: FormIn, user: dict = Depends(get_current_user)):
    """Make the form and its private link, and send it where we can."""
    _team(user, True)
    client = await _client(body.client_id, user, True)
    if await db.welcome_forms.find_one({"client_id": client["id"], "status": {"$in": list(w.OPEN)}}):
        raise HTTPException(status_code=409, detail="This client has an open form already. Change that one, or close it first.")
    shape = _shape(body)
    f = {"id": str(uuid.uuid4()), "token": secrets.token_urlsafe(24), "client_id": client["id"], "name": w.one_line(body.name, 120) or "Welcome form", "status": "sent", **shape, "answers": {}, "done_parts": [], "files": [],
         "created_at": w.now(), "created_by": user["id"], "created_by_name": user["name"], "asked_at": w.now()}
    await db.welcome_forms.insert_one(dict(f))
    if body.remember:
        await db.settings.update_one({"id": "welcome_form"}, {"$set": {"id": "welcome_form", **{k: shape[k] for k in STARTS_WITH}}}, upsert=True)
    await log_activity(user, "welcome_form_sent", "client", client["id"], client["name"])
    return {"form": _row(f, client, user), "ask": await w.send(f, client, user["name"], body.channels)}


@router.get("/welcome-forms/{fid}")
async def one_form(fid: str, user: dict = Depends(get_current_user)):
    """The answers, and next to them what the client's record says."""
    f, client = await _form(fid, user)
    answers = {k: v for k, v in (f.get("answers") or {}).items() if k != "accounts"}
    accounts = [{"key": k, "name": ACCOUNTS[k][0], **{x: a.get(x) for x in ("have", "link", "username", "note", "entry_id")}, "locked": bool(a.get("locked"))} for k, a in ((f.get("answers") or {}).get("accounts") or {}).items() if k in ACCOUNTS]
    return {**_row(f, client, user), "message": f.get("message"), "account_keys": f.get("accounts"), "answers": answers, "accounts": accounts, "questions": f.get("questions"), "part_list": f["parts"],
            "files": [{**{k: x[k] for k in ("id", "name", "size", "kind", "at")}, "picture": x["ext"] in w.SHOWN_AS_PICTURE} for x in f.get("files") or []], "compare": w.compare(f, client) if f.get("done_parts") else [],
            "part_names": w.PART_NAMES, "states": None, "can_change": not user.get("is_agent") and may(user, WRITE_ROLES, "clients")}


class FormChange(BaseModel):
    name: str = Field("", max_length=120)
    parts: List[str] = []
    accounts: List[str] = []
    questions: List[Dict[str, Any]] = []
    message: str = Field("", max_length=1500)
    lang: str = ""


@router.put("/welcome-forms/{fid}")
async def change_form(fid: str, body: FormChange, user: dict = Depends(get_current_user)):
    """Other parts or questions while the client is still busy with it. Answers that are there already stay."""
    f, client = await _form(fid, user, True)
    if f["status"] not in w.OPEN:
        raise HTTPException(status_code=400, detail="This form is finished. Send a new one for more questions.")
    shape = _shape(body)
    done = [p for p in f.get("done_parts") or [] if p != "questions" or [q["id"] for q in shape["questions"]] == [q["id"] for q in f.get("questions") or []]]       # new questions: that part is open again
    await db.welcome_forms.update_one({"id": fid}, {"$set": {**shape, "name": w.one_line(body.name, 120) or f["name"], "done_parts": done}})
    await log_activity(user, "welcome_form_changed", "client", client["id"], client["name"])
    return await one_form(fid, user)


class SendIn(BaseModel):
    channels: List[str] = []


@router.post("/welcome-forms/{fid}/send")
async def send_again(fid: str, body: SendIn, user: dict = Depends(get_current_user)):
    f, client = await _form(fid, user, True)
    if f["status"] not in w.OPEN:
        raise HTTPException(status_code=400, detail="This form is finished")
    ask = await w.send(f, client, user["name"], body.channels)
    if ask["sent"]:
        await log_activity(user, "welcome_form_sent", "client", client["id"], client["name"])
    return ask


@router.post("/welcome-forms/{fid}/close")
async def close_form(fid: str, user: dict = Depends(get_current_user)):
    """The link stops working. What they filled in stays."""
    f, client = await _form(fid, user, True)
    if f["status"] != "closed":
        await db.welcome_forms.update_one({"id": fid}, {"$set": {"status": "closed", "closed_from": f["status"], "closed_at": w.now(), "seen_at": f.get("seen_at") or w.now()}})
        await log_activity(user, "welcome_form_closed", "client", client["id"], client["name"])
    return await one_form(fid, user)


@router.post("/welcome-forms/{fid}/reopen")
async def reopen_form(fid: str, user: dict = Depends(get_current_user)):
    f, client = await _form(fid, user, True)
    if f["status"] in w.OPEN:
        return await one_form(fid, user)
    if await db.welcome_forms.find_one({"client_id": client["id"], "status": {"$in": list(w.OPEN)}}):
        raise HTTPException(status_code=409, detail="This client has another open form already")
    await db.welcome_forms.update_one({"id": fid}, {"$set": {"status": "started" if f.get("done_parts") else "sent", "asked_at": w.now(), "last_at": w.now(), "reopened_at": w.now()}})
    return await one_form(fid, user)


class UseIn(BaseModel):
    use: List[str] = []                                   # take the client's word for these
    keep: List[str] = []                                  # ours is right for these


@router.post("/welcome-forms/{fid}/use")
async def use_answers(fid: str, body: UseIn, user: dict = Depends(get_current_user)):
    f, client = await _form(fid, user, True)
    if body.use:
        used = await w.take_over(f, client, body.use)
        if used:
            await log_activity(user, "client_updated", "client", client["id"], f"{client['name']}: {', '.join(r['label'] for r in used)[:150]}")
    if body.keep:
        await db.welcome_forms.update_one({"id": fid}, {"$addToSet": {"kept_ours": {"$each": [k[:40] for k in body.keep][:40]}}})
    return await one_form(fid, user)


@router.post("/welcome-forms/{fid}/seen")
async def seen(fid: str, user: dict = Depends(get_current_user)):
    f, _ = await _form(fid, user)
    if f["status"] == "done" and not f.get("seen_at") and not user.get("is_agent"):
        await db.welcome_forms.update_one({"id": fid}, {"$set": {"seen_at": w.now()}})
    return {"ok": True}


@router.get("/welcome-forms/{fid}/files/{file_id}")
async def team_file(fid: str, file_id: str, user: dict = Depends(get_current_user)):
    f, _ = await _form(fid, user)
    x = next((x for x in f.get("files") or [] if x["id"] == file_id), None)
    if not x:
        raise HTTPException(status_code=404, detail="File not found")
    from storage import get_object
    try:
        data, _ = await asyncio.to_thread(get_object, x["path"])
    except Exception:
        raise HTTPException(status_code=502, detail="This file couldn't be read. Ask the client to add it again.")
    # always a download: a drawing (svg) can hold a script, and must never run as a page of ours
    return Response(content=data, media_type=w.FILE_TYPES[x["ext"]][0] if x["ext"] in w.SHOWN_AS_PICTURE else "application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(x['name'])}", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


class TranslateIn(BaseModel):
    texts: List[str] = Field(max_length=120)


@router.post("/welcome-forms/translate")
async def translate(body: TranslateIn, user: dict = Depends(get_current_user)):
    """Our own questions in Tamil, by the AI set up in Settings → AI. Somebody should read them before they go out."""
    _team(user, True)
    from routes_ai import AIUnavailable
    texts = [w.lines(t, 600) for t in body.texts]
    if not any(texts):
        return {"texts": texts}
    try:
        return {"texts": await w.to_tamil(texts)}
    except AIUnavailable as e:
        raise HTTPException(status_code=400, detail=str(e))


# ───────────────────────────── the client's side, without a login ─────────────────────────────
_hits: Dict[str, List[float]] = {}


def _not_too_fast(request: Request, token: str, most: int = 240) -> None:
    """A person never saves that often; a script would."""
    ip = client_ip(request)
    if ip in ("", "127.0.0.1", "::1", "localhost", "testclient"):
        return
    t, key = time.time(), f"{ip}|{token[:12]}"
    if len(_hits) > 5000:
        _hits.clear()
    _hits[key] = [h for h in _hits.get(key, []) if t - h < 3600]
    if len(_hits[key]) >= most:
        raise HTTPException(status_code=429, detail="Too many changes in a short time. Please try again later.")
    _hits[key].append(t)


def _over(f: dict) -> bool:
    """Closed by us, sent two weeks ago, or never finished in half a year: the link shows nothing any more."""
    old = lambda at, days: at and datetime.fromisoformat(at) < datetime.now(timezone.utc) - timedelta(days=days)      # noqa: E731
    return f["status"] == "closed" or (f["status"] == "done" and old(f.get("done_at"), 14)) or (f["status"] in w.OPEN and old(f.get("reopened_at") or f["created_at"], 180))


async def _by_token(token: str, open_only: bool = True) -> tuple:
    f = await db.welcome_forms.find_one({"token": token}, {"_id": 0}) if token and 16 <= len(token) <= 80 else None
    client = await db.clients.find_one({"id": f["client_id"]}, {"_id": 0, "credentials": 0}) if f else None
    if not client:
        raise HTTPException(status_code=404, detail="This link isn't valid any more")
    if open_only and _over(f):
        raise HTTPException(status_code=410, detail="This form is finished. Thank you!")
    return f, client


async def _company() -> Dict[str, Any]:
    from routes_billing import company_profile
    co = await company_profile()
    return {k: co.get(k) for k in ("legal_name", "trade_name", "logo", "email", "phone")}


@router.get("/share/welcome/{token}")
async def open_link(token: str):
    f, client = await _by_token(token, open_only=False)
    if _over(f):
        return {"status": "closed", "company": await _company()}
    from routes_billing import STATES
    return {**w.for_client(f, client), "company": await _company(), "states": [[k, v] for k, v in sorted(STATES.items(), key=lambda s: s[1]) if k != "97"]}


@router.post("/share/welcome/{token}/open")
async def opened(token: str, request: Request):
    """The page says so when a client opens it (it stays quiet when somebody signed in to the app has a look)."""
    _not_too_fast(request, token)
    f, _ = await _by_token(token)
    if f["status"] == "sent":
        await db.welcome_forms.update_one({"id": f["id"], "status": "sent"}, {"$set": {"status": "opened", "opened_at": w.now(), "last_at": w.now()}})
    return {"ok": True}


@router.put("/share/welcome/{token}/{part}")
async def save_part(token: str, part: str, body: Dict[str, Any], request: Request):
    """One part of the form. Wrong entries come back by field, and nothing of that part is saved until they're right.
    more: there's another page of the same part to come (a long list of questions)."""
    _not_too_fast(request, token)
    f, client = await _by_token(token)
    if part not in w.parts_of(f):
        raise HTTPException(status_code=404, detail="This form has no such part")
    clean, bad = w.read_part(f, part, body.get("values"))
    if bad:
        return JSONResponse(status_code=400, content={"detail": "Please check the marked fields", "problems": bad})
    if part == "accounts":
        clean = await w.keep_logins(f, client, clean)
    await db.welcome_forms.update_one({"id": f["id"]}, {"$set": {f"answers.{part}": clean, "last_at": w.now(), **({"status": "started"} if f["status"] in ("sent", "opened") else {}), **({} if f.get("opened_at") else {"opened_at": w.now()})},
                                                        **({} if body.get("more") is True else {"$addToSet": {"done_parts": part}})})
    f, _ = await _by_token(token)
    return {"answers": w.for_client(f, client)["answers"], "done_parts": f.get("done_parts") or [], "status": f["status"]}


@router.post("/share/welcome/{token}/files")
async def add_file(token: str, request: Request, kind: str = Form("file"), file: UploadFile = File(...)):
    _not_too_fast(request, token, 60)
    f, client = await _by_token(token)
    if "brand" not in w.parts_of(f):
        raise HTTPException(status_code=404, detail="This form takes no files")
    ext = (file.filename or "").rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else ""
    if ext not in w.FILE_TYPES:
        raise HTTPException(status_code=400, detail="type")
    data = await file.read(w.FILE_MOST + 1)
    have = f.get("files") or []
    if len(data) > w.FILE_MOST:
        raise HTTPException(status_code=400, detail="size")
    if len(have) >= w.MOST_FILES or sum(x["size"] for x in have) + len(data) > w.FILES_MOST:
        raise HTTPException(status_code=400, detail="many")
    begin = w.FILE_TYPES[ext][1]
    if len(data) < 4 or (begin and not data.startswith(begin)):
        raise HTTPException(status_code=400, detail="broken")
    from storage import APP_NAME, put_object
    fid = uuid.uuid4().hex
    name = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", " ", file.filename or "").strip()[-120:] or f"file.{ext}"
    kept = await asyncio.to_thread(put_object, f"{APP_NAME}/welcome/{f['id']}/{fid}.{ext}", data, w.FILE_TYPES[ext][0])
    row = {"id": fid, "name": name, "ext": ext, "size": len(data), "kind": "logo" if kind == "logo" else "file", "path": kept["path"], "at": w.now()}
    await db.welcome_forms.update_one({"id": f["id"]}, {"$push": {"files": row}, "$set": {"last_at": w.now(), **({"status": "started"} if f["status"] in ("sent", "opened") else {})}})
    return {k: row[k] for k in ("id", "name", "size", "kind")}


@router.delete("/share/welcome/{token}/files/{file_id}")
async def drop_file(token: str, file_id: str):
    f, _ = await _by_token(token)
    x = next((x for x in f.get("files") or [] if x["id"] == file_id), None)
    if x:
        await db.welcome_forms.update_one({"id": f["id"]}, {"$pull": {"files": {"id": file_id}}})
        from storage import delete_object
        await asyncio.to_thread(delete_object, x["path"])
    return {"ok": True}


class DoneIn(BaseModel):
    name: str = Field("", max_length=120)
    website_url_hp: str = ""                              # people never see this field


@router.post("/share/welcome/{token}/done")
async def finish(token: str, body: DoneIn, request: Request):
    _not_too_fast(request, token)
    f, client = await _by_token(token)
    if body.website_url_hp.strip():
        return {"ok": True}
    if not f.get("answers") and not f.get("files"):
        raise HTTPException(status_code=400, detail="Please fill in at least one part first")
    await w.finish(f, client, body.name)
    return {"ok": True, "status": "done"}


@router.get("/portal/welcome")
async def in_the_portal(pu: dict = Depends(get_portal_user)):
    """For the client login: a form that still waits for them."""
    f = await db.welcome_forms.find_one({"client_id": pu["client_id"], "status": {"$in": list(w.OPEN)}}, {"_id": 0})
    return {"path": f"/welcome/{f['token']}", "progress": {k: w.progress(f)[k] for k in ("parts", "done")}} if f and not _over(f) else {"path": None}
