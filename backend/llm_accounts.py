"""v4.11 LLM accounts: what is left at each provider, what every key used, and for which client (Finance → API Credits).

An account is connected with a key that reads costs. From then on:
  • OpenAI and Claude report what each API key cost, day by day. Neither says what is left, so somebody types in the balance they see there now and then,
    and everything used since is taken off it (a "balance" entry, see balance_of).
  • OpenRouter reports both. DeepSeek and ElevenLabs only say what is left; what was used is how far that went down.
  • Google shows neither to a key: there the app counts its own use (llm_usage.py) and the balance is typed in.

api_accounts      the account (name, currency, ₹ rate, limits). connected: it has a key in api_account_keys (encrypted, never sent out)
api_sources       a key at the provider, and whom it is for: a client, ourselves ("own") or nobody yet
api_reports       what the provider reported: account, day, source, model → amount
api_credit_txns   what everybody reads (balances, reports, client profit). Typed-in entries, and the lines derive() writes: source "report" or "app"
api_balance_days  what was left at the end of each day, where the provider says so

The key the app itself works with serves many clients at once. The provider reports it as one key; our own count (ai_usage_days) says who it was for.

Read in the providers' documentation on 27 December 2026: OpenAI organization/costs, Claude's Usage and Cost Analytics API (beta) with the older
cost_report as a fallback, OpenRouter credits, keys and activity, DeepSeek user/balance, ElevenLabs user/subscription.
"""
import asyncio
import logging
import os
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

import httpx
from pymongo import UpdateOne

import llm_usage as usage
from auth import decrypt_secret
from clock import ist_today, utc_today
from database import db, ensure_index
from infra_checks import RIG
from llm_usage import digest, now_iso

log = logging.getLogger(__name__)
DAY = timedelta(days=1)


def _base(env: str, real: str) -> str:
    return ((RIG and os.environ.get(env)) or real).rstrip("/")


OPENAI = _base("DOT_OPENAI_API", "https://api.openai.com/v1")
CLAUDE = _base("DOT_ANTHROPIC_API", "https://api.anthropic.com")
OPENROUTER = _base("DOT_OPENROUTER_API", "https://openrouter.ai/api/v1")
DEEPSEEK = _base("DOT_DEEPSEEK_API", "https://api.deepseek.com")
ELEVENLABS = _base("DOT_ELEVENLABS_API", "https://api.elevenlabs.io")
RATES = _base("DOT_RATES_API", "https://api.frankfurter.dev/v1")

# balance: "live" = the provider says what is left, "checked" = somebody types it in now and then. by_key: costs come for every key.
CONNECT: Dict[str, Dict[str, Any]] = {
    "openai": {"label": "OpenAI", "models": "ChatGPT models", "key": "Admin key", "starts": "sk-admin-", "url": "https://platform.openai.com/settings/organization/admin-keys",
               "balance": "checked", "by_key": True, "billing": "https://platform.openai.com/settings/organization/billing/overview",
               "steps": ["Open Admin keys at OpenAI. Only owners of the organisation see them.", "Create a key, choose Read only, and copy it."],
               "wrong": "Costs need an admin key, which starts with sk-admin-."},
    "anthropic": {"label": "Claude", "models": "Claude models", "key": "Admin key", "starts": "sk-ant-admin", "url": "https://platform.claude.com/settings/admin-keys",
                  "balance": "checked", "by_key": True, "billing": "https://platform.claude.com/settings/billing",
                  "steps": ["Open Admin keys in the Claude Console. A single-person account first sets up an organisation there, under Settings → Organization.", "Create an admin key and copy it."],
                  "wrong": "Costs need an admin key, which starts with sk-ant-admin."},
    "openrouter": {"label": "OpenRouter", "models": "Many models on one account", "key": "Management key", "starts": "sk-or-", "url": "https://openrouter.ai/settings/management-keys",
                   "balance": "live", "by_key": True, "billing": "https://openrouter.ai/settings/credits",
                   "steps": ["Open Management keys at OpenRouter.", "Create a key and copy it. It can't be used to run a model."],
                   "wrong": "The balance needs a management key. An ordinary key can't read it."},
    "deepseek": {"label": "DeepSeek", "models": "DeepSeek models", "key": "API key", "starts": "sk-", "url": "https://platform.deepseek.com/api_keys", "balance": "live", "by_key": False,
                 "billing": "https://platform.deepseek.com/top_up", "steps": ["Open API keys at DeepSeek.", "Create a key and copy it."], "wrong": ""},
    "elevenlabs": {"label": "ElevenLabs", "models": "Voices", "key": "API key", "starts": "sk_", "url": "https://elevenlabs.io/app/settings/api-keys", "balance": "live", "by_key": False,
                   "billing": "https://elevenlabs.io/app/subscription", "steps": ["Open API keys at ElevenLabs.", "Create a key that may read the user, and copy it."],
                   "wrong": "The key needs the permission to read the user."},
}
GOOGLE_NOTE = "Google shows the balance only in AI Studio, and no key can read it. This app counts its own Gemini use; type in the balance you see there."
KEY_RE = re.compile(r"^[\x21-\x7e]{12,400}$")
LABEL = {"openai": "OpenAI", "anthropic": "Claude", "google": "Google Gemini", "openrouter": "OpenRouter", "deepseek": "DeepSeek", "elevenlabs": "ElevenLabs", "xai": "Grok (xAI)",
         "groq": "Groq", "mistral": "Mistral", "perplexity": "Perplexity"}
HOSTS = {"api.deepseek.com": "deepseek", "api.x.ai": "xai", "api.groq.com": "groq", "api.mistral.ai": "mistral", "api.perplexity.ai": "perplexity", "openrouter.ai": "openrouter",
         "api.openai.com": "openai", "generativelanguage.googleapis.com": "google", "api.anthropic.com": "anthropic"}      # a "custom" provider in Settings → AI
AUTO = ("report", "app")                       # who wrote a usage line: nobody typed these
PUT_IN = ("topup", "refund", "adjustment")     # entries that change a balance, other than use
DEFAULT_FX = {"INR": 1.0, "USD": 92.0, "EUR": 107.0, "GBP": 124.0, "AED": 25.0, "CNY": 13.0}      # ₹, until the first look at today's rates


# ───────────────────────── asking a provider ─────────────────────────
class ProviderError(Exception):
    def __init__(self, text: str, status: int = 0):
        super().__init__(text)
        self.status = status


@dataclass
class Report:
    since: str                                                                      # the first day the rows cover; what was known from then on is replaced
    sources: Dict[str, dict] = field(default_factory=dict)                           # its name for a key → {name, hint, group, gone}
    rows: Dict[Tuple[str, str, str], List[float]] = field(default_factory=dict)      # (day, source, model) → [amount, tokens]
    live: Optional[dict] = None                                                      # {left, currency, of, resets_on}
    drop: bool = False                                                               # no costs, only what is left
    late: Set[str] = field(default_factory=set)                                      # days the provider may not have ready: what we knew about them stays until it does

    def add(self, day: str, source: str, model: str, amount: float, tokens: float = 0) -> None:
        if day >= self.since and (amount or tokens):
            r = self.rows.setdefault((day, source, usage.norm(model)), [0.0, 0.0])
            r[0] += amount
            r[1] += tokens


class Api:
    """GETs with a key, not too many a minute, and errors people can act on."""

    def __init__(self, provider: str, base: str, key: str, headers: dict, per_minute: int = 50):
        self.about, self.base, self.key, self.per_minute, self.calls = CONNECT[provider], base, key, per_minute, deque()
        self.cx = httpx.AsyncClient(timeout=30, headers={"Accept": "application/json", "User-Agent": "dotindot-ops/1.0 (https://dotindot.in)", **headers})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.cx.aclose()

    async def _pace(self) -> None:
        while not RIG:
            t = time.monotonic()
            while self.calls and t - self.calls[0] > 60:
                self.calls.popleft()
            if len(self.calls) < self.per_minute:
                self.calls.append(t)
                return
            await asyncio.sleep(61 - (t - self.calls[0]))

    async def get(self, path: str, params: Any = None, headers: Optional[dict] = None) -> dict:
        who = self.about["label"]
        r = None
        for turn in range(2):
            await self._pace()
            try:
                r = await self.cx.get(self.base + path, params=params, headers=headers)
            except httpx.HTTPError:
                if turn:
                    raise ProviderError(f"{who} can't be reached right now")
                await asyncio.sleep(0.1 if RIG else 2)
                continue
            if turn == 0 and (r.status_code == 429 or r.status_code >= 500):
                wait = r.headers.get("retry-after", "")
                await asyncio.sleep(0.1 if RIG else min(60, int(wait)) if wait.isdigit() else 15)
                continue
            break
        if r.status_code == 200:
            try:
                d = r.json()
                if isinstance(d, dict):
                    return d
            except ValueError:
                pass
            raise ProviderError(f"{who} sent an answer that couldn't be read")
        if r.status_code in (401, 403):
            odd = self.about["wrong"] and (r.status_code == 403 or not self.key.startswith(self.about["starts"]))
            raise ProviderError(f"This key may not read costs at {who}. {self.about['wrong']}" if odd else f"{who} doesn't accept this key. It may be wrong, expired or deleted there.", r.status_code)
        if r.status_code == 429:
            raise ProviderError(f"{who} says there were too many calls. It is tried again within the hour.", 429)
        raise ProviderError(f"{who} answered with an error ({r.status_code}{self._said(r)})", r.status_code)

    def _said(self, r) -> str:
        try:
            e = r.json().get("error")
            text = " ".join(str(e.get("message") if isinstance(e, dict) else e or "").replace(self.key, "…").split())
        except Exception:  # noqa: BLE001 — not JSON
            text = ""
        return f": {text[:140]}" if text else ""

    async def every(self, path: str, params: List[tuple], cursor: str = "after") -> List[dict]:
        """All rows of a list that goes on after the last id. Names only make the page nicer: without the right to read them, there are none."""
        out, last = [], None
        for _ in range(40):
            try:
                d = await self.get(path, params + ([(cursor, last)] if last else []))
            except ProviderError as e:
                if e.status in (400, 403, 404):
                    return out
                raise
            out += [x for x in d.get("data") or [] if isinstance(x, dict)]
            last = d.get("last_id") or (out[-1].get("id") if out else None)
            if not d.get("has_more") or not last:
                break
        return out


def _ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())


def _tail(text: Any) -> str:
    """The end of a key as providers show it: sk-ant-api03-R2D...igAA → igAA."""
    return re.split(r"\.{2,}|…|\*+", str(text or ""))[-1].strip()[-4:]


def _money(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _name(v: Any, other: str) -> str:
    return " ".join(str(v or "").split())[:80] or other


def _unknown(kid: Optional[str], listed: bool, other: str) -> dict:
    """A key that costs came for and that isn't in the list of keys: deleted, unless we may not see the list at all."""
    return {"name": other if not kid else "A deleted key" if listed else f"Key {kid[-6:]}", "hint": "", "gone": bool(kid) and listed}


async def _openai(key: str, since: date, today: date) -> Report:
    rep = Report(since.isoformat())
    async with Api("openai", OPENAI, key, {"Authorization": f"Bearer {key}"}) as api:
        span = [("start_time", _ts(since)), ("end_time", _ts(today + DAY)), ("bucket_width", "1d"), ("limit", 31)]

        async def costs(*by: str) -> List[Tuple[str, dict]]:
            got, page = [], None
            for _ in range(300):
                d = await api.get("/organization/costs", span + [("group_by", b) for b in by] + ([("page", page)] if page else []))
                for b in d.get("data") or []:
                    day = datetime.fromtimestamp(int(b["start_time"]), timezone.utc).date().isoformat()
                    got += [(day, r) for r in b.get("results") or []]
                page = d.get("next_page")
                if not d.get("has_more") or not page:
                    return got
            raise ProviderError("OpenAI sent more pages than expected")
        try:
            got = await costs("project_id", "api_key_id", "line_item")
        except ProviderError as e:
            if e.status != 400:
                raise
            got = await costs("project_id", "line_item")                                      # an organisation that can't split by key
        projects = {p["id"]: p for p in await api.every("/organization/projects", [("limit", 100), ("include_archived", "true")]) if p.get("id")}
        spent = {r.get("project_id") for _, r in got}
        for pid in [*sorted(p for p in spent if p), *[p for p in projects if p not in spent and projects[p].get("status") == "active"]][:60]:
            for k in await api.every(f"/organization/projects/{pid}/api_keys", [("limit", 100)]):
                rep.sources[k["id"]] = {"name": _name(k.get("name"), "A key without a name"), "hint": _tail(k.get("redacted_value")), "group": _name((projects.get(pid) or {}).get("name"), "")}
    listed = bool(rep.sources)
    for day, r in got:
        kid, pid = r.get("api_key_id"), r.get("project_id")
        group = _name((projects.get(pid) or {}).get("name"), "")
        src = kid or (f"project:{pid}" if pid else "other")
        rep.sources.setdefault(src, {**_unknown(kid, listed, "Without a key" if pid else "Other costs"), "group": group})
        rep.add(day, src, str(r.get("line_item") or "").split(",")[0], _money((r.get("amount") or {}).get("value")))
    return rep


CLAUDE_BETA = {"anthropic-beta": "analytics-usage-cost-2026-08-24"}


async def _claude_costs(api: Api, since: date, end: date) -> List[Tuple[str, dict, float]]:
    """(day, {api_key_id, workspace_id, model}, US dollars): the analytics report, at most 31 days a question. Amounts come in cents."""
    out, a = [], since
    while a < end:
        b, page = min(a + 31 * DAY, end), None
        ask = [("starting_at", f"{a}T00:00:00Z"), ("ending_at", f"{b}T00:00:00Z"), ("time_bucket_width", "1d"), ("limit", 1000),
               *[("group_by[]", g) for g in ("api_key_id", "workspace_id", "model")]]
        for _ in range(100):
            d = await api.get("/v1/organizations/analytics/cost", ask + ([("page", page)] if page else []), CLAUDE_BETA)
            out += [(str(r.get("starting_at"))[:10], r.get("group") or {}, _money((r.get("cost") or {}).get("amount")) / 100) for r in d.get("data") or []]
            page = d.get("next_page")
            if not d.get("has_more") or not page:
                break
        a = b
    return out


async def _claude_older(api: Api, since: date, end: date) -> List[Tuple[str, dict, float]]:
    """The same from the older cost report, which knows workspaces but no keys."""
    out, a = [], since
    while a < end:
        b, page = min(a + 31 * DAY, end), None
        ask = [("starting_at", f"{a}T00:00:00Z"), ("ending_at", f"{b}T00:00:00Z"), ("bucket_width", "1d"), ("limit", 31), ("group_by[]", "workspace_id"), ("group_by[]", "description")]
        for _ in range(100):
            d = await api.get("/v1/organizations/cost_report", ask + ([("page", page)] if page else []))
            for x in d.get("data") or []:
                out += [(str(x.get("starting_at"))[:10], {"workspace_id": r.get("workspace_id"), "model": r.get("model")}, _money(r.get("amount")) / 100) for r in x.get("results") or []]
            page = d.get("next_page")
            if not d.get("has_more") or not page:
                break
        a = b
    return out


async def _claude_read(api: Api, since: date, today: date) -> List[Tuple[str, dict, float]]:
    last: Optional[ProviderError] = None
    for how in (_claude_costs, _claude_older):
        for end in (today + DAY, today):                                                   # today isn't over: a report that doesn't take it gets asked without
            if end <= since:
                continue
            try:
                return await how(api, since, end)
            except ProviderError as e:
                if e.status not in (400, 404):
                    raise
                last = e
    raise last or ProviderError("Claude has no costs for these days")


def _claude_api(key: str) -> Api:
    return Api("anthropic", CLAUDE, key, {"x-api-key": key, "anthropic-version": "2026-10-21"})


async def _claude(key: str, since: date, today: date) -> Report:
    rep = Report(since.isoformat())
    async with _claude_api(key) as api:
        got = await _claude_read(api, since, today)
        spaces = {w["id"]: _name(w.get("name"), "") for w in await api.every("/v1/organizations/workspaces", [("limit", 1000), ("include_archived", "true")], "after_id") if w.get("id")}
        for k in await api.every("/v1/organizations/api_keys", [("limit", 1000)], "after_id"):
            scope = k.get("scope") or {}
            rep.sources[k["id"]] = {"name": _name(k.get("name"), "A key without a name"), "hint": _tail(k.get("partial_key_hint")),
                                    "group": spaces.get(scope.get("workspace_id") or k.get("workspace_id"), ""), "gone": k.get("status") in ("archived", "expired")}
    listed = bool(rep.sources)
    for day, g, amount in got:
        kid, ws = g.get("api_key_id"), g.get("workspace_id")
        src = kid or (f"workspace:{ws}" if ws else "other")
        rep.sources.setdefault(src, {**_unknown(kid, listed, "Without a key"), "group": spaces.get(ws, "")})
        rep.add(day, src, g.get("model") or "", amount)
    return rep


async def _openrouter(key: str, since: date, today: date) -> Report:
    rep = Report(max(since, today - 29 * DAY).isoformat(), late={(today - DAY).isoformat()})      # it keeps 30 days; what we read before stays
    async with Api("openrouter", OPENROUTER, key, {"Authorization": f"Bearer {key}"}) as api:
        c = (await api.get("/credits")).get("data") or {}
        rep.live = {"left": round(_money(c.get("total_credits")) - _money(c.get("total_usage")), 6), "currency": "USD"}
        keys: Dict[str, dict] = {}
        while len(keys) < 1000:
            got = [k for k in (await api.get("/keys", [("offset", len(keys)), ("include_disabled", "true"), ("include_expired", "true")])).get("data") or [] if k.get("hash") and k["hash"] not in keys]
            if not got:
                break
            keys.update({k["hash"]: k for k in got})
        whole: Dict[str, float] = {}
        for r in (await api.get("/activity")).get("data") or []:                            # the last 30 whole days, every key together
            whole[str(r.get("date"))[:10]] = whole.get(str(r.get("date"))[:10], 0) + _money(r.get("usage"))
        known: Dict[str, float] = {}
        t = today.isoformat()
        for h, k in keys.items():
            rep.sources[h] = {"name": _name(k.get("name"), "A key without a name"), "hint": _tail(k.get("label")), "group": "", "gone": bool(k.get("disabled"))}
        for h, k in sorted(keys.items(), key=lambda x: -_money(x[1].get("usage_monthly")))[:100]:
            if _money(k.get("usage")) <= 0:
                continue
            for r in (await api.get("/activity", [("api_key_hash", h)])).get("data") or []:
                day = str(r.get("date"))[:10]
                known[day] = known.get(day, 0) + _money(r.get("usage"))
                if day < t:
                    rep.add(day, h, r.get("model") or "", _money(r.get("usage")), _money(r.get("prompt_tokens")) + _money(r.get("completion_tokens")))
            rep.add(t, h, "", _money(k.get("usage_daily")))                                 # today isn't in the activity yet
        for day, total in whole.items():
            if day < t and total - known.get(day, 0) > 0.005:                               # keys that are gone, or in another workspace
                rep.sources.setdefault("other", {"name": "Other keys", "hint": "", "group": ""})
                rep.add(day, "other", "", total - known.get(day, 0))
    return rep


async def _deepseek(key: str, since: date, today: date) -> Report:
    async with Api("deepseek", DEEPSEEK, key, {"Authorization": f"Bearer {key}"}) as api:
        rows = [b for b in (await api.get("/user/balance")).get("balance_infos") or [] if b.get("currency")]
    if not rows:
        raise ProviderError("DeepSeek didn't say what is left")
    b = sorted(rows, key=lambda x: (_money(x.get("total_balance")) <= 0, x["currency"] != "USD"))[0]
    return Report(today.isoformat(), {"account": {"name": "Everything on this account", "hint": _tail(key), "group": ""}}, live={"left": _money(b.get("total_balance")), "currency": str(b["currency"]).upper()[:3]}, drop=True)


async def _elevenlabs(key: str, since: date, today: date) -> Report:
    async with Api("elevenlabs", ELEVENLABS, key, {"xi-api-key": key}) as api:
        d = await api.get("/v1/user/subscription")
    if not isinstance(d.get("character_limit"), (int, float)):
        raise ProviderError("ElevenLabs didn't say what is left")
    end = d.get("next_character_count_reset_unix")
    live = {"left": max(0, _money(d["character_limit"]) - _money(d.get("character_count"))), "of": _money(d["character_limit"]), "currency": "credits", "plan": _name(d.get("tier"), ""),
            "resets_on": datetime.fromtimestamp(int(end), timezone.utc).date().isoformat() if isinstance(end, (int, float)) and end else None}
    return Report(today.isoformat(), {"account": {"name": "Everything on this account", "hint": _tail(key), "group": ""}}, live=live, drop=True)


READ = {"openai": _openai, "anthropic": _claude, "openrouter": _openrouter, "deepseek": _deepseek, "elevenlabs": _elevenlabs}


async def look(provider: str, key: str) -> Optional[dict]:
    """Before a key is kept: does the provider take it, and may it read what we need? Returns what is left, where the provider says so."""
    today = utc_today()
    if provider == "openai":
        async with Api("openai", OPENAI, key, {"Authorization": f"Bearer {key}"}) as api:
            await api.get("/organization/costs", [("start_time", _ts(today - DAY)), ("limit", 1)])
        return None
    if provider == "anthropic":
        async with _claude_api(key) as api:
            await _claude_read(api, today - DAY, today)
        return None
    if provider == "openrouter":
        async with Api("openrouter", OPENROUTER, key, {"Authorization": f"Bearer {key}"}) as api:
            c = (await api.get("/credits")).get("data") or {}
        return {"left": round(_money(c.get("total_credits")) - _money(c.get("total_usage")), 6), "currency": "USD"}
    return (await READ[provider](key, today, today)).live


# ───────────────────────── what is left ─────────────────────────
def signed(t: dict) -> float:
    """What an entry does to the balance."""
    a = float(t.get("amount") or 0)
    k = t.get("kind")
    return 0.0 if k == "balance" else -a if k == "usage" else a                              # a top-up and a refund add, a correction carries its own sign


def _after(t: dict, b: dict) -> bool:
    """Money put in after the balance was looked at. A top-up written down later for an earlier day was in it already."""
    return t.get("kind") in PUT_IN and (t.get("created_at") or "") > b["at"] and (t.get("date") or "") >= b["date"]


def balance_of(a: dict, book: dict) -> Tuple[Optional[float], str, Optional[str]]:
    """(what is left, how we know: live | checked | entries | "", since when). book: ledger() of the account."""
    live = a.get("live") if a.get("connected") else None
    if live:
        return live["left"], "live", live.get("at")
    b = book.get("checked")
    if b:
        used = sum(float(t["amount"]) for t in book["rows"] if t.get("kind") == "usage" and (t.get("date") or "") > b["day"])
        that_day = sum(float(t["amount"]) for t in book["rows"] if t.get("kind") == "usage" and t.get("date") == b["day"])
        put_in = sum(signed(t) for t in book["rows"] if _after(t, b))
        return round(float(b["amount"]) + put_in - used - max(0.0, that_day - float(b.get("day_used") or 0)), 4), "checked", b["at"]
    if book["sum"] is not None:
        return round(book["sum"], 4), "entries", None
    return None, "", None


async def ledger(account_ids: Optional[List[str]] = None, since: Optional[str] = None) -> Dict[str, dict]:
    """For each account: rows (its entries from `since` on, or from the day its balance was checked; use added up for each day), checked (the balance somebody
    typed in last) and, when there is none, sum: everything ever put in minus everything used (None when nothing was put in)."""
    q: Dict[str, Any] = {} if account_ids is None else {"account_id": {"$in": account_ids}}
    today = ist_today()
    since = since or min((today.replace(day=1) - DAY).replace(day=1), today - 31 * DAY).isoformat()
    out: Dict[str, dict] = {}

    def of(aid: str) -> dict:
        return out.setdefault(aid, {"rows": [], "sum": None, "checked": None})
    async for b in db.api_credit_txns.find({**q, "kind": "balance"}, {"_id": 0}).sort("at", 1):
        of(b["account_id"])["checked"] = b
    by_hand = [i for i in await db.api_credit_txns.distinct("account_id", {**q, "kind": {"$in": list(PUT_IN)}}) if not of(i)["checked"]]
    async for g in db.api_credit_txns.aggregate([{"$match": {"account_id": {"$in": by_hand}}}, {"$group": {"_id": {"a": "$account_id", "k": "$kind"}, "sum": {"$sum": "$amount"}}}]):
        x = of(g["_id"]["a"])
        x["sum"] = (x["sum"] or 0.0) + signed({"kind": g["_id"]["k"], "amount": g["sum"]})
    from_day: Dict[str, str] = {aid: min(since, x["checked"]["day"], x["checked"]["date"]) for aid, x in out.items() if x["checked"]}
    ors = [{"account_id": aid, "date": {"$gte": d}} for aid, d in from_day.items() if d < since]
    span = {"$and": [q, {"$or": [{"date": {"$gte": since}}, *ors]}]}
    async for t in db.api_credit_txns.find({**span, "kind": {"$ne": "usage"}}, {"_id": 0}):
        of(t["account_id"])["rows"].append(t)
    async for g in db.api_credit_txns.aggregate([{"$match": {**span, "kind": "usage"}}, {"$group": {"_id": {"a": "$account_id", "date": "$date", "fx": "$fx"}, "amount": {"$sum": "$amount"}}}]):
        of(g["_id"]["a"])["rows"].append({"kind": "usage", "date": g["_id"].get("date"), "fx": g["_id"].get("fx"), "amount": g["amount"]})
    return out


async def check_balance(aid: str, amount: float, by: str) -> dict:
    """Somebody looked at the provider's page: this much is left right now."""
    day = usage.utc_day()
    await settle()
    used = sum(float(t["amount"]) for t in await db.api_credit_txns.find({"account_id": aid, "kind": "usage", "date": day}, {"_id": 0, "amount": 1}).to_list(20000))
    b = {"id": str(uuid.uuid4()), "account_id": aid, "kind": "balance", "date": ist_today().isoformat(), "day": day, "at": now_iso(), "amount": round(float(amount), 4), "day_used": round(used, 6),
         "units": None, "unit_label": "", "client_id": None, "project_id": None, "agent_id": None, "note": "", "ledger_tx_id": None, "created_by": by, "created_at": now_iso()}
    await db.api_credit_txns.insert_one(dict(b))
    return b


# ───────────────────────── keeping a report, and the lines everybody reads ─────────────────────────
_LOCKS: Dict[str, asyncio.Lock] = {}


def lock(name: str) -> asyncio.Lock:
    return _LOCKS.setdefault(name, asyncio.Lock())


def ours(source: dict, keys: Set[str]) -> bool:
    """Is this the key the app itself works with? Somebody said so, or its last characters are the same."""
    if source.get("app") is not None:
        return bool(source["app"])
    hint = source.get("hint") or ""
    return source.get("ext_id") == "account" or (len(hint) >= 3 and any(k.endswith(hint) for k in keys if k))


async def app_keys(provider: str) -> Set[str]:
    """The last characters of the keys the app works with at this provider (Settings → AI)."""
    d = await db.settings.find_one({"id": "ai"}, {"_id": 0, "providers": 1}) or {}
    return {str(p.get("key_hint") or "")[-4:] for k, p in (d.get("providers") or {}).items() if p.get("key_enc") and provider_of({"provider": k, "base": p.get("base_url")})[0] == provider}


async def _keep(a: dict, rep: Report) -> None:
    aid, now, mine = a["id"], now_iso(), await app_keys(a["provider"])
    known = {s["ext_id"]: s for s in await db.api_sources.find({"account_id": aid}, {"_id": 0}).to_list(20000)}
    days: Dict[str, str] = {}
    for (day, src, _m) in rep.rows:
        days[src] = max(days.get(src, ""), day)
    ops = []
    for ext, s in rep.sources.items():
        sets = {"name": s["name"], "hint": s.get("hint") or "", "group": s.get("group") or "", "gone": bool(s.get("gone"))}
        if days.get(ext, "") > ((known.get(ext) or {}).get("last_used") or ""):
            sets["last_used"] = days[ext]
        ops.append(UpdateOne({"id": digest(aid, ext)}, {"$set": sets, "$setOnInsert": {
            "account_id": aid, "ext_id": ext, "for": "own" if ours({"hint": sets["hint"]}, mine) else None, "client_id": None, "project_id": None, "app": None, "first_seen": now}}, upsert=True))
    ops += [UpdateOne({"id": s["id"]}, {"$set": {"gone": True}}) for ext, s in known.items() if ext not in rep.sources and not s.get("gone")]
    if ops:
        await db.api_sources.bulk_write(ops, ordered=False)
    if rep.drop:
        before = (a.get("live") or {}) if a.get("connected") else {}
        went = float(before.get("left") or 0) - rep.live["left"] if before.get("currency") == rep.live["currency"] else 0
        if went > 0:                                                                         # a higher balance is a top-up or a new month, not use
            day = usage.utc_day()
            await db.api_reports.update_one({"id": digest(aid, day, "account", "")}, {"$inc": {"amount": went}, "$setOnInsert": {
                "account_id": aid, "day": day, "source_id": digest(aid, "account"), "model": "", "units": 0}}, upsert=True)
            await db.api_sources.update_one({"id": digest(aid, "account")}, {"$set": {"last_used": day}})
    else:
        rows = [{"id": digest(aid, day, src, model), "account_id": aid, "day": day, "source_id": digest(aid, src), "model": model, "amount": round(v[0], 8), "units": round(v[1])}
                for (day, src, model), v in rep.rows.items()]
        have = {(r["day"], r["source_id"]) for r in rows}
        rows += [r async for r in db.api_reports.find({"account_id": aid, "day": {"$in": sorted(rep.late)}}, {"_id": 0}) if (r["day"], r["source_id"]) not in have]
        await db.api_reports.delete_many({"account_id": aid, "day": {"$gte": rep.since}})
        if rows:
            await db.api_reports.insert_many(rows)
    if rep.live:
        await db.api_balance_days.update_one({"account_id": aid, "day": ist_today().isoformat()}, {"$set": {"left": rep.live["left"]}, "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)


def split(total: float, over: bool, rows: List[dict]) -> Tuple[List[Tuple[dict, float]], float]:
    """The cost of the app's key on one day, shared out to what we counted ourselves. Returns [(our row, amount)] and what is left over: the same key at work
    somewhere else. over: the provider is done with this day."""
    if not rows:
        return [], total
    if any(r.get("unpriced") for r in rows):                                                 # no price for a model: by tokens then
        weight = [r["inp"] + r["out"] + r["read"] + r["write"] for r in rows]
        return [(r, total * w / (sum(weight) or 1)) for r, w in zip(rows, weight)], 0.0
    ours_ = sum(r["cost"] for r in rows)
    if not over and total < ours_:                                                           # their count comes a few hours late: ours stands until then
        return [(r, r["cost"]) for r in rows], 0.0
    if ours_ <= 0:
        return [(r, 0.0) for r in rows], total
    if total <= ours_ * 1.25:                                                                # the provider's figure is the right one
        return [(r, r["cost"] * total / ours_) for r in rows], 0.0
    return [(r, r["cost"]) for r in rows], total - ours_


async def derive(aid: str, since: str) -> None:
    """Write the usage lines from this day on again: what the provider reports for each key, and our own use shared out to the clients."""
    a = await db.api_accounts.find_one({"id": aid}, {"_id": 0})
    if not a:
        return
    sources = {s["id"]: s for s in await db.api_sources.find({"account_id": aid}, {"_id": 0}).to_list(20000)}
    clients = set(await db.clients.distinct("id"))
    days: Dict[str, Tuple[List[dict], List[dict]]] = {}
    async for r in db.api_reports.find({"account_id": aid, "day": {"$gte": since}}, {"_id": 0}):
        days.setdefault(r["day"], ([], []))[0].append(r)
    async for r in db.ai_usage_days.find({"account_id": aid, "day": {"$gte": since}}, {"_id": 0}):
        days.setdefault(r["day"], ([], []))[1].append(r)
    by_key = bool(a.get("connected") and CONNECT.get(a["provider"], {}).get("by_key"))
    rate = _rate_of(a, await fx_rates())
    lines: Dict[str, dict] = {}
    lost = False

    def put(day: str, amount: float, tokens: float, client: Optional[str], own: bool, src: Optional[dict], model: str, purpose: str = "", unpriced: bool = False) -> None:
        if abs(amount) < 5e-7 and not unpriced:
            return
        client = client if client in clients else None
        lid = "auto-" + digest(aid, day, (src or {}).get("id"), model, client, purpose)
        x = lines.setdefault(lid, {"id": lid, "account_id": aid, "kind": "usage", "date": day, "amount": 0.0, "units": 0, "unit_label": "tokens", "client_id": client,
                                   "project_id": (src or {}).get("project_id") if client else None, "agent_id": None, "own": own and not client, "source": "app" if purpose else "report",
                                   "source_id": (src or {}).get("id"), "model": model, "purpose": purpose, "unpriced": False, "note": "", "ledger_tx_id": None, "created_by": "auto"})
        x["amount"] += amount
        x["units"] += round(tokens)
        x["unpriced"] = x["unpriced"] or unpriced

    read_at = (a.get("sync") or {}).get("ok_at") if by_key else None
    for day, (reported, own_rows) in days.items():
        over = bool(read_at) and datetime.fromisoformat(read_at) >= datetime.fromisoformat(day).replace(tzinfo=timezone.utc) + 2 * DAY      # read a day after it ended: the figure is final
        keys = {r["key"] for r in own_rows}
        mine = [s for s in sources.values() if ours(s, keys)] if own_rows else []
        mixed = {s["id"] for s in mine}
        for r in reported:
            if r["source_id"] in mixed:
                continue
            s = sources.get(r["source_id"]) or {"id": r["source_id"]}
            put(day, r["amount"], r["units"], s.get("client_id"), s.get("for") == "own", s, r["model"])
        if not own_rows:
            continue
        if by_key and not mine:                                                              # it is in there under a key we can't recognise: counting it again would be wrong
            lost = True
            continue
        own_rows = [{**r, "cost": r["cost"] * rate} for r in own_rows]
        shares, rest = split(sum(r["amount"] for r in reported if r["source_id"] in mixed), over, own_rows) if mine else ([(r, r["cost"]) for r in own_rows], 0.0)
        for r, amount in shares:
            put(day, amount, r["inp"] + r["out"] + r["read"] + r["write"], r["client_id"], not r["client_id"], mine[0] if mine else None, r["model"], r["purpose"],
                bool(r.get("unpriced")) and not mine)
        if rest > 0 and mine:
            s = mine[0]
            put(day, rest, 0, s.get("client_id"), s.get("for") != "client", s, "")
    old, day_fx = set(), {}
    async for x in db.api_credit_txns.find({"account_id": aid, "source": {"$in": list(AUTO)}, "date": {"$gte": since}}, {"_id": 0, "id": 1, "fx": 1, "date": 1}):
        old.add(x["id"])
        day_fx[x["date"]] = x.get("fx") or day_fx.get(x["date"])                             # the ₹ rate of a day stays with the day, whoever its lines are for
    ops = [UpdateOne({"id": lid}, {"$set": {**x, "amount": round(x["amount"], 6), "fx": day_fx.get(x["date"]) or fx_of(a)}, "$setOnInsert": {"created_at": now_iso()}}, upsert=True)
           for lid, x in lines.items()]
    for i in range(0, len(ops), 1000):
        await db.api_credit_txns.bulk_write(ops[i:i + 1000], ordered=False)
    gone = [i for i in old if i not in lines]
    if gone:
        await db.api_credit_txns.delete_many({"id": {"$in": gone}})
    if bool(a.get("lost")) != lost and own_days(days):
        await db.api_accounts.update_one({"id": aid}, {"$set": {"lost": lost}})


def own_days(days: Dict[str, tuple]) -> bool:
    return any(o for _, o in days.values())


def fx_of(a: dict) -> float:
    """₹ for one of the account's currency. Credits are worth what the plan costs, and nothing until somebody says what that is."""
    cur = a.get("currency") or "INR"
    return float(a.get("fx_rate") or (0.0 if cur == "credits" else DEFAULT_FX.get(cur, 1.0)))


def _rate_of(a: dict, rates: Dict[str, float]) -> float:
    """How much of the account's currency a US dollar is (our own count is in dollars)."""
    cur = a.get("currency") or "USD"
    return 1.0 if cur == "USD" else rates["USD"] / (float(a.get("fx_rate") or rates.get(cur) or 0) or rates["USD"])


# ───────────────────────── our own use ─────────────────────────
def provider_of(r: dict) -> Tuple[str, str]:
    """(provider, what to call it) of something the app asked. A custom provider is known by where it answers."""
    if r["provider"] != "custom":
        return r["provider"], LABEL.get(r["provider"], r["provider"].title())
    host = (urlparse(r.get("base") or "").hostname or "").lower()
    p = HOSTS.get(host)
    return (p, LABEL[p]) if p else ("other", host.removeprefix("api.") or "Custom provider")


async def _place(r: dict) -> str:
    """The account our own use belongs to. The first use of a new provider opens one, so nothing is lost."""
    provider, label = provider_of(r)
    q: Dict[str, Any] = {"provider": provider, "status": {"$ne": "closed"}, "not_ours": {"$ne": True}}
    if provider == "other":
        q["name"] = label
    accounts = await db.api_accounts.find(q, {"_id": 0}).sort("created_at", 1).to_list(200)
    split_by_key = [a for a in accounts if a.get("connected") and CONNECT.get(provider, {}).get("by_key")]
    for a in split_by_key:
        if any(ours(s, {r["key"]}) for s in await db.api_sources.find({"account_id": a["id"]}, {"_id": 0}).to_list(20000)):
            return a["id"]
    plain = [a for a in accounts if a not in split_by_key]
    if plain or split_by_key:
        return (plain or split_by_key)[0]["id"]
    rates = await fx_rates()
    a = {**new_account(provider, label, rates), "key_hint": f"…{r['key']}" if r["key"] else "", "by_app": True}
    await db.api_accounts.insert_one(dict(a))
    return a["id"]


async def _bring_home(a: dict, since: str) -> Set[str]:
    """Our own use that went through a key of this account but was counted in another one (this one was connected later) moves here. Returns where it was."""
    left: Set[str] = set()
    sources = await db.api_sources.find({"account_id": a["id"]}, {"_id": 0}).to_list(20000)
    async for r in db.ai_usage_days.find({"provider": {"$in": [a["provider"], "custom"]}, "account_id": {"$nin": [None, a["id"]]}, "day": {"$gte": since}}, {"_id": 0}):
        if provider_of(r)[0] == a["provider"] and any(ours(s, {r["key"]}) for s in sources):
            left.add(r["account_id"])
            await db.ai_usage_days.update_one({"id": r["id"]}, {"$set": {"account_id": a["id"]}})
    return left


async def not_ours(aid: str) -> None:
    """The app works with another account of this provider: what was counted here goes where it belongs."""
    await db.api_accounts.update_one({"id": aid}, {"$set": {"not_ours": True, "lost": False}})
    await db.ai_usage_days.update_many({"account_id": aid}, {"$set": {"account_id": None, "dirty": True}})
    async with lock(aid):
        await derive(aid, "2000-01-01")
    await settle()


def new_account(provider: str, name: str, rates: Dict[str, float], currency: str = "USD") -> dict:
    now = now_iso()
    return {"id": str(uuid.uuid4()), "name": name, "provider": provider, "billing": "prepaid", "currency": currency, "fx_rate": rates.get(currency, 0.0), "fx_auto": True, "monthly_budget": 0.0,
            "low_balance_threshold": 0.0, "owner_id": None, "agent_ids": [], "status": "active", "dashboard_url": CONNECT.get(provider, {}).get("billing", ""), "key_hint": "", "notes": "",
            "connected": False, "created_at": now, "updated_at": now, "created_by": "auto"}


async def settle() -> None:
    """Our own use that isn't in the accounts yet. Called when somebody looks, and every hour."""
    if not await db.ai_usage_days.find_one({"dirty": True}, {"_id": 1}):
        return
    async with lock("settle"):
        rows = await db.ai_usage_days.find({"dirty": True}, {"_id": 0}).to_list(20000)
        there = set(await db.api_accounts.distinct("id"))
        first: Dict[str, str] = {}
        for r in rows:
            aid = r.get("account_id")
            if aid not in there:
                aid = await _place(r)
                there.add(aid)
                await db.ai_usage_days.update_one({"id": r["id"]}, {"$set": {"account_id": aid}})
            first[aid] = min(first.get(aid, r["day"]), r["day"])
        for aid, day in first.items():
            async with lock(aid):
                await derive(aid, day)
        for r in rows:                                                                       # one that grew meanwhile stays for the next time
            await db.ai_usage_days.update_one({"id": r["id"], "at": r["at"]}, {"$set": {"dirty": False}})


# ───────────────────────── reading an account ─────────────────────────
def busy(a: dict) -> bool:
    since = (a.get("sync") or {}).get("busy_since")
    return bool(since) and datetime.now(timezone.utc) - datetime.fromisoformat(since) < timedelta(minutes=15)


async def sync(aid: str) -> dict:
    """Read a connected account and bring our lines in line. Returns {error} or {ok}."""
    if lock(f"read-{aid}").locked():
        return {"busy": True}
    async with lock(f"read-{aid}"):
        a = await db.api_accounts.find_one({"id": aid}, {"_id": 0})
        k = await db.api_account_keys.find_one({"account_id": aid}, {"_id": 0})
        if not a or not k or a["provider"] not in READ:
            return {"error": "This account isn't connected"}
        now, s = datetime.now(timezone.utc), a.get("sync") or {}
        today = now.date()
        first = date.fromisoformat(s["since"]) if s.get("since") else (today.replace(day=1) - DAY).replace(day=1)
        whole = not s.get("whole_at") or now - datetime.fromisoformat(s["whole_at"]) > timedelta(hours=20)      # once a day further back: late corrections
        since = first if not s.get("ok_at") else max(first, today - (34 if whole else 7) * DAY)
        since = min(since, today)
        await db.api_accounts.update_one({"id": aid}, {"$set": {"sync.busy_since": now.isoformat(), "sync.try_at": now.isoformat(), "sync.since": first.isoformat()}})
        await today_s_prices()                                                                # so the first lines have the rupee of today
        error = ""
        try:
            rep = await READ[a["provider"]](decrypt_secret(k["key_enc"]), since, today)
            if not await db.api_account_keys.find_one({"account_id": aid}, {"_id": 1}):         # deleted or disconnected while the provider was answering
                await db.api_accounts.update_one({"id": aid}, {"$set": {"sync.busy_since": None}})
                return {"error": "This account isn't connected any more"}
            async with lock(aid):
                await _keep(a, rep)
                sets: Dict[str, Any] = {"sync.ok_at": now_iso(), **({"sync.whole_at": now.isoformat()} if whole else {})}
                if rep.live:
                    sets["live"] = {**rep.live, "at": now_iso()}
                    if rep.live["currency"] != a.get("currency"):                            # DeepSeek in yuan, ElevenLabs in credits
                        rates = await fx_rates()
                        sets |= {"currency": rep.live["currency"], "fx_rate": rates.get(rep.live["currency"], 0.0)}
                    if rep.live.get("of") and a.get("plan_price"):
                        sets["fx_rate"] = round(float(a["plan_price"]) / rep.live["of"], 6)
                await db.api_accounts.update_one({"id": aid}, {"$set": sets})
                start = min(rep.since, since.isoformat())
                moved = await _bring_home(a, start)
                await derive(aid, start)
            for other in moved:
                async with lock(other):
                    await derive(other, start)
            if a.get("balance_typed"):                                                       # typed in when the account was connected
                await check_balance(aid, a["balance_typed"]["amount"], a["balance_typed"]["by"])
                await db.api_accounts.update_one({"id": aid}, {"$unset": {"balance_typed": ""}})
        except ProviderError as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001 — one account must not stop the others
            log.exception("Reading %s failed", a["name"])
            error = f"Reading it stopped ({type(e).__name__}). It is tried again within the hour."
        await db.api_accounts.update_one({"id": aid}, {"$set": {"sync.busy_since": None, "sync.error": error}})
    return {"error": error} if error else {"ok": True}


# ───────────────────────── prices and rates, once a day ─────────────────────────
async def fx_rates() -> Dict[str, float]:
    d = await db.settings.find_one({"id": "ai_prices"}, {"_id": 0, "fx": 1}) or {}
    return {**DEFAULT_FX, **(d.get("fx") or {})}


async def refresh_prices() -> dict:
    """The models' public list prices (OpenRouter's catalogue, open to everybody) and today's rupee (European Central Bank, through Frankfurter)."""
    sets: Dict[str, Any] = {"id": "ai_prices", "tried_at": now_iso()}
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "dotindot-ops/1.0 (https://dotindot.in)"}) as cx:
        try:
            book: Dict[str, dict] = {}
            r = await cx.get(f"{OPENROUTER}/models")
            r.raise_for_status()
            for m in r.json().get("data") or []:
                p = m.get("pricing") or {}
                i, o = _money(p.get("prompt")) * 1e6, _money(p.get("completion")) * 1e6
                if ":" in str(m.get("id")) or i <= 0 or o <= 0:                                 # a free or special version: not what the provider itself charges
                    continue
                row = {"in": round(i, 6), "out": round(o, 6), "read": round((_money(p.get("input_cache_read")) * 1e6) or i, 6), "write": round((_money(p.get("input_cache_write")) * 1e6) or i, 6)}
                for name in (m.get("canonical_slug"), m["id"]):
                    if name:
                        book[usage.norm(name)] = row
            if book:
                sets |= {"list": book, "at": now_iso(), "error": ""}
        except Exception as e:  # noqa: BLE001 — yesterday's list is good enough
            sets["error"] = f"The price list couldn't be read ({type(e).__name__})"
        try:
            r = await cx.get(f"{RATES}/latest", params={"base": "USD", "symbols": "INR,EUR,GBP,CNY"})
            r.raise_for_status()
            x = r.json()["rates"]
            inr = float(x["INR"])
            sets["fx_at"] = now_iso()
            sets["fx"] = {"USD": round(inr, 2), "AED": round(inr / 3.6725, 2), **{c: round(inr / float(x[c]), 2) for c in ("EUR", "GBP", "CNY") if x.get(c)}}      # the dirham is tied to the dollar
        except Exception as e:  # noqa: BLE001
            log.warning("Today's exchange rates couldn't be read (%s)", type(e).__name__)
    await db.settings.update_one({"id": "ai_prices"}, {"$set": sets}, upsert=True)
    for cur, rate in (sets.get("fx") or {}).items():
        await db.api_accounts.update_many({"fx_auto": True, "currency": cur}, {"$set": {"fx_rate": rate}})
    for m in await db.ai_usage_days.distinct("model", {"unpriced": {"$gt": 0}}):
        await usage.reprice(m)
    return {"models": len(sets.get("list") or {}), "usd": (sets.get("fx") or {}).get("USD")}


async def today_s_prices() -> None:
    """Prices and rates are looked up once a day, by whoever needs them first; again within the hour when one of them couldn't be read."""
    def old(at: Optional[str], hours: float) -> bool:
        return not at or datetime.now(timezone.utc) - datetime.fromisoformat(at) > timedelta(hours=hours)
    async with lock("prices"):
        d = await db.settings.find_one({"id": "ai_prices"}, {"_id": 0, "tried_at": 1, "at": 1, "fx_at": 1}) or {}
        if (old(d.get("at"), 20) or old(d.get("fx_at"), 20)) and old(d.get("tried_at"), 0.75):
            await refresh_prices()


async def hourly() -> dict:
    """The job (scheduler.py): our own use, the prices of the day, every connected account, and who has to hear about it."""
    await today_s_prices()
    await settle()
    n = bad = 0
    for a in await db.api_accounts.find({"connected": True, "status": "active"}, {"_id": 0}).to_list(500):
        ok = (a.get("sync") or {}).get("ok_at")
        if ok and datetime.now(timezone.utc) - datetime.fromisoformat(ok) < timedelta(minutes=30):                     # somebody read it just now
            continue
        n += 1
        bad += 1 if (await sync(a["id"])).get("error") else 0
    from routes_api_credits import tell
    await tell()
    return {"read": n, "failed": bad}


_LATER: set = set()


def later(coro) -> None:
    t = asyncio.create_task(coro)
    _LATER.add(t)
    t.add_done_callback(_LATER.discard)


async def start() -> None:
    """When the app starts: the indexes, and the prices of the day in the background, so the first answers of an assistant have one."""
    await usage.ensure_indexes()
    await ensure_index("api_account_keys", "account_id", unique=True)
    await ensure_index("api_sources", "id", unique=True)
    await ensure_index("api_sources", "account_id")
    await ensure_index("api_reports", "id", unique=True)
    await ensure_index("api_reports", [("account_id", 1), ("day", 1)])
    await ensure_index("api_balance_days", [("account_id", 1), ("day", 1)], unique=True)
    await ensure_index("api_credit_txns", "id", unique=True)
    await ensure_index("api_credit_txns", [("client_id", 1), ("date", 1)])
    await ensure_index("api_credit_txns", [("kind", 1), ("date", 1)])
    await ensure_index("ai_client_limits", "client_id", unique=True)
    await db.api_accounts.update_many({"sync.busy_since": {"$nin": [None, ""]}}, {"$set": {"sync.busy_since": None}})      # a restart in the middle of reading
    later(today_s_prices())
