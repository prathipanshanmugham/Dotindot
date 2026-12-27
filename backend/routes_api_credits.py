"""Finance → API Credits (v2.7, rebuilt in v4.11): what is left on every LLM account, and what each client used.

llm_accounts.py brings the numbers in (from the providers, and from the app's own AI); here is what people and connected AIs ask for.
- An account is in its own currency (USD, INR … or credits) with a ₹ rate, so everything adds up in ₹. The rate follows the day's rate unless somebody types one.
- Prepaid: what is left, and how many days it lasts at the pace of the last 30 days. Postpaid: the month so far against a monthly budget.
- A usage line is a client's, our own, or nobody's yet. Top-ups can post an expense to the ledger (category "ai").
- Deletes go through the records pipeline (finance.delete) → 24h recycle bin.
"""
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone, timedelta, date
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import llm_accounts as llm
import llm_usage as usage
from auth import encrypt_secret, get_current_user, log_activity
from changes import Changes
from clock import ist_today
from database import db
from permissions import has_permission

router = APIRouter()

PROVIDERS = {
    "openai": "OpenAI", "anthropic": "Anthropic (Claude)", "google": "Google Gemini", "openrouter": "OpenRouter", "deepseek": "DeepSeek", "elevenlabs": "ElevenLabs", "xai": "xAI (Grok)",
    "groq": "Groq", "mistral": "Mistral", "perplexity": "Perplexity", "replicate": "Replicate", "stability": "Stability AI", "aws": "AWS Bedrock", "azure": "Azure OpenAI", "twilio": "Twilio", "other": "Other",
}
KINDS = ["topup", "usage", "refund", "adjustment"]                    # what people type in; "balance" is written by set_balance
LOW_RUNWAY_DAYS = 7
OWN, NOBODY = "own", "none"                                           # in place of a client
NEAR = 80                                                             # % of a client's limit when we say so


def _now():
    return datetime.now(timezone.utc).isoformat()


class AccountIn(BaseModel):
    name: str
    provider: str = "openai"
    billing: str = "prepaid"  # prepaid | postpaid
    currency: str = "USD"
    fx_rate: Optional[float] = None  # ₹ per 1 unit of currency; empty = the day's rate
    monthly_budget: float = 0
    low_balance_threshold: float = 0
    owner_id: Optional[str] = None
    agent_ids: List[str] = []
    status: str = "active"  # active | paused | closed
    dashboard_url: Optional[str] = ""
    key_hint: Optional[str] = ""  # last few characters only — never the key
    notes: Optional[str] = ""


class AccountUpdate(Changes, of=AccountIn):
    name: Optional[str] = None
    provider: Optional[str] = None
    billing: Optional[str] = None
    currency: Optional[str] = None
    fx_rate: Optional[float] = None
    monthly_budget: Optional[float] = None
    low_balance_threshold: Optional[float] = None
    owner_id: Optional[str] = None
    agent_ids: Optional[List[str]] = None
    status: Optional[str] = None
    dashboard_url: Optional[str] = None
    key_hint: Optional[str] = None
    notes: Optional[str] = None


class TxnIn(BaseModel):
    account_id: str
    kind: str = "usage"
    date: Optional[str] = None
    amount: float
    units: Optional[float] = None
    unit_label: Optional[str] = ""
    client_id: Optional[str] = None
    project_id: Optional[str] = None
    agent_id: Optional[str] = None
    own: bool = False  # usage: our own, not a client's
    note: Optional[str] = ""
    post_to_ledger: bool = False


class BulkRow(BaseModel):
    date: str
    amount: float
    units: Optional[float] = None
    note: Optional[str] = ""
    client_id: Optional[str] = None
    project_id: Optional[str] = None


class BulkIn(BaseModel):
    account_id: str
    kind: str = "usage"
    unit_label: Optional[str] = ""
    rows: List[BulkRow]


class ConnectIn(BaseModel):
    provider: str
    key: str = Field(max_length=500)
    name: str = Field("", max_length=80)
    account_id: Optional[str] = None                              # an account that is already here; without one, a new account
    balance: Optional[float] = Field(None, ge=0, le=1e9)          # what the provider's page shows, for those that don't tell
    plan_price: Optional[float] = Field(None, ge=0, le=1e8)       # ElevenLabs: ₹ a month, so credits have a price


class KeyIn(BaseModel):
    key: str = Field(max_length=500)


class BalanceIn(BaseModel):
    amount: float = Field(ge=0, le=1e9)


class PlanIn(BaseModel):
    price: float = Field(ge=0, le=1e8)


class SourceIn(BaseModel):
    whose: Optional[str] = None                                   # "client" | "own" | "" (nobody yet)
    client_id: Optional[str] = None
    app: Optional[bool] = None                                    # this is the key the app itself works with


class LimitIn(BaseModel):
    monthly_limit: float = Field(ge=0, le=1e8)                    # ₹; 0 = none


class PriceIn(BaseModel):
    model: str = Field(min_length=2, max_length=120)
    input: float = Field(ge=0, le=10000)
    output: float = Field(ge=0, le=10000)
    cached: Optional[float] = Field(None, ge=0, le=10000)


def _need(user, write=False):
    if not has_permission(user, "finance.api_credits"):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")


def can_connect(user: dict) -> bool:
    return not user.get("is_agent") and has_permission(user, "ai_settings")


def _need_keys(user):
    _need(user)
    if not can_connect(user):
        raise HTTPException(status_code=403, detail="Connecting an AI account needs the AI settings permission")


async def _account(aid: str) -> dict:
    a = await db.api_accounts.find_one({"id": aid}, {"_id": 0})
    if not a:
        raise HTTPException(status_code=404, detail="API account not found")
    return a


def _mask_hint(h):
    """Keep only the last 4 characters of whatever was pasted — a full key must never be stored."""
    h = "".join(ch for ch in str(h or "") if not ch.isspace()).lstrip("….")
    return f"…{h[-4:]}" if h else ""


def _validate_account(d: dict):
    if d.get("key_hint") is not None:
        d["key_hint"] = _mask_hint(d["key_hint"])
    if "provider" in d and d["provider"] and d["provider"] not in PROVIDERS:
        raise HTTPException(status_code=400, detail="Unknown provider")
    if "billing" in d and d["billing"] and d["billing"] not in ("prepaid", "postpaid"):
        raise HTTPException(status_code=400, detail="Billing must be prepaid or postpaid")
    if "status" in d and d["status"] and d["status"] not in ("active", "paused", "closed"):
        raise HTTPException(status_code=400, detail="Status must be active, paused or closed")
    if d.get("currency") is not None:
        d["currency"] = d["currency"].upper().strip() if d["currency"].strip().lower() != "credits" else "credits"
    if d.get("fx_rate") is not None and d["fx_rate"] < 0:
        raise HTTPException(status_code=400, detail="Exchange rate must be positive")


# ───────────────────────── what is left ─────────────────────────
def view(a: dict, book: Optional[dict], today: Optional[date] = None) -> dict:
    """An account as people see it. book: its part of llm.ledger()."""
    today = today or ist_today()
    book = book or {"rows": [], "sum": None, "checked": None}
    fx = llm.fx_of(a)
    month, before = today.replace(day=1), (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    d30 = (today - timedelta(days=30)).isoformat()
    used = [(t["date"], float(t["amount"]), float(t["amount"]) * float(t.get("fx") or fx)) for t in book["rows"] if t.get("kind") == "usage" and t.get("date")]

    def total(which: int, start: str, end: str = "9") -> float:
        return sum(u[which] for u in used if start <= u[0] < end)
    mtd, mtd_inr = total(1, month.isoformat()), total(2, month.isoformat())
    prepaid = a.get("billing", "prepaid") == "prepaid"
    balance, how, checked = llm.balance_of(a, book) if prepaid else (None, "", None)
    # the pace: over 30 days, or since it is used, and at least a week, so one busy day doesn't look like an empty account
    days = min(30, max(7, (today - date.fromisoformat(min(u[0] for u in used))).days + 1)) if used else 30
    burn, burn_inr = sum(u[1] for u in used if u[0] > d30) / days, sum(u[2] for u in used if u[0] > d30) / days
    runway = round(max(0.0, balance) / burn, 1) if balance is not None and burn > 0 else None
    renews = (a.get("live") or {}).get("resets_on") if a.get("connected") else None
    enough = bool(renews and runway is not None and runway >= (date.fromisoformat(renews) - today).days)         # new credits come before these are gone
    threshold = float(a.get("low_balance_threshold") or 0)
    active = a.get("status", "active") == "active"
    low = bool(active and balance is not None and ((threshold and balance <= threshold) or (runway is not None and runway < LOW_RUNWAY_DAYS and not enough)))
    budget = float(a.get("monthly_budget") or 0)
    in_month = ((month + timedelta(days=32)).replace(day=1) - month).days
    projected, projected_inr = mtd / today.day * in_month, mtd_inr / today.day * in_month
    s, about = a.get("sync") or {}, llm.CONNECT.get(a.get("provider")) or {}
    a.update({
        "fx_rate": fx, "fx_auto": bool(a.get("fx_auto")),
        "balance": None if balance is None else round(balance, 2), "balance_inr": round(balance * fx, 2) if balance is not None and fx else None,
        "balance_from": how, "balance_at": checked, "renews_on": renews, "plan_credits": (a.get("live") or {}).get("of") if a.get("connected") else None,
        "used_mtd": round(mtd, 4), "used_mtd_inr": round(mtd_inr, 2),
        "used_last_month": round(total(1, before.isoformat(), month.isoformat()), 4), "used_last_month_inr": round(total(2, before.isoformat(), month.isoformat()), 2),
        "topups_mtd": round(sum(float(t["amount"]) for t in book["rows"] if t.get("kind") == "topup" and (t.get("date") or "") >= month.isoformat()), 2),
        "burn_per_day": round(burn, 4), "burn_per_day_inr": round(burn_inr, 2), "runway_days": runway,
        "budget_used_pct": round(100 * mtd / budget) if budget else None, "projected_month": round(projected, 2), "projected_month_inr": round(projected_inr, 2),
        "over_budget": bool(active and budget and projected > budget), "low_balance": low, "last_activity": max((t.get("date") or "" for t in book["rows"] if t.get("kind") != "balance"), default=None),
        "provider_label": PROVIDERS.get(a.get("provider"), a.get("provider")),
        "connected": bool(a.get("connected")), "can_connect": bool(about), "tells_balance": about.get("balance") == "live", "by_key": bool(about.get("by_key")), "top_up_url": about.get("billing") or a.get("dashboard_url") or "",
        "read_at": s.get("ok_at"), "read_error": (s.get("error") or "") if a.get("connected") else "", "reading": llm.busy(a), "lost": bool(a.get("connected") and a.get("lost")),
    })
    return _public(a)


def _public(a: dict) -> dict:
    return {k: v for k, v in a.items() if k not in ("sync", "live", "key_id", "balance_typed")}


async def views(q: Optional[dict] = None) -> List[dict]:
    await llm.settle()
    accounts = await db.api_accounts.find(q or {}, {"_id": 0}).sort("name", 1).to_list(20000)
    books = await llm.ledger([a["id"] for a in accounts])
    return [view(a, books.get(a["id"])) for a in accounts]


async def _names():
    async def of(coll):
        return {x["id"]: x["name"] for x in await db[coll].find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    return await of("clients"), await of("projects"), await of("ai_agents"), await of("users")


@router.get("/finance/api-credits/meta")
async def meta(user: dict = Depends(get_current_user)):
    _need(user)
    rates = await llm.fx_rates()
    people = await db.clients.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)
    return {"clients": sorted(people, key=lambda c: str(c.get("name") or "").lower()), "providers": [{"value": k, "label": v} for k, v in PROVIDERS.items()], "kinds": KINDS, "currencies": [*rates, "credits"], "default_fx": rates, "low_runway_days": LOW_RUNWAY_DAYS,
            "can_delete": has_permission(user, "finance.delete"), "can_connect": can_connect(user),
            "connect": [{"provider": k, **{x: v[x] for x in ("label", "models", "key", "url", "balance", "by_key", "steps", "billing")}} for k, v in llm.CONNECT.items()], "google_note": llm.GOOGLE_NOTE}


@router.get("/finance/api-credits/accounts")
async def list_accounts(user: dict = Depends(get_current_user)):
    """What is left on every LLM / API account (balance, and in ₹ balance_inr), what it used this month, and how many days the balance lasts (runway_days).
    balance_from: live = the provider says so, checked = somebody typed in what the provider showed and the use since is taken off, entries = top-ups minus use; empty = nobody has set it."""
    _need(user)
    _, _, agents, users = await _names()
    out = await views()
    for a in out:
        a["owner_name"] = users.get(a.get("owner_id"))
        a["agents"] = [{"id": i, "name": agents[i]} for i in (a.get("agent_ids") or []) if i in agents]
    return out


@router.get("/finance/api-credits/overview")
async def overview(user: dict = Depends(get_current_user)):
    """All LLM / API accounts together, in ₹: what is left, this month, last month, 30 days day by day, and the biggest clients, projects and AI agents of the month."""
    _need(user)
    accounts = await views()
    rates = {a["id"]: a["fx_rate"] for a in accounts}
    clients, projects, agents, _ = await _names()
    today = ist_today()
    month = today.replace(day=1).isoformat()
    by_day = {r.get("date"): r["inr"] for r in await sums({"date": {"$gte": (today - timedelta(days=29)).isoformat()}}, {"date": "$date"}, rates)}

    async def group(field, names):
        out: Dict[str, float] = defaultdict(float)
        for r in await sums({"date": {"$gte": month}, field: {"$nin": [None, ""]}}, {field: f"${field}"}, rates):
            out[r[field]] += r["inr"]
        return sorted([{"id": k, "name": names.get(k, "—"), "value": round(v, 2)} for k, v in out.items()], key=lambda x: -x["value"])[:8]
    active = [a for a in accounts if a.get("status") == "active"]
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    return {
        "accounts": len(accounts), "active": len(active), "balance_inr": round(sum(a["balance_inr"] or 0 for a in active)), "no_balance": sum(1 for a in active if a.get("billing") == "prepaid" and a["balance"] is None),
        **{f"{k}_inr": round(sum(a[f"{k}_inr"] for a in accounts)) for k in ("used_mtd", "used_last_month", "projected_month")},
        "budget_inr": round(sum(float(a.get("monthly_budget") or 0) * a["fx_rate"] for a in active)), "burn_per_day_inr": round(sum(a["burn_per_day_inr"] for a in active)),
        "low_balance": [{k: a[k] for k in ("id", "name", "balance", "currency", "runway_days")} for a in active if a["low_balance"]],
        "over_budget": [{k: a[k] for k in ("id", "name", "budget_used_pct")} for a in active if a["over_budget"]],
        "daily": [{"date": d[5:], "value": round(by_day.get(d, 0), 2)} for d in days],
        "by_account": sorted([{"id": a["id"], "name": a["name"], "value": round(a["used_mtd_inr"], 2)} for a in accounts if a["used_mtd_inr"]], key=lambda x: -x["value"]),
        "by_client": await group("client_id", clients), "by_project": await group("project_id", projects), "by_agent": await group("agent_id", agents),
    }


# ───────────────────────── what each client used ─────────────────────────
async def sums(match: dict, by: Dict[str, str], rates: Dict[str, float]) -> List[dict]:
    """Usage lines added up: for every group (and account) amount in the account's currency, inr, units and how many. A line that came by itself has the ₹ rate of its day."""
    has_rate = {"$gt": ["$fx", 0]}
    rows = await db.api_credit_txns.aggregate([
        {"$match": {"kind": "usage", **match}},
        {"$group": {"_id": {**by, "account_id": "$account_id"}, "amount": {"$sum": "$amount"}, "units": {"$sum": {"$ifNull": ["$units", 0]}}, "n": {"$sum": 1},
                    "fixed": {"$sum": {"$cond": [has_rate, {"$multiply": ["$amount", "$fx"]}, 0]}}, "loose": {"$sum": {"$cond": [has_rate, 0, "$amount"]}}}},
    ]).to_list(200000)
    out: Dict[tuple, dict] = {}
    for r in rows:
        k = r["_id"]
        x = {**{f: k.get(f) for f in by}, "account_id": k.get("account_id"), "amount": r["amount"], "units": r["units"], "n": r["n"], "inr": r["fixed"] + r["loose"] * rates.get(k.get("account_id"), 1.0)}
        had = out.setdefault(tuple(x[f] for f in (*by, "account_id")), {**x, "amount": 0, "units": 0, "n": 0, "inr": 0})          # a field that is missing and one that is empty are the same
        for f in ("amount", "units", "n", "inr"):
            had[f] += x[f]
    return list(out.values())


def _month(month: Optional[str]) -> date:
    if not month:
        return ist_today().replace(day=1)
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=400, detail="Months look like 2026-12")
    return date.fromisoformat(month + "-01")


def _after_month(first: date) -> date:
    return (first + timedelta(days=32)).replace(day=1)


def _limit(spent: float, limit: float) -> dict:
    pct = round(100 * spent / limit) if limit else None
    return {"limit": limit or None, "limit_pct": pct, "limit_state": "" if pct is None or pct < NEAR else "near" if pct < 100 else "over"}


async def client_use(month: Optional[str] = None) -> dict:
    """What clients() and the alerts work with."""
    await llm.settle()
    first = _month(month)
    before, end = (first - timedelta(days=1)).replace(day=1), _after_month(first)
    accounts = {a["id"]: a for a in await db.api_accounts.find({}, {"_id": 0, "id": 1, "name": 1, "provider": 1, "currency": 1, "fx_rate": 1}).to_list(20000)}
    clients = {c["id"]: c for c in await db.clients.find({}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1}).to_list(20000)}
    limits = {x["client_id"]: float(x["monthly_limit"]) for x in await db.ai_client_limits.find({}, {"_id": 0}).to_list(20000)}
    rows = await sums({"date": {"$gte": before.isoformat(), "$lt": end.isoformat()}}, {"client_id": "$client_id", "own": "$own", "month": {"$substrCP": ["$date", 0, 7]}}, {i: llm.fx_of(a) for i, a in accounts.items()})
    who: Dict[str, dict] = {}

    def of(key: str) -> dict:
        return who.setdefault(key, {"inr": 0.0, "last_inr": 0.0, "by_account": defaultdict(float)})
    for r in rows:
        x = of(r["client_id"] if r["client_id"] in clients else OWN if r["own"] else NOBODY)
        if r["month"] == first.isoformat()[:7]:
            x["inr"] += r["inr"]
            x["by_account"][r["account_id"]] += r["inr"]
        else:
            x["last_inr"] += r["inr"]
    for cid in limits:
        if cid in clients:
            of(cid)

    def neat(x: dict) -> dict:
        return {"inr": round(x["inr"], 2), "last_inr": round(x["last_inr"], 2), "by_account": {i: round(v, 2) for i, v in sorted(x["by_account"].items(), key=lambda y: -y[1]) if v}}
    per_account: Dict[str, float] = defaultdict(float)
    for x in who.values():
        for i, v in x["by_account"].items():
            per_account[i] += v
    given = [{"client_id": k, "name": clients[k]["name"], "branch_id": clients[k].get("branch_id"), **neat(x), **_limit(x["inr"], limits.get(k, 0))} for k, x in who.items() if k in clients]
    empty = {"inr": 0.0, "last_inr": 0.0, "by_account": {}}
    return {"month": first.isoformat()[:7], "clients": sorted(given, key=lambda x: (-x["inr"], -x["last_inr"], x["name"].lower())), "own": neat(who.get(OWN, empty)), "none": neat(who.get(NOBODY, empty)),
            "accounts": [{"id": i, "name": (accounts.get(i) or {}).get("name", "—"), "provider": (accounts.get(i) or {}).get("provider", "other"), "inr": round(v, 2)} for i, v in sorted(per_account.items(), key=lambda y: -y[1]) if v]}


async def _months() -> List[str]:
    now = ist_today().isoformat()[:7]
    first = await db.api_credit_txns.find_one({"kind": "usage"}, {"_id": 0, "date": 1}, sort=[("date", 1)])
    m, out = date.fromisoformat(min((first or {}).get("date", now)[:7], now) + "-01"), []
    while m.isoformat()[:7] <= now:
        out.append(m.isoformat()[:7])
        m = _after_month(m)
    return out[::-1][:36]


@router.get("/finance/api-credits/clients")
async def clients(month: Optional[str] = None, user: dict = Depends(get_current_user)):
    """How much AI (LLM credits) each client used in a month, in ₹ and split by LLM account; `own` is our own use, `none` is use nobody was given yet. month: 2026-12; without it, this month."""
    _need(user)
    d = await client_use(month)
    for k in ("inr", "last_inr"):
        d[f"clients_{k}"] = round(sum(x[k] for x in d["clients"]), 2)
        d[f"total_{k}"] = round(d[f"clients_{k}"] + d["own"][k] + d["none"][k], 2)
    d["months"] = await _months()
    d["waiting_keys"] = await db.api_sources.count_documents({"last_used": {"$gte": d["month"] + "-01"}, "$or": [{"for": None}, {"for": "client", "client_id": None}]})
    d["unpriced"] = sorted({r["model"] for r in await db.api_credit_txns.find({"unpriced": True, "date": {"$gte": d["month"] + "-01", "$lt": _after_month(_month(d["month"])).isoformat()}}, {"_id": 0, "model": 1}).to_list(2000)})
    return d


@router.get("/finance/api-credits/clients/{client_id}")
async def client_detail(client_id: str, month: Optional[str] = None, user: dict = Depends(get_current_user)):
    """One client's AI use in a month: day by day, for each LLM account and model, and what it was for (the assistant in the client login, WhatsApp, a key of theirs …). client_id "own" is our own use, "none" what nobody was given yet."""
    _need(user)
    await llm.settle()
    first = _month(month)
    end = _after_month(first)
    c = await db.clients.find_one({"id": client_id}, {"_id": 0, "id": 1, "name": 1}) if client_id not in (OWN, NOBODY) else None
    if client_id not in (OWN, NOBODY) and not c:
        raise HTTPException(status_code=404, detail="Client not found")
    there = await db.clients.distinct("id") if not c else []
    match = {"client_id": client_id} if c else {"client_id": {"$nin": there}, "own": True if client_id == OWN else {"$ne": True}}
    accounts = {a["id"]: a for a in await db.api_accounts.find({}, {"_id": 0}).to_list(20000)}
    rates = {i: llm.fx_of(a) for i, a in accounts.items()}
    span = {**match, "date": {"$gte": first.isoformat(), "$lt": end.isoformat()}}
    rows = await sums(span, {"date": "$date", "model": "$model", "purpose": "$purpose", "source_id": "$source_id"}, rates)
    sources = {s["id"]: s for s in await db.api_sources.find({"id": {"$in": [r["source_id"] for r in rows if r["source_id"]]}}, {"_id": 0}).to_list(20000)}
    start = first
    for _ in range(5):
        start = (start - timedelta(days=1)).replace(day=1)
    by_month: Dict[str, float] = defaultdict(float)
    for r in await sums({**match, "date": {"$gte": start.isoformat(), "$lt": end.isoformat()}}, {"month": {"$substrCP": ["$date", 0, 7]}}, rates):
        by_month[r["month"]] += r["inr"]
    by_day: Dict[str, float] = defaultdict(float)
    per: Dict[str, dict] = {}
    uses: Dict[tuple, dict] = {}
    for r in rows:
        by_day[r["date"]] += r["inr"]
        a = per.setdefault(r["account_id"], {"amount": 0.0, "inr": 0.0, "models": {}})
        m = a["models"].setdefault(r["model"] or "", {"model": r["model"] or "", "amount": 0.0, "inr": 0.0, "units": 0})
        for x in (a, m):
            x["amount"] += r["amount"]
            x["inr"] += r["inr"]
        m["units"] += r["units"] or 0
        s = sources.get(r["source_id"]) or {}
        label = usage.PURPOSES.get(r["purpose"] or "") or (" / ".join(x for x in (s.get("group"), s.get("name")) if x) if s else "Typed in")
        u = uses.setdefault((r["purpose"] or "", label, r["account_id"]), {"what": label, "by_app": bool(r["purpose"]), "account": (accounts.get(r["account_id"]) or {}).get("name", "—"), "inr": 0.0})
        u["inr"] += r["inr"]
    last_day = min(end - timedelta(days=1), max(ist_today(), date.fromisoformat(max(by_day, default="2000-01-01"))))
    total = sum(by_day.values())
    limit = float((await db.ai_client_limits.find_one({"client_id": client_id}, {"_id": 0}) or {}).get("monthly_limit") or 0) if c else 0
    months = [(first.isoformat()[:7], round(total, 2))]
    m = first
    for _ in range(5):
        m = (m - timedelta(days=1)).replace(day=1)
        months.append((m.isoformat()[:7], round(by_month.get(m.isoformat()[:7], 0), 2)))
    return {
        "client_id": client_id, "name": c["name"] if c else "Our own use" if client_id == OWN else "Not given to a client yet", "month": first.isoformat()[:7], "inr": round(total, 2), "last_inr": months[1][1], **_limit(total, limit),
        "days": [{"date": (first + timedelta(days=i)).isoformat(), "inr": round(by_day.get((first + timedelta(days=i)).isoformat(), 0), 2)} for i in range((last_day - first).days + 1)],
        "by_month": [{"month": k, "inr": v} for k, v in months[::-1]],
        "accounts": [{"id": i, "name": (accounts.get(i) or {}).get("name", "—"), "provider": (accounts.get(i) or {}).get("provider", "other"), "currency": (accounts.get(i) or {}).get("currency", "INR"),
                      "amount": round(x["amount"], 4), "inr": round(x["inr"], 2), "models": [{**y, "amount": round(y["amount"], 4), "inr": round(y["inr"], 2)} for y in sorted(x["models"].values(), key=lambda y: -y["inr"])]}
                     for i, x in sorted(per.items(), key=lambda y: -y[1]["inr"])],
        "uses": [{**u, "inr": round(u["inr"], 2)} for u in sorted(uses.values(), key=lambda x: -x["inr"])],
    }


@router.put("/finance/api-credits/clients/{client_id}/limit")
async def set_limit(client_id: str, body: LimitIn, user: dict = Depends(get_current_user)):
    """A monthly limit in ₹ for a client's AI use: we hear about it at 80% and at 100%. 0 takes it away. Nothing is switched off by itself."""
    _need(user)
    c = await db.clients.find_one({"id": client_id}, {"_id": 0, "name": 1})
    if not c:
        raise HTTPException(status_code=404, detail="Client not found")
    if body.monthly_limit:
        await db.ai_client_limits.update_one({"client_id": client_id}, {"$set": {"monthly_limit": round(body.monthly_limit, 2), "by": user["id"], "at": _now()}, "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)
    else:
        await db.ai_client_limits.delete_one({"client_id": client_id})
    await log_activity(user, "ai_limit_set", "client", client_id, f"{c['name']}: AI limit " + (f"₹{body.monthly_limit:,.0f} a month" if body.monthly_limit else "removed"))
    return {"client_id": client_id, "monthly_limit": round(body.monthly_limit, 2)}


# ───────────────────────── keys: which one is for whom ─────────────────────────
COMMON = {"private", "limited", "group", "company", "traders", "trading", "solutions", "services", "technologies", "technology", "india", "enterprises", "industries", "creative", "fashion", "store",
          "stores", "international", "global", "tamil", "nadu", "digital", "agency", "associates", "systems", "products", "project", "default", "client", "production", "test", "website", "dotindot"}


def _words(text: str) -> List[str]:
    return [w for w in re.split(r"[^a-z0-9]+", str(text or "").lower()) if w]


def suggest(source: dict, clients: List[dict]) -> Optional[dict]:
    """The client a key is named after ("kongu-prod" → Kongu Textiles), when there is exactly one."""
    text = _words(f"{source.get('name')} {source.get('group')}")
    glued = "".join(text)
    best: Dict[int, List[dict]] = defaultdict(list)
    for c in clients:
        words = _words(c["name"])
        own = [w for w in words if len(w) >= 3 and w not in COMMON]
        score = sum(len(w) for w in own if w in text or (len(w) >= 5 and w in glued))
        if words and len("".join(words)) >= 4 and "".join(words) in glued:
            score += 100
        if score:
            best[score].append(c)
    top = best[max(best)] if best else []
    return {"client_id": top[0]["id"], "client_name": top[0]["name"]} if len(top) == 1 else None


@router.get("/finance/api-credits/sources")
async def sources(account_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    """The API keys at the connected LLM accounts, what each used this month and last month, and which client it is for. The key itself is never known here: only its name and last characters."""
    _need(user)
    await llm.settle()
    accounts = {a["id"]: a for a in await db.api_accounts.find({}, {"_id": 0}).sort("name", 1).to_list(20000)}
    q = {"account_id": account_id} if account_id else {}
    rows = [s for s in await db.api_sources.find(q, {"_id": 0}).to_list(20000) if s["account_id"] in accounts]
    first = ist_today().replace(day=1)
    before = (first - timedelta(days=1)).replace(day=1)
    used: Dict[tuple, float] = defaultdict(float)
    for r in await sums({**q, "source_id": {"$ne": None}, "date": {"$gte": before.isoformat()}}, {"source_id": "$source_id", "month": {"$substrCP": ["$date", 0, 7]}}, {i: llm.fx_of(a) for i, a in accounts.items()}):
        used[(r["source_id"], r["month"])] += r["inr"]
    keys: Dict[str, set] = {}
    for i in {s["account_id"] for s in rows}:
        recent = await db.ai_usage_days.distinct("key", {"account_id": i, "day": {"$gte": before.isoformat()}})
        keys[i] = await llm.app_keys(accounts[i]["provider"]) | set(recent)
    clients = await db.clients.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)
    names = {c["id"]: c["name"] for c in clients}
    out = []
    for s in rows:
        app, given = bool(keys[s["account_id"]]) and llm.ours(s, keys[s["account_id"]]), s.get("for") == "own" or s.get("client_id") in names
        out.append({"id": s["id"], "account_id": s["account_id"], "account_name": accounts[s["account_id"]]["name"], "provider": accounts[s["account_id"]]["provider"], "name": s["name"], "hint": s.get("hint") or "",
                    "group": s.get("group") or "", "gone": bool(s.get("gone")), "last_used": s.get("last_used"), "inr": round(used[(s["id"], first.isoformat()[:7])], 2), "last_inr": round(used[(s["id"], before.isoformat()[:7])], 2),
                    "whose": s.get("for") if given else None, "client_id": s.get("client_id") if s.get("client_id") in names else None, "client_name": names.get(s.get("client_id")), "app": app, "given": given,
                    "suggest": None if given or app else suggest(s, clients)})
    out.sort(key=lambda x: (x["given"] or not (x["inr"] or x["last_inr"]), -x["inr"], -x["last_inr"], x["name"].lower()))
    return {"rows": out, "waiting": sum(1 for x in out if not x["given"] and (x["inr"] or x["last_inr"])),
            "lost": [{"id": i, "name": a["name"], "ends_in": sorted(await llm.app_keys(a["provider"]))} for i, a in accounts.items() if a.get("connected") and a.get("lost") and (not account_id or i == account_id)]}


@router.put("/finance/api-credits/sources/{source_id}")
async def give_source(source_id: str, body: SourceIn, user: dict = Depends(get_current_user)):
    """Say whom a key is for: whose="client" with a client_id, whose="own" for ourselves, whose="" for nobody yet. It counts for everything the key used, also before today."""
    _need(user)
    s = await db.api_sources.find_one({"id": source_id}, {"_id": 0})
    if not s:
        raise HTTPException(status_code=404, detail="This key isn't in the list any more")
    a = await _account(s["account_id"])
    sets: Dict[str, Any] = {}
    label = ""
    if body.whose is not None:
        if body.whose not in ("client", "own", ""):
            raise HTTPException(status_code=400, detail="Choose a client, or ourselves")
        if body.whose == "client":
            c = await db.clients.find_one({"id": body.client_id or ""}, {"_id": 0, "name": 1})
            if not c:
                raise HTTPException(status_code=400, detail="Choose a client")
            label = c["name"]
        else:
            label = "ourselves" if body.whose == "own" else "nobody yet"
        sets.update({"for": body.whose or None, "client_id": body.client_id if body.whose == "client" else None, "project_id": None, "by": user["id"], "at": _now()})
    if body.app is not None:
        sets["app"] = body.app
        if body.app and body.whose is None and not s.get("for"):
            sets["for"] = "own"
        label = label or ("this app's own key" if body.app else "not this app's key")
        if body.app:
            await db.api_sources.update_many({"account_id": a["id"], "app": True}, {"$set": {"app": None}})
    if not sets:
        raise HTTPException(status_code=400, detail="Nothing to change")
    await db.api_sources.update_one({"id": source_id}, {"$set": sets})
    async with llm.lock(a["id"]):
        await llm.derive(a["id"], "2000-01-01")
    await log_activity(user, "ai_key_given", "api_account", a["id"], f"{a['name']} · {s['name']}: {label}")
    return await db.api_sources.find_one({"id": source_id}, {"_id": 0})


# ───────────────────────── connecting ─────────────────────────
def _clean(provider: str, key: str) -> str:
    about = llm.CONNECT.get(provider)
    if not about:
        raise HTTPException(status_code=400, detail="This provider can't be connected")
    key = "".join(key.split())
    if not llm.KEY_RE.match(key):
        raise HTTPException(status_code=400, detail=f"This doesn't look like a key from {about['label']}. Copy it again, all of it.")
    return key


async def _try(provider: str, key: str, but: str = "") -> Optional[dict]:
    """The key works and isn't here yet. Returns what is left, where the provider says so."""
    there = await db.api_accounts.find_one({"key_id": usage.digest(key), "connected": True, "id": {"$ne": but}}, {"_id": 0, "name": 1})
    if there:
        raise HTTPException(status_code=409, detail=f"This key is connected already, as {there['name']}")
    try:
        return await llm.look(provider, key)
    except llm.ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def _keep_key(a: dict, key: str, user: dict, live: Optional[dict]) -> None:
    await db.api_account_keys.update_one({"account_id": a["id"]}, {"$set": {"key_enc": encrypt_secret(key), "by": user["id"], "at": _now()}, "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)
    sets: Dict[str, Any] = {"connected": True, "key_id": usage.digest(key), "key_hint": f"…{key[-4:]}", "not_ours": False, "updated_at": _now(), "sync.error": "", "sync.whole_at": None}
    if live:
        sets["live"] = {**live, "at": _now()}
        if live["currency"] != a.get("currency"):
            sets |= {"currency": live["currency"], "fx_rate": (await llm.fx_rates()).get(live["currency"], 0.0), "fx_auto": live["currency"] != "credits"}
    await db.api_accounts.update_one({"id": a["id"]}, {"$set": sets})


@router.post("/finance/api-credits/connect")
async def connect(body: ConnectIn, user: dict = Depends(get_current_user)):
    """Connect an LLM account with a key that reads costs. The key is tried first, then kept encrypted and never shown again."""
    _need_keys(user)
    key = _clean(body.provider, body.key)
    a = None
    if body.account_id:
        a = await _account(body.account_id)
        if a["provider"] != body.provider or a.get("connected"):
            raise HTTPException(status_code=400, detail="This account can't take the key: it is another provider's, or connected already")
    live = await _try(body.provider, key)
    if not a:                                                                                   # the one the app opened for its own use, else a new one
        a = await db.api_accounts.find_one({"provider": body.provider, "by_app": True, "connected": {"$ne": True}, "status": "active"}, {"_id": 0})
    if not a:
        name = " ".join(body.name.split()) or llm.LABEL[body.provider]
        a = {**llm.new_account(body.provider, name, await llm.fx_rates()), "owner_id": user["id"], "created_by": user["id"]}
        await db.api_accounts.insert_one(dict(a))
    elif body.name.strip():
        await db.api_accounts.update_one({"id": a["id"]}, {"$set": {"name": " ".join(body.name.split())}})
    await _keep_key(a, key, user, live)
    if body.plan_price:
        await _plan(a["id"], body.plan_price)
    await log_activity(user, "api_account_connected", "api_account", a["id"], body.name.strip() or a["name"])
    if body.balance is not None and llm.CONNECT[body.provider]["balance"] == "checked":         # it counts once we know what was used until now
        await db.api_accounts.update_one({"id": a["id"]}, {"$set": {"balance_typed": {"amount": body.balance, "by": user["id"]}}})
    llm.later(llm.sync(a["id"]))
    return view(await _account(a["id"]), (await llm.ledger([a["id"]])).get(a["id"])) | {"reading": True}


@router.put("/finance/api-credits/accounts/{account_id}/key")
async def change_key(account_id: str, body: KeyIn, user: dict = Depends(get_current_user)):
    """Another key for the same account (the old one was deleted at the provider, say)."""
    _need_keys(user)
    a = await _account(account_id)
    key = _clean(a["provider"], body.key)
    live = await _try(a["provider"], key, but=a["id"])
    await _keep_key(a, key, user, None if a.get("live") else live)                              # what is gone since the last look still counts as used
    await log_activity(user, "api_account_key_changed", "api_account", a["id"], a["name"])
    llm.later(llm.sync(a["id"]))
    return {"ok": True}


@router.delete("/finance/api-credits/accounts/{account_id}/key")
async def disconnect(account_id: str, user: dict = Depends(get_current_user)):
    """Forget the key. What was read stays; from now on the account is kept by hand."""
    _need_keys(user)
    a = await _account(account_id)
    await db.api_account_keys.delete_one({"account_id": a["id"]})
    left = (a.get("live") or {}).get("left")
    await db.api_accounts.update_one({"id": a["id"]}, {"$set": {"connected": False, "key_id": "", "key_hint": "", "lost": False, "sync.error": "", "updated_at": _now()}, "$unset": {"live": ""}})
    if left is not None:                                                                        # the last thing the provider said is where counting by hand starts
        await llm.check_balance(a["id"], left, user["id"])
    await log_activity(user, "api_account_disconnected", "api_account", a["id"], a["name"])
    return {"ok": True}


@router.post("/finance/api-credits/accounts/{account_id}/sync")
async def read_now(account_id: str, user: dict = Depends(get_current_user)):
    """Ask the provider again now, instead of within the hour."""
    _need(user)
    a = await _account(account_id)
    if not a.get("connected"):
        raise HTTPException(status_code=400, detail="This account isn't connected")
    r = await llm.sync(a["id"])
    if r.get("error"):
        raise HTTPException(status_code=502, detail=r["error"])
    return view(await _account(a["id"]), (await llm.ledger([a["id"]])).get(a["id"]))


@router.post("/finance/api-credits/accounts/{account_id}/balance")
async def set_balance(account_id: str, body: BalanceIn, user: dict = Depends(get_current_user)):
    """What the provider's own page shows is left right now, in the account's currency. What is used from here on is taken off it, and top-ups are added."""
    _need(user)
    a = await _account(account_id)
    if a.get("billing", "prepaid") != "prepaid":
        raise HTTPException(status_code=400, detail="This account is billed after use, so it has no balance")
    if a.get("connected") and llm.CONNECT.get(a["provider"], {}).get("balance") == "live":
        raise HTTPException(status_code=400, detail=f"{PROVIDERS[a['provider']]} says itself what is left")
    if a.get("connected"):
        await llm.sync(a["id"])                                                                 # everything used until now has to be known
    await llm.check_balance(a["id"], body.amount, user["id"])
    await log_activity(user, "api_balance_set", "api_account", a["id"], f"{a['name']}: {body.amount:g} {a.get('currency', '')} left")
    return view(await _account(a["id"]), (await llm.ledger([a["id"]])).get(a["id"]))


async def _plan(aid: str, price: float) -> None:
    a = await _account(aid)
    of = (a.get("live") or {}).get("of")
    rate = round(price / of, 6) if of and price else 0.0
    await db.api_accounts.update_one({"id": aid}, {"$set": {"plan_price": price, "fx_rate": rate, "fx_auto": False}})
    await db.api_credit_txns.update_many({"account_id": aid, "source": {"$in": list(llm.AUTO)}}, {"$set": {"fx": rate}})


@router.put("/finance/api-credits/accounts/{account_id}/plan")
async def set_plan(account_id: str, body: PlanIn, user: dict = Depends(get_current_user)):
    """What a plan with credits (ElevenLabs) costs a month in ₹, so that use in credits has a price."""
    _need(user)
    a = await _account(account_id)
    if a.get("currency") != "credits":
        raise HTTPException(status_code=400, detail="This account isn't counted in credits")
    await _plan(a["id"], round(body.price, 2))
    await log_activity(user, "api_account_updated", "api_account", a["id"], f"{a['name']}: plan ₹{body.price:,.0f} a month")
    return view(await _account(a["id"]), (await llm.ledger([a["id"]])).get(a["id"]))


@router.post("/finance/api-credits/accounts/{account_id}/not-ours")
async def app_elsewhere(account_id: str, user: dict = Depends(get_current_user)):
    """The app's own key belongs to another account of this provider."""
    _need(user)
    a = await _account(account_id)
    await llm.not_ours(a["id"])
    await log_activity(user, "api_account_updated", "api_account", a["id"], f"{a['name']}: this app works with another account")
    return {"ok": True}


# ───────────────────────── prices of the models ─────────────────────────
@router.get("/finance/api-credits/prices")
async def model_prices(user: dict = Depends(get_current_user)):
    """The prices the app counts its own AI use with: US dollars for a million tokens, for every model it used in the last 60 days and those somebody typed in."""
    _need(user)
    book = await usage.prices()
    since = (ist_today() - timedelta(days=60)).isoformat()
    used = {r["_id"]: r async for r in db.ai_usage_days.aggregate([{"$match": {"day": {"$gte": since}}}, {"$group": {
        "_id": "$model", "calls": {"$sum": "$calls"}, "waiting": {"$sum": "$unpriced"}, "tokens": {"$sum": {"$add": ["$inp", "$out", "$read", "$write"]}}, "cost": {"$sum": "$cost"}}}])}
    out = []
    for m in sorted({*used, *book["own"]}):
        p, u = usage.price_of(book, m), used.get(m) or {}
        out.append({"model": m, "input": p and p["in"], "output": p and p["out"], "cached": p and p["read"], "from": p["from"] if p else "", "calls": u.get("calls", 0), "tokens": u.get("tokens", 0),
                    "usd": round(u.get("cost", 0), 4), "waiting": u.get("waiting", 0)})
    return {"models": sorted(out, key=lambda x: (x["input"] is not None, -x["calls"])), "list_size": len(book["list"]), "at": book["at"], "error": book["error"]}


@router.put("/finance/api-credits/prices")
async def set_price(body: PriceIn, user: dict = Depends(get_current_user)):
    """A model's own price (US dollars for a million tokens), when the public list has none or another one. It counts from the 1st of this month."""
    _need(user)
    m = usage.norm(body.model)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,79}", m):
        raise HTTPException(status_code=400, detail="This doesn't look like the name of a model")
    cached = body.input if body.cached is None else body.cached
    await db.settings.update_one({"id": "ai_prices"}, {"$set": {f"own.{m}": {"in": body.input, "out": body.output, "read": cached, "write": body.input}}}, upsert=True)
    await usage.reprice(m, since=usage.utc_day()[:8] + "01")
    await llm.settle()
    await log_activity(user, "ai_price_set", "settings", "ai_prices", f"{m}: ${body.input:g} in, ${body.output:g} out for a million tokens")
    return {"ok": True, "model": m}


@router.delete("/finance/api-credits/prices/{model}")
async def drop_price(model: str, user: dict = Depends(get_current_user)):
    """Back to the public list price."""
    _need(user)
    m = usage.norm(model)
    if m not in (await usage.prices())["own"]:
        raise HTTPException(status_code=404, detail="Nobody typed in a price for this model")
    await db.settings.update_one({"id": "ai_prices"}, {"$unset": {f"own.{m}": ""}})
    await usage.reprice(m, since=usage.utc_day()[:8] + "01")
    await llm.settle()
    return {"ok": True}


# ───────────────────────── entries ─────────────────────────
@router.get("/finance/api-credits/txns")
async def list_txns(account_id: Optional[str] = None, kind: Optional[str] = None, client_id: Optional[str] = None,
                    project_id: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None, by: Optional[str] = None,
                    limit: int = Query(300, ge=1, le=2000), user: dict = Depends(get_current_user)):
    """Every line: top-ups, balances somebody checked, and usage (source "report" = from the provider, "app" = counted by this app, empty = typed in). by: "people" (typed in) or "itself"."""
    _need(user)
    q = {}
    for k, v in (("account_id", account_id), ("kind", kind), ("client_id", client_id), ("project_id", project_id)):
        if v:
            q[k] = v
    if start or end:
        q["date"] = {**({"$gte": start} if start else {}), **({"$lte": end} if end else {})}
    if by in ("people", "itself"):
        q["source"] = {"$nin" if by == "people" else "$in": list(llm.AUTO)}
    rows = await db.api_credit_txns.find(q, {"_id": 0}).sort([("date", -1), ("created_at", -1)]).to_list(limit)
    accts = {a["id"]: a for a in await db.api_accounts.find({}, {"_id": 0, "id": 1, "name": 1, "currency": 1, "fx_rate": 1}).to_list(20000)}
    keys = {s["id"]: s["name"] for s in await db.api_sources.find({"id": {"$in": list({r["source_id"] for r in rows if r.get("source_id")})}}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    clients_, projects, agents, users = await _names()
    for r in rows:
        a = accts.get(r["account_id"], {})
        r["account_name"] = a.get("name")
        r["currency"] = a.get("currency", "INR")
        r["amount_inr"] = round(float(r["amount"]) * float(r.get("fx") or llm.fx_of(a)), 2)
        r["client_name"] = clients_.get(r.get("client_id"))
        r["project_name"] = projects.get(r.get("project_id"))
        r["agent_name"] = agents.get(r.get("agent_id"))
        r["entered_by_name"] = users.get(r.get("created_by"))
        r["auto"] = r.get("source") in llm.AUTO
        if r["auto"]:
            r["note"] = usage.PURPOSES.get(r.get("purpose") or "") or keys.get(r.get("source_id")) or ""
    return rows


@router.get("/finance/api-credits/accounts/{account_id}")
async def get_account(account_id: str, user: dict = Depends(get_current_user)):
    """One LLM / API account: what is left, the last 30 days (use, and the balance at the end of the day where it is known), its latest lines, and those somebody typed in."""
    _need(user)
    await llm.settle()
    raw = await _account(account_id)
    today = ist_today()
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    book = (await llm.ledger([account_id], since=min(days[0], (today.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat()))).get(account_id)
    e = view(dict(raw), book)
    rows = (book or {}).get("rows") or []
    known = {x["day"]: x["left"] for x in await db.api_balance_days.find({"account_id": account_id, "day": {"$gte": days[0]}}, {"_id": 0}).to_list(60)}
    left, series = e["balance"], []
    for d in reversed(days):                                                                    # backwards from today: what was used comes back, what was put in goes
        day = [t for t in rows if t.get("date") == d]
        series.append({"date": d[5:], "usage": round(sum(float(t["amount"]) for t in day if t.get("kind") == "usage"), 4), "balance": round(known[d], 2) if d in known else None if left is None or e["balance_from"] == "live" else round(left, 2)})
        if left is not None:
            left -= sum(llm.signed(t) for t in day)
        if e["balance_from"] == "checked" and d <= book["checked"]["date"]:
            left = None                                                                         # before somebody looked, nobody knows
    e["series"] = series[::-1]
    for name, by, n in (("txns", None, 500), ("typed", "people", 12)):
        e[name] = await list_txns(account_id=account_id, kind=None, client_id=None, project_id=None, start=None, end=None, by=by, limit=n, user=user)
    return e


@router.post("/finance/api-credits/accounts")
async def create_account(body: AccountIn, user: dict = Depends(get_current_user)):
    _need(user)
    d = body.model_dump()
    _validate_account(d)
    if not d["name"].strip():
        raise HTTPException(status_code=400, detail="Give the account a name")
    rates = await llm.fx_rates()
    d["fx_auto"] = not d.get("fx_rate") and d["currency"] in rates and d["currency"] != "INR"
    d["fx_rate"] = d.get("fx_rate") or rates.get(d["currency"], 0.0 if d["currency"] == "credits" else 1.0)
    d.update({"id": str(uuid.uuid4()), "owner_id": d.get("owner_id") or user["id"], "connected": False, "created_at": _now(), "updated_at": _now(), "created_by": user["id"]})
    await db.api_accounts.insert_one(dict(d))
    await log_activity(user, "api_account_created", "api_account", d["id"], d["name"])
    d.pop("_id", None)
    return d


@router.put("/finance/api-credits/accounts/{account_id}")
async def update_account(account_id: str, body: AccountUpdate, user: dict = Depends(get_current_user)):
    _need(user)
    a = await _account(account_id)
    u = body.model_dump(exclude_unset=True)
    _validate_account(u)
    if a.get("connected"):                                                                      # these come from the provider
        for k in ("provider", "key_hint", *(("currency",) if a.get("live") else ())):
            u.pop(k, None)
    cur = u.get("currency") or a.get("currency") or "INR"
    if "fx_rate" in u or cur != a.get("currency"):
        typed = u.get("fx_rate") or 0
        if typed and typed != a.get("fx_rate"):                                                 # somebody's own rate counts for every line
            u["fx_auto"] = False
            await db.api_credit_txns.update_many({"account_id": account_id, "source": {"$in": list(llm.AUTO)}}, {"$set": {"fx": typed}})
        elif not typed:
            rates = await llm.fx_rates()
            u["fx_auto"], u["fx_rate"] = cur in rates and cur != "INR", rates.get(cur, 0.0 if cur == "credits" else 1.0)
            if cur == "credits":
                u["fx_rate"] = a.get("fx_rate") or 0.0
    u["updated_at"] = _now()
    await db.api_accounts.update_one({"id": account_id}, {"$set": u})
    await log_activity(user, "api_account_updated", "api_account", account_id, u.get("name", a["name"]))
    return _public(await _account(account_id))


async def _insert_txn(user, acct, t: dict, post_to_ledger=False):
    from locations_util import with_client
    t = await with_client(t)
    if t["kind"] not in KINDS:
        raise HTTPException(status_code=400, detail=f"Kind must be one of {', '.join(KINDS)}")
    if t["kind"] != "adjustment" and float(t["amount"]) <= 0:
        raise HTTPException(status_code=400, detail="Amount must be more than zero")
    doc = {"id": str(uuid.uuid4()), "account_id": acct["id"], "kind": t["kind"], "date": t.get("date") or ist_today().isoformat(),
           "amount": round(float(t["amount"]), 4), "units": t.get("units"), "unit_label": t.get("unit_label") or "",
           "client_id": t.get("client_id") or None, "project_id": t.get("project_id") or None, "agent_id": t.get("agent_id") or None,
           "own": bool(t.get("own")) and not t.get("client_id"), "note": t.get("note") or "", "ledger_tx_id": None, "created_by": user["id"], "created_at": _now()}
    if post_to_ledger and t["kind"] == "topup":
        tx = {"id": str(uuid.uuid4()), "type": "expense", "date": doc["date"], "amount": round(doc["amount"] * llm.fx_of(acct), 2),
              "category": "ai", "description": f"API credits top-up — {acct['name']} ({doc['amount']:g} {acct.get('currency', 'INR')})",
              "client_id": doc["client_id"], "project_id": doc["project_id"], "invoice_ref": "", "payment_method": "credit_card",
              "campaign_id": None, "ai_tool": PROVIDERS.get(acct.get("provider"), "Other AI"), "source": "api_credits", "currency": "INR",
              "created_by": user["id"], "created_at": _now()}
        await db.transactions.insert_one(dict(tx))
        doc["ledger_tx_id"] = tx["id"]
    await db.api_credit_txns.insert_one(dict(doc))
    doc.pop("_id", None)
    return doc


@router.post("/finance/api-credits/txns")
async def create_txn(body: TxnIn, user: dict = Depends(get_current_user)):
    _need(user)
    acct = await _account(body.account_id)
    if body.date:
        _day(body.date)
    doc = await _insert_txn(user, acct, body.model_dump(), body.post_to_ledger)
    await log_activity(user, f"api_credit_{doc['kind']}", "api_account", acct["id"],
                       f"{acct['name']} · {doc['kind']} {doc['amount']:g} {acct.get('currency', '')}" + (" (+ledger)" if doc["ledger_tx_id"] else ""))
    return doc


def _day(text: str) -> None:
    try:
        date.fromisoformat(text)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Bad date '{text}' — use YYYY-MM-DD")


@router.post("/finance/api-credits/txns/bulk")
async def bulk_txns(body: BulkIn, user: dict = Depends(get_current_user)):
    """Import usage lines (e.g. pasted from a provider's CSV export)."""
    _need(user)
    acct = await _account(body.account_id)
    if not body.rows:
        raise HTTPException(status_code=400, detail="Nothing to import")
    if len(body.rows) > 1000:
        raise HTTPException(status_code=400, detail="Import at most 1,000 lines at a time")
    for r in body.rows:
        _day(r.date)
    out = [await _insert_txn(user, acct, {**r.model_dump(), "kind": body.kind, "unit_label": body.unit_label}) for r in body.rows]
    await log_activity(user, "api_credit_import", "api_account", acct["id"], f"{acct['name']} · {len(out)} {body.kind} lines")
    return {"imported": len(out), "total": round(sum(x["amount"] for x in out), 2)}


# ───────────────────────── who has to know ─────────────────────────
def money(a: dict, amount: float) -> str:
    cur = a.get("currency") or "INR"
    return f"{amount:,.0f} credits" if cur == "credits" else f"{ {'USD': '$', 'INR': '₹', 'EUR': '€', 'GBP': '£'}.get(cur, cur + ' ')}{amount:,.2f}"


def _broken(a: dict) -> bool:
    """A connection that hasn't worked for half a day: a hiccup at the provider is nobody's business."""
    ok = a.get("read_at")
    return bool(a["connected"] and a["read_error"]) and (not ok or datetime.now(timezone.utc) - datetime.fromisoformat(ok) > timedelta(hours=12))


async def warnings() -> List[dict]:
    """What somebody has to look at now. key: once told, not told again until it was fine in between."""
    out = []
    accounts = await views({"status": "active"})
    for a in accounts:
        if a["low_balance"]:
            run = f", about {a['runway_days']:g} days at this pace" if a["runway_days"] is not None else ""
            out.append({"key": f"low:{a['id']}", "title": f"Low API credit: {a['name']}", "sub": f"{money(a, a['balance'])} left{run}", "account": a["id"]})
        elif a["over_budget"]:
            out.append({"key": f"budget:{a['id']}:{ist_today().isoformat()[:7]}", "title": f"API spend heading over budget: {a['name']}", "sub": f"{a['budget_used_pct']}% of the monthly budget is used", "account": a["id"]})
        if _broken(a):
            out.append({"key": f"broken:{a['id']}", "title": f"{a['name']} can't be read any more", "sub": a["read_error"], "account": a["id"]})
    if await db.ai_client_limits.find_one({}, {"_id": 1}):
        d = await client_use()
        for c in d["clients"]:
            if c["limit_state"]:
                over = c["limit_state"] == "over"
                out.append({"key": f"limit:{c['client_id']}:{d['month']}:{c['limit_state']}", "title": f"{c['name']} {'is over its' if over else 'is close to its'} AI limit",
                            "sub": f"₹{c['inr']:,.0f} of ₹{c['limit']:,.0f} this month ({c['limit_pct']}%)", "client": c["client_id"]})
    return out


async def api_credit_alerts():
    """Used by the notifications bell (admin/finance)."""
    if not await db.api_accounts.find_one({"status": "active"}, {"_id": 1}):
        return []
    today = ist_today().isoformat()
    return [{"kind": "api_credit", "title": w["title"], "sub": w["sub"], "link": "/finance/api-credits" + (f"?client={w['client']}" if w.get("client") else f"?account={w['account']}"), "date": today} for w in await warnings()]


async def tell() -> int:
    """A phone alert for each new warning. The bell shows them as long as they last, so nothing else is kept there."""
    from messaging import push_to, users_with
    now = {w["key"]: w for w in await warnings()}
    d = await db.settings.find_one({"id": "ai_credit_alerts"}, {"_id": 0, "told": 1}) or {}
    told = set(d.get("told") or [])
    new = [w for k, w in now.items() if k not in told]
    if set(now) != told:
        await db.settings.update_one({"id": "ai_credit_alerts"}, {"$set": {"told": sorted(now)}}, upsert=True)
    people = await users_with("finance.api_credits") if new else []
    for w in new:
        await push_to(people, w["title"], w["sub"], "/finance/api-credits", tag=w["key"][:60], kind="money")
    return len(new)
