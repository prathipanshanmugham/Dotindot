"""A pretend Meta (graph.facebook.com) and a pretend AI for the tests: messages, WhatsApp files, the app's subscriptions, pages, lead forms and leads.
State is set by the tests: POST /stub/_meta {"media": {...}, "pages": {...}, "leads": {...}, "fail": {"path part": [status, error]}}; what the app did is in GET /stub/_meta."""
import asyncio
import copy
import json
import time
import uuid
from urllib.parse import parse_qs

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

START = {"sent": [], "asked": [], "script": [], "subs": {}, "waba": {}, "media": {}, "pages": {}, "forms": {}, "leads": {}, "fail": {}, "calls": [], "hear": {}, "tokens": {}, "exchange": {}, "numbers": {"555": {"display_phone_number": "+91 80 4710 2000", "verified_name": "Dotindot Creative"}}}
META = {}


def fresh() -> None:
    """Nothing sent, nothing asked: every test file starts with an empty pretend Meta, whichever ran before it in the same process."""
    META.clear()
    META.update(copy.deepcopy(START))


fresh()


def pretend_ai_and_messages() -> APIRouter:
    """What the bigger test server has of its own: sending messages, and an AI whose answers the test writes (META["script"]: [{match, reply, status}])."""
    r = APIRouter()

    @r.post("/stub/graph/{ver}/{pid}/messages")
    async def messages(ver: str, pid: str, request: Request):
        body = await request.json()
        META["sent"].append({"pid": pid, "auth": request.headers.get("authorization", ""), "body": body})
        if body.get("status") == "read":
            return {"success": True}
        if str(body.get("to") or "").endswith("131047"):
            return JSONResponse({"error": {"message": "(#131047) Re-engagement message", "code": 131047}}, status_code=400)
        if META["fail"].get("messages"):
            return JSONResponse({"error": META["fail"]["messages"][1]}, status_code=META["fail"]["messages"][0])
        return {"messages": [{"id": "wamid.OUT" + uuid.uuid4().hex[:12]}]}

    @r.post("/stub/ai/chat/completions")
    async def ai(request: Request):
        body = await request.json()
        META["asked"].append(body)
        said = [m["content"] for m in body["messages"] if m["role"] == "user"][-1]
        rule = next((x for x in META["script"] if x["match"] in said), None)
        if not rule or rule.get("status", 200) != 200:
            return JSONResponse({"error": {"message": "No credit left"}}, status_code=(rule or {}).get("status", 503))
        await asyncio.sleep(rule.get("wait", 0))
        return {"choices": [{"message": {"content": rule["reply"]}}], **({"usage": rule["usage"]} if rule.get("usage") else {})}
    return r


def meta_stub(port: int, own: int = 0) -> APIRouter:
    """port: where the app answers. own: where this pretend Meta answers, when that is somewhere else."""
    r = APIRouter()

    def err(msg, code=100, status=400, **more):
        return JSONResponse({"error": {"message": msg, "code": code, **more}}, status_code=status)

    def failing(path):
        for part, (status, error) in META["fail"].items():
            if part in path:
                return JSONResponse({"error": error}, status_code=status)
        return None

    async def fields(request):
        raw = (await request.body()).decode()
        try:
            return json.loads(raw)
        except ValueError:
            return {k: v[0] for k, v in parse_qs(raw).items()}

    @r.post("/stub/_meta")
    async def put(request: Request):
        for k, v in (await request.json()).items():
            if v is None:
                META[k] = type(META[k])()
            elif isinstance(v, dict) and k != "fail":
                META[k].update(v)
            else:
                META[k] = v
        return {"ok": True}

    @r.get("/stub/_meta")
    async def get():
        return META

    @r.get("/stub/graph/_files/{media}")
    async def file(media: str, request: Request):
        m = META["media"].get(media)
        if not m or not request.headers.get("authorization", "").startswith("Bearer "):
            return Response(status_code=404)
        import base64
        return Response(content=base64.b64decode(m["b64"]), media_type=m.get("mime_type") or "application/octet-stream")

    @r.post("/stub/hear/audio/transcriptions")
    async def hear(request: Request):
        form = await request.form()
        data = await form["file"].read()
        META["calls"].append({"what": "hear", "model": form.get("model"), "size": len(data), "name": form["file"].filename})
        text = next((v for k, v in META["hear"].items() if k.encode() in data), None)
        return {"text": text} if text is not None else err("unsupported audio", 400)

    @r.get("/stub/hear/models")
    async def models():
        return {"data": []}

    @r.get("/stub/graph/{ver}/{app}/subscriptions")
    async def subs(ver: str, app: str, request: Request):
        return {"data": [{"object": o, **s} for o, s in META["subs"].get(app, {}).items()]}

    @r.post("/stub/graph/{ver}/{app}/subscriptions")
    async def subscribe(ver: str, app: str, request: Request):
        b, bad = await fields(request), failing(f"{app}/subscriptions")
        META["calls"].append({"what": "subscriptions", "app": app, "auth": request.headers.get("authorization", ""), "body": b})
        if bad:
            return bad
        path = "/" + b["callback_url"].split("://", 1)[1].split("/", 1)[1]
        async with httpx.AsyncClient() as cx:                       # Meta knocks at the address before it says yes
            k = await cx.get(f"http://127.0.0.1:{port}{path}", params={"hub.mode": "subscribe", "hub.challenge": "1158201444", "hub.verify_token": b["verify_token"]})
        if k.status_code != 200 or k.text != "1158201444":
            return err("(#2200) Callback verification failed", 2200)
        META["subs"].setdefault(app, {})[b["object"]] = {"callback_url": b["callback_url"], "active": True, "fields": [{"name": f, "version": "v25.0"} for f in b["fields"].split(",")]}
        return {"success": True}

    @r.post("/stub/graph/{ver}/{oid}/subscribed_apps")
    async def subscribed(ver: str, oid: str, request: Request):
        b, bad = {**dict(request.query_params), **(await fields(request))}, failing(f"{oid}/subscribed_apps")
        META["calls"].append({"what": "subscribed_apps", "id": oid, "auth": request.headers.get("authorization", ""), "body": b})
        if bad:
            return bad
        META["waba"][oid] = b or True
        return {"success": True}

    @r.delete("/stub/graph/{ver}/{oid}/subscribed_apps")
    async def unsubscribed(ver: str, oid: str, request: Request):
        META["calls"].append({"what": "unsubscribed", "id": oid})
        META["waba"].pop(oid, None)
        return {"success": True}

    @r.get("/stub/graph/{ver}/me/accounts")
    async def accounts(ver: str, request: Request):
        bad = failing("me/accounts")
        if bad:
            return bad
        token = request.headers.get("authorization", "")[7:]
        rows = [{"id": k, "name": p["name"], "access_token": p["token"], "tasks": p.get("tasks", ["ADVERTISE", "MANAGE"])} for k, p in META["pages"].items() if token in p.get("users", [])]
        limit, after = int(request.query_params.get("limit", 25)), int(request.query_params.get("after") or 0)
        part = rows[after:after + limit]
        return {"data": part, "paging": {"cursors": {"after": str(after + limit)}, **({"next": "yes"} if after + limit < len(rows) else {})}}

    @r.get("/stub/graph/{ver}/{oid}/leadgen_forms")
    async def forms(ver: str, oid: str, request: Request):
        bad = failing(f"{oid}/leadgen_forms")
        if bad:
            return bad
        p = META["pages"].get(oid)
        if not p or request.headers.get("authorization", "")[7:] != p["token"]:
            return err("(#190) This method must be called with a Page Access Token", 190)
        return {"data": [{"id": k, "name": f["name"], "status": f.get("status", "ACTIVE"), "leads_count": sum(1 for x in META["leads"].values() if x["form_id"] == k)} for k, f in META["forms"].items() if f["page"] == oid]}

    @r.get("/stub/graph/{ver}/{oid}/leads")
    async def leads(ver: str, oid: str, request: Request):
        bad = failing(f"{oid}/leads")
        if bad:
            return bad
        since = 0
        for f in json.loads(request.query_params.get("filtering") or "[]"):
            if f["field"] == "time_created":
                since = int(f["value"])
        rows = sorted((x for x in META["leads"].values() if x["form_id"] == oid and x.get("at", time.time()) > since), key=lambda x: -x.get("at", 0))
        limit, after = int(request.query_params.get("limit", 25)), int(request.query_params.get("after") or 0)
        part = rows[after:after + limit]
        return {"data": [{k: v for k, v in x.items() if k not in ("at",)} for x in part], "paging": {"cursors": {"after": str(after + limit)}, **({"next": "yes"} if after + limit < len(rows) else {})}}

    @r.get("/stub/graph/{ver}/oauth/access_token")
    async def exchange(ver: str, request: Request):
        q = request.query_params
        META["calls"].append({"what": "exchange", "app": q.get("client_id"), "secret": bool(q.get("client_secret"))})
        long = META["exchange"].get(q.get("fb_exchange_token"))
        return {"access_token": long, "token_type": "bearer"} if long else err("This token can't be exchanged", 100)

    @r.get("/stub/graph/{ver}/debug_token")
    async def debug_token(ver: str, request: Request):
        t = META["tokens"].get(request.query_params.get("input_token"))
        return {"data": {"is_valid": False, "error": {"code": 190}} if not t else {"is_valid": True, "expires_at": 0, **t}}

    @r.get("/stub/graph/{ver}/{oid}")
    async def node(ver: str, oid: str, request: Request):
        bad = failing(f"/{oid}?")
        if bad:
            return bad
        if not request.headers.get("authorization", "").startswith("Bearer "):
            return err("An access token is required", 104, 401)
        if request.headers["authorization"] == "Bearer EXPIRED-TOKEN-0000000":
            return err("Error validating access token: Session has expired", 190, 401)
        if oid in META["media"]:
            m = META["media"][oid]
            return {"url": m.get("url") or f"http://127.0.0.1:{own or port}/stub/graph/_files/{oid}", "mime_type": m.get("mime_type"), "file_size": m.get("size", 10), "id": oid}
        if oid in META["leads"]:
            x, page = META["leads"][oid], META["pages"].get(META["forms"].get(META["leads"][oid]["form_id"], {}).get("page"), {})
            if request.headers["authorization"][7:] != page.get("token"):
                return err("(#190) This method must be called with a Page Access Token", 190)
            if page.get("no_ads") and "ad_name" in request.query_params.get("fields", ""):
                return err("(#200) Requires ads_read permission", 200, 403)
            return {k: v for k, v in x.items() if k != "at"}
        if oid in META["forms"]:
            return {"id": oid, "name": META["forms"][oid]["name"]}
        if oid in META["numbers"]:
            return {**META["numbers"][oid], "id": oid}
        if oid in META["pages"]:
            return {"id": oid, "name": META["pages"][oid]["name"]}
        return err(f"Unsupported get request. Object with ID '{oid}' does not exist", 100, 400)

    return r
