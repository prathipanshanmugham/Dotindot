"""v4.11 What the app's own AI use costs, and which client it was for.

Every answer of an AI comes with the tokens it took. They are added up for each day, provider, model, purpose and client (ai_usage_days) and priced
with the models' list prices. llm_accounts.py turns them into the usage lines of Finance → API Credits.
Nothing here may get in the way of an answer: whatever goes wrong with the counting is written to the log, and the answer goes out.

Days are the providers' days (UTC): that is how they bill.
"""
import hashlib
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from pymongo.errors import DuplicateKeyError

from clock import utc_today
from database import db, ensure_index

log = logging.getLogger(__name__)

# what the app asks an AI for. A client's own use is that client's; the rest is our own.
PURPOSES = {
    "client_login": "Assistant in the client login", "whatsapp": "WhatsApp assistant", "voice": "Voice messages on WhatsApp", "translation": "Translations for our team",
    "website": "Chat on our website", "new_people": "New people on WhatsApp", "receipts": "Reading receipts", "forms": "Welcome form in Tamil", "try": "Our team trying the assistant",
    "test": "Testing the connection", "other": "Other",
}

# US dollars for a million tokens: read by the model, written by it, read from its cache, put into its cache (platform.claude.com/docs/en/about-claude/pricing, 27 Dec 2026).
# Only what a fresh install needs before the first look at the public price list (llm_accounts.refresh_prices), which knows every model.
BUILT_IN = {
    "claude-fable-5-2": (8, 40, 0.20, 10), "claude-opus-5-6": (4, 20, 0.20, 5), "claude-sonnet-5-6": (2, 10, 0.10, 2.50), "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-5-5": (4, 20, 0.20, 5), "claude-sonnet-5-5": (2, 10, 0.10, 2.50), "claude-opus-5": (5, 25, 0.50, 6.25), "claude-sonnet-5": (2, 10, 0.20, 2.50),
    "claude-opus-4-8": (5, 25, 0.50, 6.25), "claude-sonnet-4-6": (3, 15, 0.30, 3.75), "claude-haiku-4-5": (1, 5, 0.10, 1.25),
}
PRICE_KEYS = ("in", "out", "read", "write")

Used = Tuple[str, Optional[str]]          # (purpose, client id or None for ourselves)


def utc_day() -> str:
    return utc_today().isoformat()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p or "") for p in parts).encode()).hexdigest()[:24]


def norm(model: Any) -> str:
    """One name for a model, however it is written: anthropic/claude-sonnet-5.6, claude-sonnet-5-6-20261101 and models/claude-sonnet-5-6 are the same."""
    m = str(model or "").lower().strip().split("/")[-1].split(":")[0].replace(".", "-").replace(" ", "-")
    m = re.sub(r"[-@](20\d{6}|20\d\d-\d\d-\d\d)$", "", m)
    return re.sub(r"-(latest|default)$", "", m)


def _n(v: Any) -> int:
    return max(0, int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def tokens_of(provider: str, answer: dict) -> Dict[str, Any]:
    """The tokens of an answer in one shape: inp (read at the full price), read and write (its cache), out. cost: what the provider says it charged, in US dollars."""
    if provider == "google":
        u = answer.get("usageMetadata") or {}
        read = _n(u.get("cachedContentTokenCount"))
        return {"inp": max(0, _n(u.get("promptTokenCount")) - read) + _n(u.get("toolUsePromptTokenCount")), "read": read, "write": 0,
                "out": _n(u.get("candidatesTokenCount")) + _n(u.get("thoughtsTokenCount")), "cost": None}
    u = answer.get("usage")
    u = u if isinstance(u, dict) else {}
    if provider == "anthropic":
        return {"inp": _n(u.get("input_tokens")), "read": _n(u.get("cache_read_input_tokens")), "write": _n(u.get("cache_creation_input_tokens")), "out": _n(u.get("output_tokens")), "cost": None}
    # OpenAI, and everything that answers the way it does. The cached tokens are part of the prompt's.
    more = u.get("prompt_tokens_details") or u.get("input_tokens_details") or {}
    read, write = _n(more.get("cached_tokens")), _n(more.get("cache_write_tokens"))
    cost = u.get("cost")
    return {"inp": max(0, _n(u.get("prompt_tokens") or u.get("input_tokens")) - read - write), "read": read, "write": write, "out": _n(u.get("completion_tokens") or u.get("output_tokens")),
            "cost": float(cost) if provider == "openrouter" and isinstance(cost, (int, float)) and not isinstance(cost, bool) else None}


# ───────────────────────── prices ─────────────────────────
async def prices() -> dict:
    d = await db.settings.find_one({"id": "ai_prices"}, {"_id": 0}) or {}
    return {"own": d.get("own") or {}, "list": d.get("list") or {}, "at": d.get("at"), "error": d.get("error") or ""}


def price_of(book: dict, model: str) -> Optional[dict]:
    """{in, out, read, write, from} in US dollars for a million tokens. What somebody typed in counts before the public list."""
    m = norm(model)
    for where in ("own", "list"):
        p = (book.get(where) or {}).get(m)
        if p:
            return {**{k: float(p.get(k) or 0) for k in PRICE_KEYS}, "from": where}
    return {**dict(zip(PRICE_KEYS, map(float, BUILT_IN[m]))), "from": "built-in"} if m in BUILT_IN else None


def cost_of(t: dict, p: dict) -> float:
    return (t["inp"] * p["in"] + t["out"] * p["out"] + t["read"] * p["read"] + t["write"] * p["write"]) / 1_000_000


# ───────────────────────── counting ─────────────────────────
async def note(provider: str, model: str, answer: Any, used: Optional[Used], key: str = "", base: str = "") -> None:
    """Add one answer of an AI to its day. key: the last characters of the key that was used; base: where a custom provider answers."""
    try:
        t = tokens_of(provider, answer if isinstance(answer, dict) else {})
        if not any(t[k] for k in ("inp", "out", "read", "write")) and not t["cost"]:
            return                                             # the provider doesn't say
        purpose, client = used or ("other", None)
        day, m = utc_day(), norm(model)
        cost, priced = t["cost"], True
        if cost is None:
            p = price_of(await prices(), m)
            cost, priced = (cost_of(t, p), True) if p else (0.0, False)
        row = {"day": day, "provider": provider, "base": base if provider == "custom" else "", "key": key[-4:], "model": m, "purpose": purpose if purpose in PURPOSES else "other", "client_id": client or None}
        rid = digest(*row.values())
        for turn in range(2):
            try:
                await db.ai_usage_days.update_one({"id": rid}, {
                    "$setOnInsert": row, "$set": {"dirty": True, "at": now_iso()},
                    "$inc": {"calls": 1, "unpriced": 0 if priced else 1, "cost": cost, "inp": t["inp"], "out": t["out"], "read": t["read"], "write": t["write"]}}, upsert=True)
                break
            except DuplicateKeyError:                          # two answers opened the same day in the same moment
                if turn:
                    raise
    except Exception:  # noqa: BLE001 — the answer matters more than the count
        log.exception("An AI answer wasn't counted")


async def reprice(model: str, since: Optional[str] = None) -> int:
    """A price for this model is known now: the days that waited for one get their cost. Days that had a price keep it, except from `since` on, when somebody
    typed in a better one. (OpenRouter says itself what an answer cost.)"""
    p = price_of(await prices(), model)
    if not p:
        return 0
    n = 0
    q = {"$or": [{"unpriced": {"$gt": 0}}, {"day": {"$gte": since}}]} if since else {"unpriced": {"$gt": 0}}
    async for r in db.ai_usage_days.find({"model": norm(model), "provider": {"$ne": "openrouter"}, **q}, {"_id": 0}):
        await db.ai_usage_days.update_one({"id": r["id"]}, {"$set": {"cost": cost_of(r, p), "unpriced": 0, "dirty": True}})
        n += 1
    return n


async def ensure_indexes() -> None:
    await ensure_index("ai_usage_days", "id", unique=True)
    await ensure_index("ai_usage_days", "dirty")
    await ensure_index("ai_usage_days", [("account_id", 1), ("day", 1)])
