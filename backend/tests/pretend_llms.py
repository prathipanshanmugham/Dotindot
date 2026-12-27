"""Pretend LLM providers for the tests: what OpenAI, Claude, OpenRouter, DeepSeek and ElevenLabs answer about costs and balances, in the shape their documentation
shows (read on 27 December 2026), and the exchange rates. The tests write what there is: POST /stub/_llm {"openai": {...}}; what was asked is in GET /stub/_llm."""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

START = {
    "asked": [], "fail": {},                                    # fail: {"path part": [status, body]}
    "openai": {"key": "sk-admin-reader000000000001", "projects": [], "keys": {}, "costs": [], "page": 1000},
    "anthropic": {"key": "sk-ant-admin01-reader0000000001", "workspaces": [], "keys": [], "costs": [], "today": True, "beta": True},
    "openrouter": {"key": "sk-or-v1-manager0000000000000001", "credits": 0, "used": 0, "keys": [], "activity": []},
    "deepseek": {"key": "sk-deepseek000000000001", "balance": "0", "currency": "USD"},
    "elevenlabs": {"key": "sk_elevenlabs00000000001", "used": 0, "limit": 100000, "tier": "creator", "resets": 0},
    "rates": {"INR": 92.4, "EUR": 0.86, "GBP": 0.74, "CNY": 7.05},
    "models": [{"id": "anthropic/claude-sonnet-5.6", "canonical_slug": "anthropic/claude-sonnet-5.6-20261020", "pricing": {"prompt": "0.000002", "completion": "0.00001", "input_cache_read": "0.0000001", "input_cache_write": "0.0000025"}},
               {"id": "openai/gpt-6-astra", "canonical_slug": "openai/gpt-6-astra-2026-09-30", "pricing": {"prompt": "0.00000125", "completion": "0.00001", "input_cache_read": "0.000000125"}},
               {"id": "google/gemini-3.5-flash", "canonical_slug": "google/gemini-3.5-flash", "pricing": {"prompt": "0.0000003", "completion": "0.0000025"}},
               {"id": "deepseek/deepseek-v4:free", "pricing": {"prompt": "0", "completion": "0"}}],
}
NOW: dict = {}


def fresh() -> None:
    import copy
    NOW.clear()
    NOW.update(copy.deepcopy(START))


fresh()


def _said(status: int, text: str, code: str = "") -> JSONResponse:
    return JSONResponse({"error": {"message": text, "type": "invalid_request_error", "code": code}}, status_code=status)


def _day(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def llm_stub() -> APIRouter:
    r = APIRouter()

    def hit(request: Request):
        NOW["asked"].append({"path": request.url.path.split("/stub/")[-1], "query": sorted(request.query_params.multi_items()), "beta": request.headers.get("anthropic-beta", "")})
        for part, (status, body) in NOW["fail"].items():
            if part in request.url.path:
                return JSONResponse(body, status_code=status)
        return None

    @r.post("/stub/_llm")
    async def put(request: Request):
        for k, v in (await request.json()).items():
            if k == "_fresh":
                fresh()
            elif isinstance(v, dict) and k in NOW and k != "fail":
                NOW[k].update(v)
            else:
                NOW[k] = v
        return {"ok": True}

    @r.get("/stub/_llm")
    async def get():
        return NOW

    # ── OpenAI ──
    def openai(request: Request):
        bad = hit(request)
        if bad:
            return bad
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if key == NOW["openai"]["key"]:
            return None
        return _said(403, "You have insufficient permissions for this operation. Missing scopes: api.usage.read.") if key.startswith("sk-proj-") else _said(401, f"Incorrect API key provided: {key}.", "invalid_api_key")

    @r.get("/stub/openai/organization/costs")
    async def costs(request: Request, start_time: int, end_time: int = 0, limit: int = 7, page: str = "", bucket_width: str = "1d"):
        bad = openai(request)
        if bad:
            return bad
        if not 1 <= limit <= 180 or bucket_width != "1d" or start_time % 86400:
            return _said(400, "Invalid 'limit' or 'bucket_width'")
        by = request.query_params.getlist("group_by")
        end = end_time or int(datetime.now(timezone.utc).timestamp())
        first = start_time + int(page or 0) * 86400
        out, t = [], first
        while t < end and len(out) < min(limit, NOW["openai"]["page"]):
            groups: dict = {}
            for c in NOW["openai"]["costs"]:                     # {day, project, key, item, usd}
                if c["day"] == _day(t):
                    k = (c.get("project") if "project_id" in by else None, c.get("key") if "api_key_id" in by else None, c.get("item") if "line_item" in by else None)
                    groups[k] = groups.get(k, 0) + c["usd"]
            out.append({"object": "bucket", "start_time": t, "end_time": t + 86400, "results": [
                {"object": "organization.costs.result", "amount": {"value": str(v), "currency": "usd"}, "line_item": k[2], "project_id": k[0], "api_key_id": k[1], "organization_id": "org-1"} for k, v in groups.items()]})
            t += 86400
        more = t < end
        return {"object": "page", "data": out, "has_more": more, "next_page": str((t - start_time) // 86400) if more else None}

    @r.get("/stub/openai/organization/projects")
    async def projects(request: Request, limit: int = 20, after: str = ""):
        return openai(request) or _list(NOW["openai"]["projects"], limit, after)

    @r.get("/stub/openai/organization/projects/{pid}/api_keys")
    async def project_keys(pid: str, request: Request, limit: int = 20, after: str = ""):
        return openai(request) or _list(NOW["openai"]["keys"].get(pid, []), limit, after)

    def _list(rows, limit, after):
        start = next((n + 1 for n, x in enumerate(rows) if x["id"] == after), 0)
        got = rows[start:start + limit]
        return {"object": "list", "data": got, "first_id": got[0]["id"] if got else None, "last_id": got[-1]["id"] if got else None, "has_more": start + limit < len(rows)}

    # ── Claude ──
    def claude(request: Request):
        bad = hit(request)
        if bad:
            return bad
        key = request.headers.get("x-api-key", "")
        if not request.headers.get("anthropic-version"):
            return _said(400, "anthropic-version: header is required")
        if key == NOW["anthropic"]["key"]:
            return None
        return JSONResponse({"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}, status_code=401)

    def span(request: Request):
        a, b = date.fromisoformat(request.query_params["starting_at"][:10]), date.fromisoformat(request.query_params["ending_at"][:10])
        today = datetime.now(timezone.utc).date()
        if (b - a).days > 31 or b <= a or (b > today and not NOW["anthropic"]["today"]):
            return None
        return a.isoformat(), b.isoformat()

    @r.get("/stub/anthropic/v1/organizations/analytics/cost")
    async def analytics(request: Request, limit: int = 100, page: str = ""):
        bad = claude(request)
        if bad:
            return bad
        if not NOW["anthropic"]["beta"] or request.headers.get("anthropic-beta") != "analytics-usage-cost-2026-08-24":
            return _said(404, "Not found")
        s = span(request)
        if not s:
            return _said(400, "ending_at: must be within 31 days of starting_at and not in the future")
        by, groups = request.query_params.getlist("group_by[]"), {}
        for c in NOW["anthropic"]["costs"]:                      # {day, key, workspace, model, usd}
            if s[0] <= c["day"] < s[1]:
                k = (c["day"], *(c.get({"api_key_id": "key", "workspace_id": "workspace", "model": "model"}[g]) for g in by))
                groups[k] = groups.get(k, 0) + c["usd"] * 100
        rows = [{"starting_at": f"{k[0]}T00:00:00Z", "ending_at": f"{date.fromisoformat(k[0]) + timedelta(days=1)}T00:00:00Z", "group": dict(zip(by, k[1:])), "cost": {"amount": f"{v:.6f}", "currency": "USD"}}
                for k, v in sorted(groups.items(), key=str)]
        start = int(page or 0)
        more = start + limit < len(rows)
        return {"data": rows[start:start + limit], "has_more": more, "next_page": str(start + limit) if more else None}

    @r.get("/stub/anthropic/v1/organizations/cost_report")
    async def older(request: Request, limit: int = 7, page: str = ""):
        bad = claude(request)
        if bad:
            return bad
        s = span(request)
        if not s or limit > 31:
            return _said(400, "ending_at: invalid")
        days, d = [], date.fromisoformat(s[0])
        while d.isoformat() < s[1]:
            groups: dict = {}
            for c in NOW["anthropic"]["costs"]:
                if c["day"] == d.isoformat():
                    groups[(c.get("workspace"), c.get("model"))] = groups.get((c.get("workspace"), c.get("model")), 0) + c["usd"] * 100
            days.append({"starting_at": f"{d}T00:00:00Z", "ending_at": f"{d + timedelta(days=1)}T00:00:00Z", "results": [
                {"currency": "USD", "amount": f"{v:.4f}", "workspace_id": k[0], "model": k[1], "description": f"{k[1]} usage", "cost_type": "tokens"} for k, v in groups.items()]})
            d += timedelta(days=1)
        return {"data": days, "has_more": False, "next_page": None}

    @r.get("/stub/anthropic/v1/organizations/workspaces")
    async def workspaces(request: Request, limit: int = 20, after_id: str = ""):
        return claude(request) or _list(NOW["anthropic"]["workspaces"], limit, after_id)

    @r.get("/stub/anthropic/v1/organizations/api_keys")
    async def claude_keys(request: Request, limit: int = 20, after_id: str = ""):
        return claude(request) or _list(NOW["anthropic"]["keys"], limit, after_id)

    # ── OpenRouter ──
    def router(request: Request):
        bad = hit(request)
        if bad:
            return bad
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if key == NOW["openrouter"]["key"]:
            return None
        return _said(403, "Only management keys can perform this operation") if key.startswith("sk-or-") else _said(401, "No auth credentials found")

    @r.get("/stub/openrouter/credits")
    async def credits(request: Request):
        return router(request) or {"data": {"total_credits": NOW["openrouter"]["credits"], "total_usage": NOW["openrouter"]["used"]}}

    @r.get("/stub/openrouter/keys")
    async def router_keys(request: Request, offset: int = 0):
        return router(request) or {"data": NOW["openrouter"]["keys"][offset:offset + 100]}

    @r.get("/stub/openrouter/activity")
    async def activity(request: Request, api_key_hash: str = ""):
        return router(request) or {"data": [{k: v for k, v in x.items() if k != "hash"} for x in NOW["openrouter"]["activity"] if not api_key_hash or x.get("hash") == api_key_hash]}

    @r.get("/stub/openrouter/models")
    async def models(request: Request):
        return hit(request) or {"data": NOW["models"]}

    # ── the others ──
    @r.get("/stub/deepseek/user/balance")
    async def deepseek(request: Request):
        bad = hit(request)
        if bad:
            return bad
        if request.headers.get("authorization", "") != f"Bearer {NOW['deepseek']['key']}":
            return _said(401, "Authentication Fails (no such user)")
        d = NOW["deepseek"]
        return {"is_available": float(d["balance"]) > 0, "balance_infos": [{"currency": d["currency"], "total_balance": d["balance"], "granted_balance": "0.00", "topped_up_balance": d["balance"]}]}

    @r.get("/stub/elevenlabs/v1/user/subscription")
    async def elevenlabs(request: Request):
        bad = hit(request)
        if bad:
            return bad
        e = NOW["elevenlabs"]
        if request.headers.get("xi-api-key", "") != e["key"]:
            return JSONResponse({"detail": {"status": "missing_permissions", "message": "The API key you used is missing the permission user_read to execute this operation."}}, status_code=401)
        return {"tier": e["tier"], "character_count": e["used"], "character_limit": e["limit"], "next_character_count_reset_unix": e["resets"], "status": "active"}

    @r.get("/stub/rates/latest")
    async def rates(request: Request, base: str = "EUR", symbols: str = ""):
        return hit(request) or {"amount": 1.0, "base": base, "date": "2026-12-25", "rates": {k: v for k, v in NOW["rates"].items() if not symbols or k in symbols.split(",")}}
    return r


def env(stub: str) -> dict:
    """What the app has to be started with so that it asks these (DOT_RIG=1 too)."""
    return {"DOT_OPENAI_API": f"{stub}/openai", "DOT_ANTHROPIC_API": f"{stub}/anthropic", "DOT_OPENROUTER_API": f"{stub}/openrouter", "DOT_DEEPSEEK_API": f"{stub}/deepseek",
            "DOT_ELEVENLABS_API": f"{stub}/elevenlabs", "DOT_RATES_API": f"{stub}/rates"}
