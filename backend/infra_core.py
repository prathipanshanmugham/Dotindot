"""v4.6 Domains & hosting — the engine behind routes_infra: who sees what, running the checks, provider sync, server
reports, history, alerts and the jobs that keep it all going.

Collections
  infra_items     one row per domain / website, hosting plan, server or other renewing service. Facts from a provider account or
                  the registry land in their own fields (registry, dns, site, deep, provider_info, usage, report, backup), so they
                  never overwrite what a person typed (`own` lists the synced fields a person has taken over).
  infra_points    every reading: {item_id, kind: web | srv, at, …}. Kept 8 days (servers from a provider: the same).
  infra_days      one row per item, kind and India day with the day's totals. Kept 400 days; the charts and uptime use these.
  infra_alerts    one live alert per item and key. status: open | ack (someone is on it) | resolved. `sticky` ones (nameservers
                  changed…) wait for a person; the rest close by themselves when the problem is gone.
  infra_log       what happened to an item: down and up again, renewed, addresses changed.
  infra_accounts  provider accounts; the token is encrypted and never sent back.
  infra_hooks     addresses that get every alert as signed JSON (n8n, an AI agent, Slack through n8n).
  infra_keys      hashes of server-agent keys, one-time install codes and backup addresses.
"""
import asyncio
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

import infra_checks as probes
import infra_providers as providers
import infra_rules as rules
from auth import decrypt_secret
from database import db, ensure_index
from infra_checks import IST, today_ist, utc_now
from permissions import branch_scope, has_permission, scoped_client_ids

logger = logging.getLogger(__name__)

POINT_DAYS, DAY_DAYS, LOG_DAYS = 8, 400, 730
FX = {"INR": 1.0, "USD": 88.0, "EUR": 102.0, "GBP": 118.0, "AED": 24.0, "SGD": 68.0}       # only for adding up; every row keeps its own currency
STARTED = utc_now()
LOCKS: Dict[str, asyncio.Lock] = {}
_BACKGROUND: set = set()
SYNCED = ("renews_on", "bills_on", "auto_renew", "cost", "currency", "cycle_months", "plan", "registered_on", "hostname", "ip", "ipv6", "os", "location", "cpus", "ram_mb",
          "disk_mb", "traffic_mb", "state", "php", "sites", "rolling")
FACTS = ("renews_on", "bills_on", "auto_renew", "state", "sites", "registered_on")          # the provider always knows these better


def now_iso() -> str:
    return utc_now().isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def later(coro) -> asyncio.Task:
    t = asyncio.create_task(coro)
    _BACKGROUND.add(t)
    t.add_done_callback(_BACKGROUND.discard)
    return t


def busy(since: Optional[str], minutes: float = 3) -> bool:
    """Something was started and isn't finished. After a restart the mark may stay behind, so it stops counting by itself."""
    return bool(since) and since > (utc_now() - timedelta(minutes=minutes)).isoformat()


def lock(key: str) -> asyncio.Lock:
    return LOCKS.setdefault(key, asyncio.Lock())


def pct(ok: float, n: float) -> float:
    """Uptime in percent; 100 only when nothing was missed."""
    return 100.0 if ok >= n else min(99.99, round(100 * ok / n, 2))


def h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def inr(v: Any, cur: Optional[str]) -> float:
    return float(v or 0) * FX.get(cur or "INR", 1.0)


def yearly(i: dict) -> float:
    """What the item costs in a year, in rupees."""
    m = i.get("cycle_months") or 12
    return inr(i.get("cost"), i.get("currency")) * 12 / m


async def settings() -> Dict[str, Any]:
    d = await db.settings.find_one({"id": "infra"}, {"_id": 0}) or {}
    return {**rules.DEFAULTS, **{k: v for k, v in d.items() if k in rules.DEFAULTS and v is not None}, "base": d.get("base") or "", "hidden": d.get("hidden") or []}


async def remember_base(base: str) -> None:
    """Alerts go out from background jobs, so keep the address people use dotindot at."""
    if base and (await settings())["base"] != base:
        await db.settings.update_one({"id": "infra"}, {"$set": {"id": "infra", "base": base}}, upsert=True)


# ───────────────────────── who sees what ─────────────────────────
async def scope_q(user: dict) -> dict:
    """People limited to locations see their clients' items, their locations' own ones, and any they look after."""
    branches = branch_scope(user)
    if branches is None:
        return {}
    cids = await scoped_client_ids(user) or []
    return {"$or": [{"client_id": {"$in": cids}}, {"client_id": {"$in": [None, ""]}, "branch_id": {"$in": branches}}, {"responsible_id": user["id"]}]}


async def can_see(user: dict, i: dict) -> bool:
    branches = branch_scope(user)
    if branches is None or i.get("responsible_id") == user["id"]:
        return True
    if i.get("client_id"):
        return i["client_id"] in (await scoped_client_ids(user) or [])
    return bool(i.get("branch_id")) and i["branch_id"] in branches


async def decorate(items: List[dict]) -> List[dict]:
    """Names for ids, and what we know about the linked login (never the login itself)."""
    ids = lambda k: list({i[k] for i in items if i.get(k)})                                                              # noqa: E731
    clients = {c["id"]: c for c in await db.clients.find({"id": {"$in": ids("client_id")}}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1}).to_list(20000)}
    users = {u["id"]: u["name"] for u in await db.users.find({"id": {"$in": ids("responsible_id")}}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    logins = {p["id"]: p for p in await db.password_entries.find({"id": {"$in": ids("password_id")}}, {"_id": 0, "id": 1, "name": 1, "twofa_enabled": 1}).to_list(20000)}
    branches = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    hosts = {x["id"]: x["name"] for x in await db.infra_items.find({"id": {"$in": ids("runs_on")}}, {"_id": 0, "id": 1, "name": 1}).to_list(1000)}
    accounts = {a["id"]: a["name"] for a in await db.infra_accounts.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(200)}
    for i in items:
        c = clients.get(i.get("client_id")) or {}
        i["client_name"] = c.get("name") or ""
        i["location_id"] = (c.get("branch_id") if i.get("client_id") else i.get("branch_id")) or None
        i["branch_name"] = branches.get(i["location_id"]) or ""
        i["responsible_name"] = users.get(i.get("responsible_id")) or ""
        i["account_name"] = accounts.get(i.get("account_id")) or ""
        i["runs_on_name"] = hosts.get(i.get("runs_on")) or ""
        p = logins.get(i.get("password_id"))
        i["login"] = {"id": p["id"], "name": p["name"], "twofa": bool(p.get("twofa_enabled"))} if p else None
    return items


async def load(iid: str) -> Optional[dict]:
    return await db.infra_items.find_one({"id": iid}, {"_id": 0})


async def log(iid: str, text: str, kind: str = "note", by: str = "") -> None:
    await db.infra_log.insert_one({"id": new_id(), "item_id": iid, "at": now_iso(), "kind": kind, "text": text[:300], "by": by})


# ───────────────────────── telling people ─────────────────────────
def quiet_now(s: dict, now: datetime) -> bool:
    if not s.get("quiet"):
        return False
    hour, a, b = now.astimezone(IST).hour, int(s["quiet_from"]), int(s["quiet_to"])
    return (hour >= a or hour < b) if a > b else a <= hour < b


async def recipients(i: Optional[dict], level: str) -> List[str]:
    """The person responsible, and for warnings and worse everyone who manages it there. Notes go to one person if one is named."""
    out: List[str] = []
    if i and i.get("responsible_id"):
        u = await db.users.find_one({"id": i["responsible_id"], "is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0})
        if u and has_permission(u, "infra"):
            out.append(u["id"])
    if out and level == "info":
        return out
    async for u in db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0}):
        if has_permission(u, "infra.manage") and (await can_see(u, i) if i else branch_scope(u) is None):
            out.append(u["id"])
    return list(dict.fromkeys(out))


def topic_of(a: dict) -> str:
    return f"infra-{a.get('item_id') or a.get('account_id')}-{a['key']}"


async def clear_bell(*alerts: dict) -> None:
    """The problem is gone, or somebody has it in hand: take it out of everyone's bell."""
    if alerts:
        await db.inbox.update_many({"topic": {"$in": [topic_of(a) for a in alerts]}, "read": False}, {"$set": {"read": True}})


async def tell(a: dict, i: Optional[dict], event: str = "opened", s: Optional[dict] = None) -> None:
    """Bell, phone and (for the serious ones) email, plus every webhook. event: opened | changed | resolved."""
    from messaging import get_settings, notify, send_email
    s = s or await settings()
    ids = await recipients(i, a["level"])
    link = f"/infra/{i['id']}" if i else "/infra?tab=connections"
    title, body = (a["title"], a["detail"]) if event != "resolved" else (a.get("ok_title") or f"Solved: {a['title']}", a.get("ok_detail") or "")
    await notify(ids, title, body, link, kind="infra", icon="infra_ok" if event == "resolved" else "infra", background=not probes.RIG, topic=topic_of(a),
                 urgent=a["level"] == "critical" and event != "resolved")
    if event != "resolved" and a["level"] == "critical" and s.get("email"):
        ms = await get_settings()
        if ms["email"]["enabled"] and ms["email"]["host"]:
            url = f"{s['base']}/app{link}" if s.get("base") else ""
            for u in await db.users.find({"id": {"$in": ids}}, {"_id": 0, "email": 1, "alert_prefs": 1}).to_list(50):
                if (u.get("alert_prefs") or {}).get("infra", True) and u.get("email"):
                    btn = f'<p style="margin-top:16px"><a href="{url}" style="color:#F26B21;font-weight:700">Open it in dotindot</a></p>' if url else ""
                    later(send_email(u["email"], title, title, f"<p>{html.escape(body)}</p>{btn}", f"{title}\n\n{body}\n{url}", kind="infra_alert", ref_id=a["id"], settings=ms))
    await fan_out(a, i, event, s)


# ───────────────────────── webhooks ─────────────────────────
def hook_payload(a: dict, i: Optional[dict], event: str, s: dict) -> dict:
    item = None
    if i:
        item = {k: i.get(k) for k in ("id", "kind", "name", "provider_name", "client_name", "renews_on", "ip", "responsible_name")}
        item["api"] = f"/api/infra/items/{i['id']}"
    return {"event": f"alert.{event}", "id": new_id(), "at": now_iso(),
            "alert": {k: a.get(k) for k in ("id", "key", "level", "title", "detail", "status", "opened_at", "resolved_at")}, "item": item,
            "open_in_dotindot": f"{s['base']}/app/infra/{i['id']}" if s.get("base") and i else None}


async def post_hook(hook: dict, payload: dict) -> dict:
    """One signed POST to a public https address. The name is resolved once and the call goes to exactly that address."""
    import httpx
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    stamp = str(int(utc_now().timestamp()))
    sig = hmac.new(decrypt_secret(hook["secret_enc"]).encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "User-Agent": "dotindot-alerts/1.0", "X-Dotindot-Event": payload["event"], "X-Dotindot-Timestamp": stamp,
               "X-Dotindot-Signature": f"sha256={sig}"}
    u = urlsplit(hook["url"])
    status, err = 0, ""
    for turn in range(3):
        if turn:
            await asyncio.sleep(0.2 if probes.RIG else 5 * turn)
        try:
            if probes.RIG and u.hostname in ("127.0.0.1", "localhost"):
                target, ext = hook["url"], {}
            else:
                if u.scheme != "https":
                    raise probes.Blocked("The address must start with https://")
                ip, port = await probes.resolve(u.hostname or "", u.port or 443)
                host = f"[{ip}]" if ":" in ip else ip
                target = f"https://{host}:{port}{u.path or '/'}{'?' + u.query if u.query else ''}"
                headers["Host"], ext = u.netloc.split("@")[-1], {"sni_hostname": u.hostname}
            async with httpx.AsyncClient(timeout=12, follow_redirects=False) as cx:
                r = await cx.post(target, content=body, headers=headers, extensions=ext)
            status, err = r.status_code, "" if r.status_code < 300 else f"It answered with {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        except Exception as e:  # noqa: BLE001 — the reason is shown next to the webhook
            status, err = 0, probes.explain(e) if isinstance(e, (probes.Blocked, OSError, asyncio.TimeoutError)) else "It can't be reached"
            if isinstance(e, probes.Blocked):
                break
    ok = not err
    await db.infra_hooks.update_one({"id": hook["id"]}, {"$set": {"last_at": now_iso(), "last_status": status, "last_error": err}, "$inc": {"sent": 1 if ok else 0, "failed": 0 if ok else 1}})
    return {"ok": ok, "status": status, "error": err}


async def fan_out(a: dict, i: Optional[dict], event: str, s: dict) -> None:
    async for hook in db.infra_hooks.find({"active": True}, {"_id": 0}):
        if hook.get("events") == "critical" and a["level"] != "critical":
            continue
        if i and not i.get("responsible_name") and i.get("responsible_id"):
            i = (await decorate([dict(i)]))[0]
        later(post_hook(hook, hook_payload(a, i, event, s)))


# ───────────────────────── alerts ─────────────────────────
OK_WORDS = {"down": "{n} is back up", "silent": "{n} is reporting again", "state": "{n} is running again", "services": "Everything on {n} is running again",
            "backup": "{n} is backed up again", "ssl": "The SSL certificate of {n} is fine again", "sync": "{n} syncs again"}


async def sync_alerts(i: dict, now: Optional[datetime] = None, s: Optional[dict] = None) -> List[dict]:
    """Bring the item's alerts in line with what's true now; tell people about new, worse and solved ones. Returns the live ones."""
    now, s = now or utc_now(), s or await settings()
    async with lock(f"alerts-{i['id']}"):
        conds = {c["key"]: c for c in rules.conditions(i, now, s)}
        live = {a["key"]: a for a in await db.infra_alerts.find({"item_id": i["id"], "status": {"$in": ["open", "ack"]}}, {"_id": 0}).to_list(100)}
        out, quiet, at = [], quiet_now(s, now), now.isoformat()
        for key, c in conds.items():
            a = live.pop(key, None)
            if not a:
                a = {"id": new_id(), "item_id": i["id"], "item_name": i["name"], "item_kind": i["kind"], **c, "status": "open", "opened_at": at, "updated_at": at, "told_at": None,
                     "snoozed_until": None, "sticky": False, "live": True}
                await db.infra_alerts.insert_one(dict(a))
                await log(i["id"], c["title"], {"critical": "alert", "warning": "warn"}.get(c["level"], "note"))
                fresh = "opened"
            else:
                worse = rules.LEVELS[c["level"]] > rules.LEVELS[a["level"]]
                moved = c["stage"] != a.get("stage")
                sets = {**c, "item_name": i["name"], "updated_at": at}
                fresh = ""
                if (moved or worse) and (a["status"] == "open" or worse) and not (a.get("snoozed_until") and a["snoozed_until"] > at and not worse):
                    fresh = "changed"
                    sets.update(status="open", told_at=None, snoozed_until=None)
                if any(a.get(k) != v for k, v in sets.items() if k != "updated_at"):
                    await db.infra_alerts.update_one({"id": a["id"]}, {"$set": sets})
                a.update(sets)
            if fresh and (c["level"] == "critical" or not quiet):
                await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"told_at": at}})
                a["told_at"] = at
                await tell(a, i, fresh, s)
            out.append(a)
        for key, a in live.items():
            if a.get("sticky"):
                out.append(a)
                continue
            site = i.get("site") or {}
            off = i.get("status") != "active" or (key in ("down", "ssl") and not site.get("watch")) or (key == "silent" and not i.get("agent_on")) or \
                (key == "backup" and not (i.get("backup") or {}).get("every_hours"))
            words = None if off else OK_WORDS.get(key)            # nobody watches it any more: close it without saying it's fixed
            a.update(status="resolved", resolved_at=at, ok_title=words.format(n=i["name"]) if words else None, ok_detail=duration_words(a["opened_at"], now))
            await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"status": "resolved", "resolved_at": at, "live": False}})
            if words:
                await log(i["id"], f"{a['ok_title']}. {a['ok_detail']}".strip(), "ok")
            if words and a.get("told_at"):
                await tell(a, i, "resolved", s)
            else:
                await clear_bell(a)
    return out


def duration_words(since: str, now: datetime) -> str:
    m = int((now - datetime.fromisoformat(since)).total_seconds() / 60)
    return f"It took {rules.many(max(1, m), 'minute') if m < 120 else rules.many(m // 60, 'hour') if m < 2880 else rules.many(m // 1440, 'day')}."


async def raise_event(i: dict, key: str, level: str, title: str, detail: str) -> None:
    """Something happened that a person should look at (nameservers changed). It stays until someone says it's fine."""
    at, s = now_iso(), await settings()
    a = await db.infra_alerts.find_one({"item_id": i["id"], "key": key, "status": {"$in": ["open", "ack"]}}, {"_id": 0})
    if a:
        await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"detail": detail[:300], "updated_at": at}})
        return
    a = {"id": new_id(), "item_id": i["id"], "item_name": i["name"], "item_kind": i["kind"], "key": key, "level": level, "stage": key, "title": title[:140], "detail": detail[:300],
         "status": "open", "opened_at": at, "updated_at": at, "told_at": at, "snoozed_until": None, "sticky": True, "live": True}
    await db.infra_alerts.insert_one(dict(a))
    await log(i["id"], f"{title}. {detail}", "alert" if level == "critical" else "warn")
    await tell(a, i, "opened", s)


async def account_alert(acc: dict, key: str, title: str = "", detail: str = "", ok_title: str = "") -> None:
    """A provider account that stopped syncing (`sync`) or whose token ends soon (`token`). No title: the problem is gone."""
    at, s = now_iso(), await settings()
    a = await db.infra_alerts.find_one({"account_id": acc["id"], "key": key, "status": {"$in": ["open", "ack"]}}, {"_id": 0})
    if title and not a:
        a = {"id": new_id(), "item_id": None, "account_id": acc["id"], "item_name": acc["name"], "item_kind": "account", "key": key, "level": "warning", "stage": key, "title": title[:140],
             "detail": detail[:300], "status": "open", "opened_at": at, "updated_at": at, "told_at": at, "snoozed_until": None, "sticky": False, "live": True}
        await db.infra_alerts.insert_one(dict(a))
        await tell(a, None, "opened", s)
    elif title:
        await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"title": title[:140], "detail": detail[:300], "updated_at": at}})
    elif a:
        await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"status": "resolved", "resolved_at": at, "live": False}})
        if ok_title:
            a.update(ok_title=ok_title, ok_detail="")
            await tell(a, None, "resolved", s)
        else:
            await clear_bell(a)


async def refresh(iid: str, now: Optional[datetime] = None, s: Optional[dict] = None) -> Optional[dict]:
    """Score the item again and bring its alerts up to date. Call after anything about it changes."""
    i = await load(iid)
    if not i:
        return None
    now, s = now or utc_now(), s or await settings()
    await decorate([i])
    sc = rules.score(rules.checks(i, now, s))
    alerts = await sync_alerts(i, now, s)
    level = rules.item_state(i, [a for a in alerts if not (a.get("snoozed_until") and a["snoozed_until"] > now.isoformat())])
    if i.get("score") != sc or i.get("level") != level:
        await db.infra_items.update_one({"id": iid}, {"$set": {"score": sc, "level": level}})
    i.update(score=sc, level=level)
    return i


async def tell_waiting(now: datetime, s: dict) -> None:
    """Alerts held back overnight, and snoozes that have ended."""
    at = now.isoformat()
    await db.infra_alerts.update_many({"status": "open", "snoozed_until": {"$ne": None, "$lte": at}}, {"$set": {"snoozed_until": None, "told_at": None}})
    if quiet_now(s, now):
        q = {"status": "open", "told_at": None, "snoozed_until": None, "level": "critical"}
    else:
        q = {"status": "open", "told_at": None, "snoozed_until": None}
    for a in await db.infra_alerts.find(q, {"_id": 0}).to_list(200):
        i = await load(a["item_id"]) if a.get("item_id") else None
        await db.infra_alerts.update_one({"id": a["id"]}, {"$set": {"told_at": at}})
        await tell(a, i, "opened", s)


# ───────────────────────── readings ─────────────────────────
async def add_point(iid: str, kind: str, at: str, vals: dict) -> bool:
    """Store a reading once and add it to its day."""
    if await db.infra_points.find_one({"item_id": iid, "kind": kind, "at": at}, {"_id": 1}):
        return False
    await db.infra_points.insert_one({"item_id": iid, "kind": kind, "at": at, **vals})
    day = datetime.fromisoformat(at).astimezone(IST).date().isoformat()
    inc: Dict[str, float] = {"n": 1}
    mx: Dict[str, float] = {}
    if kind == "web":
        inc["ok"] = 1 if vals.get("ok") else 0
        if vals.get("ok") and vals.get("ms") is not None:
            inc.update(ms=vals["ms"], ms_n=1)
            mx["ms_max"] = vals["ms"]
    else:
        for k in ("cpu", "ram", "disk"):
            if vals.get(k) is not None:
                inc[k], inc[f"{k}_n"], mx[f"{k}_max"] = vals[k], 1, vals[k]
    await db.infra_days.update_one({"item_id": iid, "kind": kind, "day": day}, {"$inc": inc, **({"$max": mx} if mx else {})}, upsert=True)
    return True


async def uptimes(ids: Iterable[str], days: int = 30) -> Dict[str, dict]:
    since = (today_ist() - timedelta(days=days - 1)).isoformat()
    out: Dict[str, dict] = {}
    async for d in db.infra_days.find({"item_id": {"$in": list(ids)}, "kind": "web", "day": {"$gte": since}}, {"_id": 0}):
        o = out.setdefault(d["item_id"], {"n": 0, "ok": 0})
        o["n"] += d.get("n") or 0
        o["ok"] += d.get("ok") or 0
    return {k: {"uptime": pct(v["ok"], v["n"]), "checks": v["n"]} for k, v in out.items() if v["n"]}


# ───────────────────────── outside checks ─────────────────────────
async def note_probe(i: dict, res: dict, now: datetime, again: bool = False) -> dict:
    """Take one website check into the item. Two misses in a row (about a minute apart) mean it's down. again: the second look."""
    site, at = dict(i.get("site") or {}), now.isoformat()
    ok = res["ok"]
    site.update(checked_at=at, status=res["status"], ms=res["ms"], final_url=res["final_url"], error=res["error"])
    if res["status"]:
        site.update(cert=res["cert"], cert_ok=res["cert_ok"], cert_error=res["cert_error"], tls=res["tls"])
    if ok:
        if site.get("state") != "up":
            site.update(state="up", since=at)
        site.update(fails=0, first_fail=None)
    else:
        site["fails"] = int(site.get("fails") or 0) + 1
        site["first_fail"] = site.get("first_fail") or at
        if site["fails"] >= 2 and site.get("state") != "down":
            site.update(state="down", since=site["first_fail"])
    await db.infra_items.update_one({"id": i["id"]}, {"$set": {"site": site}})
    if ok or not again:                                          # a miss and its second look count once
        await add_point(i["id"], "web", at, {"ok": ok, "ms": res["ms"] if ok else None, "status": res["status"], "error": res["error"]})
    i["site"] = site
    return site


async def note_dns(i: dict, dns: dict) -> dict:
    """Keep the DNS answer, and notice when somebody moved the nameservers or the mail."""
    old, sets = i.get("dns") or {}, {}
    if dns.get("error") and old:
        await db.infra_items.update_one({"id": i["id"]}, {"$set": {"dns.checked_at": dns["at"]}})
        return {}
    if old.get("at") and not old.get("error"):
        if old.get("ns") and dns["ns"] and set(old["ns"]) != set(dns["ns"]):
            await raise_event(i, "ns_changed", "critical", f"The nameservers of {i['name']} changed", f"From {', '.join(old['ns'][:3])} to {', '.join(dns['ns'][:3])}. If this wasn't us, open the registrar's account now.")
        if old.get("mx") and set(old["mx"]) != set(dns["mx"]):
            await raise_event(i, "mx_changed", "warning", f"Mail for {i['name']} goes somewhere else now", f"From {', '.join(old['mx'][:3])} to {', '.join(dns['mx'][:3]) or 'nowhere'}. Check that email still arrives.")
        if old.get("a") and dns["a"] and not set(old["a"]) & set(dns["a"]) and max(len(old["a"]), len(dns["a"])) <= 2:      # big sites change theirs all day
            await log(i["id"], f"Address changed from {', '.join(old['a'][:3])} to {', '.join(dns['a'][:3])}", "change")
    sets["dns"] = dns
    await db.infra_items.update_one({"id": i["id"]}, {"$set": sets})
    i["dns"] = dns
    return dns


async def moved_renewal(i: dict, new: Optional[str], source: str, sets: dict) -> None:
    """A later date than we had means it was renewed: keep the story, and let Finance's subscription follow."""
    old = i.get("renews_on")
    if not new or new == old:
        return
    sets["renews_on"] = new
    if old and (date.fromisoformat(new) - date.fromisoformat(old)).days > 20:
        row = {"id": new_id(), "at": now_iso(), "by": source, "from": old, "to": new, "cost": i.get("cost"), "currency": i.get("currency") or "INR", "source": "auto"}
        await db.infra_items.update_one({"id": i["id"]}, {"$push": {"renewals": row}})
        await log(i["id"], f"Renewed until {rules.when(date.fromisoformat(new))} (seen at {source})", "renewed")
        if i.get("subscription_id"):
            await db.subscriptions.update_one({"id": i["subscription_id"]}, {"$set": {"next_renewal_date": new}})


async def note_registry(i: dict, reg: dict) -> dict:
    dns = i.get("dns") or {}
    if reg.get("found") is False and not dns.get("error") and (dns.get("ns") or dns.get("a")):
        reg = {"error": "it gave no details", "at": reg["at"]}               # it works in DNS, so it is registered
    if reg.get("error"):
        await db.infra_items.update_one({"id": i["id"]}, {"$set": {"registry.error": reg["error"], "registry.tried_at": reg["at"]}})
        return {}
    old, sets = i.get("registry") or {}, {"registry": {**reg, "error": "", "tried_at": reg["at"]}}
    if reg.get("found"):
        if old.get("locked") and reg.get("locked") is False:
            await raise_event(i, "lock_off", "critical", f"The transfer lock of {i['name']} was switched off", "Someone could move the domain away. If this wasn't us, switch it back on at the registrar.")
        if reg.get("expires_at") and not i.get("account_id"):              # a connected registrar account knows better
            await moved_renewal(i, datetime.fromisoformat(reg["expires_at"]).astimezone(IST).date().isoformat(), "the registry", sets)
        if reg.get("registrar") and not i.get("provider_name"):
            sets["provider_name"] = reg["registrar"]
        if reg.get("registered_at") and not i.get("registered_on"):
            sets["registered_on"] = reg["registered_at"][:10]
    await db.infra_items.update_one({"id": i["id"]}, {"$set": sets})
    i.update(sets)
    return reg


async def link_host(i: dict) -> None:
    """Which of our servers or hosting plans does this site sit on? By address, or because the server says it serves it."""
    if i.get("runs_on"):
        return
    ips = (i.get("dns") or {}).get("a") or []
    names = [i["name"], f"www.{i['name']}"]
    host = await db.infra_items.find_one({"kind": {"$in": ["server", "hosting"]}, "status": "active", "$or": [{"ip": {"$in": ips}}, {"report.sites": {"$in": names}}, {"sites": {"$in": names}}]},
                                         {"_id": 0, "id": 1}) if ips or names else None
    if host:
        await db.infra_items.update_one({"id": i["id"]}, {"$set": {"runs_on": host["id"]}})


def files_due(deep: Optional[dict], asked: bool, now: datetime) -> bool:
    """Look for open private files once a week (daily while some are open): asking for them too often looks like an attack."""
    at = rules._dt((deep or {}).get("files_at"))
    return asked or not at or bool(deep.get("exposed")) or now - at > timedelta(days=6, hours=12)


async def check_item(iid: str, full: bool = True, asked: bool = False) -> Optional[dict]:
    """Look at a domain or website from outside now. full: also DNS, the registry and the website's protections. asked: by a person."""
    i = await load(iid)
    if not i or i["kind"] != "domain":
        return await refresh(iid)
    async with lock(f"check-{iid}"):
        await db.infra_items.update_one({"id": iid}, {"$set": {"checking_since": now_iso()}})
        try:
            site = i.get("site") or {}
            url = site.get("url") if site.get("watch") else None
            jobs: Dict[str, Any] = {}
            if url:
                jobs["probe"] = probes.probe(url, site.get("keyword") or "")
            if full:
                jobs["dns"] = probes.dns_records(i["name"])
                if not i.get("subdomain"):
                    jobs["registry"] = probes.registry(i["name"])
                if url:
                    jobs["deep"] = probes.deep_site(url, files_due(i.get("deep"), asked, utc_now()))
            res = dict(zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)))
            good = {k: v for k, v in res.items() if not isinstance(v, BaseException)}
            for k, v in res.items():
                if isinstance(v, BaseException):
                    logger.warning(f"infra check {k} of {i['name']} failed: {type(v).__name__}: {v}")
            if "probe" in good:
                await note_probe(i, good["probe"], utc_now())
            if "dns" in good:
                await note_dns(i, good["dns"])
            if "registry" in good:
                await note_registry(i, good["registry"])
            if "deep" in good:
                d, was = good["deep"], i.get("deep") or {}
                if not d.get("files_at"):                        # not looked for this time: what we knew still counts
                    d.update(exposed=was.get("exposed") or [], files_at=was.get("files_at"))
                await db.infra_items.update_one({"id": iid}, {"$set": {"deep": d}})
            await link_host(i)
        finally:
            await db.infra_items.update_one({"id": iid}, {"$set": {"checking_since": None, **({"checked_at": now_iso()} if full else {})}})
    return await refresh(iid)


# ───────────────────────── the server agent's reports ─────────────────────────
def _num(v: Any, lo: float, hi: float) -> Optional[float]:
    return round(float(v), 1) if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else None


def _int(v: Any, lo: float, hi: float) -> Optional[int]:
    n = _num(v, lo, hi)
    return int(n) if n is not None else None


def _bool(v: Any) -> Optional[bool]:
    return v if isinstance(v, bool) else None


def _text(v: Any, n: int = 80) -> str:
    return re.sub(r"[\x00-\x1f<>]", "", str(v or ""))[:n]


def clean_report(d: dict) -> dict:
    """Only what we expect, in the sizes we expect."""
    disks = [{"m": _text(x.get("m"), 60), "t": _int(x.get("t"), 1, 1e9), "u": _int(x.get("u"), 0, 1e9)} for x in (d.get("disks") or [])[:8] if isinstance(x, dict)]
    services = [{"name": _text(x.get("name"), 60), "kind": _text(x.get("kind"), 12), "ok": bool(x.get("ok")), "note": _text(x.get("note"), 40)}
                for x in (d.get("services") or [])[:60] if isinstance(x, dict) and x.get("name")]
    b = d.get("backup") if isinstance(d.get("backup"), dict) else None
    host = re.compile(r"^[a-z0-9.-]{3,120}\.[a-z]{2,24}$")
    return {"v": _text(d.get("v"), 12), "host": _text(d.get("host")), "os": _text(d.get("os")), "os_id": _text(d.get("os_id"), 20), "os_version": _text(d.get("os_version"), 20),
            "kernel": _text(d.get("kernel"), 60), "uptime": _int(d.get("uptime"), 0, 4e9), "cpus": _int(d.get("cpus"), 1, 1024), "cpu": _num(d.get("cpu"), 0, 100),
            "load": [x for x in (_num(v, 0, 10000) for v in (d.get("load") or [])[:3]) if x is not None], "ram_mb": _int(d.get("ram_mb"), 1, 1e8), "ram_used_mb": _int(d.get("ram_used_mb"), 0, 1e8),
            "swap_mb": _int(d.get("swap_mb"), 0, 1e8), "swap_used_mb": _int(d.get("swap_used_mb"), 0, 1e8), "disks": [x for x in disks if x["t"] and x["u"] is not None],
            "inodes": _int(d.get("inodes"), 0, 100), "net": {k: _num((d.get("net") or {}).get(k), 0, 1e18) for k in ("rx", "tx")} if isinstance(d.get("net"), dict) else {},
            "updates": _int(d.get("updates"), 0, 1e5), "updates_security": _int(d.get("updates_security"), 0, 1e5), "reboot": _bool(d.get("reboot")), "ssh_password": _bool(d.get("ssh_password")),
            "ssh_root": _text(d.get("ssh_root"), 30), "firewall": _bool(d.get("firewall")), "ban": _bool(d.get("ban")), "auto_updates": _bool(d.get("auto_updates")),
            "failed_logins": _int(d.get("failed_logins"), 0, 1e9), "ports": sorted({int(p) for p in (d.get("ports") or [])[:80] if isinstance(p, int) and 0 < p < 65536}), "services": services,
            "backup": {"at": _num(b.get("at"), 1e9, 4e9), "size_mb": _num(b.get("size_mb"), 0, 1e9)} if b else None,
            "sites": sorted({x for x in (_text(s, 120).lower() for s in (d.get("sites") or [])[:100]) if host.match(x)})}


async def take_report(i: dict, raw: dict, ip: str) -> None:
    now, r = utc_now(), clean_report(raw)
    at, old = now.isoformat(), i.get("report") or {}
    root = next((d for d in r["disks"] if d["m"] == "/"), r["disks"][0] if r["disks"] else None)
    full = max((d for d in r["disks"] if d is root or d["t"] >= 2048), key=lambda d: d["u"] / d["t"], default=None)       # tiny helper disks don't count
    worst = 100 * full["u"] / full["t"] if full else None
    ram = round(100 * r["ram_used_mb"] / r["ram_mb"], 1) if r["ram_mb"] and r["ram_used_mb"] is not None else None
    use = {"cpu": r["cpu"], "ram": ram, "disk": round(worst, 1) if worst is not None else None, "disk_used_mb": root["u"] if root else None, "disk_name": full["m"] if full and full is not root else None, "uptime_s": r["uptime"], "at": at,
           "disk_full_days": (i.get("usage") or {}).get("disk_full_days"), "traffic_30d_mb": (i.get("usage") or {}).get("traffic_30d_mb")}
    s = await settings()
    hot = {k: (int((i.get("hot") or {}).get(k) or 0) + 1 if use[k] is not None and use[k] >= s["hot"] else 0) for k in ("cpu", "ram")}
    r["updates_since"] = (old.get("updates_since") or today_ist(now).isoformat()) if r["updates_security"] else None
    sets: Dict[str, Any] = {"report": r, "usage": {k: v for k, v in use.items() if v is not None}, "hot": hot, "seen_at": at, "agent_on": True, "silent": False, "os": r["os"] or i.get("os"),
                            "cpus": int(r["cpus"]) if r["cpus"] else i.get("cpus"), "ram_mb": r["ram_mb"] or i.get("ram_mb"), "disk_mb": root["t"] if root else i.get("disk_mb")}
    if not i.get("hostname"):
        sets["hostname"] = r["host"]
    if ip and not i.get("ip") and probes.is_public(ip):
        sets["ip"] = ip
    if r["backup"] and r["backup"]["at"]:
        when = datetime.fromtimestamp(r["backup"]["at"], timezone.utc).isoformat()
        b = i.get("backup") or {}
        if when > max(b.get("last_ok_at") or "", (b.get("last_at") or "") if b.get("last_status") == "failed" else ""):
            sets.update({"backup.last_ok_at": when, "backup.size_mb": r["backup"]["size_mb"], "backup.last_status": "ok", "backup.source": "the server's backup folder"})
            if not b.get("every_hours"):
                sets["backup.every_hours"] = 24
    if not i.get("agent_on"):
        await log(i["id"], "The server agent is connected", "ok")
    await db.infra_items.update_one({"id": i["id"]}, {"$set": sets})
    await add_point(i["id"], "srv", at, {k: use[k] for k in ("cpu", "ram", "disk")})
    for name in r["sites"]:                                      # sites we already track that turn out to live here
        await db.infra_items.update_many({"kind": "domain", "name": name.removeprefix("www."), "runs_on": {"$in": [None, ""]}}, {"$set": {"runs_on": i["id"]}})
    await refresh(i["id"], now, s)


async def take_backup(i: dict, ok: bool, source: str, size_mb: Optional[float] = None, note: str = "", at: Optional[str] = None, by: str = "") -> None:
    at = at or now_iso()
    sets: Dict[str, Any] = {"backup.last_status": "ok" if ok else "failed", "backup.last_note": note[:200], "backup.source": source, "backup.last_at": at}
    if ok:
        sets["backup.last_ok_at"] = max(at, (i.get("backup") or {}).get("last_ok_at") or "")
        if size_mb is not None:
            sets["backup.size_mb"] = size_mb
    if not (i.get("backup") or {}).get("every_hours"):
        sets["backup.every_hours"] = 24
    await db.infra_items.update_one({"id": i["id"]}, {"$set": sets})
    await log(i["id"], f"Backup {'done' if ok else 'failed'}{f' ({round(size_mb)} MB)' if size_mb else ''}{f': {note}' if note else ''}", "backup" if ok else "alert", by or source)
    await refresh(i["id"])


# ───────────────────────── provider accounts ─────────────────────────
async def apply_found(acc: dict, f: dict, now: datetime) -> str:
    """One thing the provider told us about → our item. Returns added | updated | skipped."""
    label, at = providers.PROVIDERS[acc["provider"]]["label"], now.isoformat()
    i = await db.infra_items.find_one({"account_id": acc["id"], "external_id": f["external_id"], "kind": f["kind"]}, {"_id": 0})
    if not i and f["kind"] == "domain":
        i = await db.infra_items.find_one({"kind": "domain", "name": f["name"]}, {"_id": 0})
    if not i and f["kind"] == "server" and f["fields"].get("ip"):
        i = await db.infra_items.find_one({"kind": "server", "ip": f["fields"]["ip"]}, {"_id": 0})
    if i and not f["primary"]:                                    # this account only runs its DNS
        await db.infra_items.update_one({"id": i["id"]}, {"$set": {"provider_info.dns_host": f["provider_info"].get("dns_host")}})
        return "updated"
    fields = {k: v for k, v in f["fields"].items() if k in SYNCED}
    if not i:
        if not acc.get("import_new", True):
            return "skipped"
        i = {"id": new_id(), "kind": f["kind"], "name": f["name"], "status": "active", "client_id": None, "branch_id": None, "responsible_id": acc.get("responsible_id"),
             "provider": acc["provider"] if f["primary"] else "", "provider_name": label if f["primary"] else "", "paid_by": "us", "notes": "", "renewals": [], "own": [],
             "created_at": at, "created_by": acc.get("created_by"), "added_by": f"{acc['name']} sync"}
        if f["kind"] == "domain":
            i.update(subdomain=False, site={"watch": True, "url": f"https://{f['name']}/", "keyword": ""})
        i.update(account_id=acc["id"] if f["primary"] else None, external_id=f["external_id"], provider_info=f["provider_info"], synced_at=at, **fields)
        if f.get("backup"):
            i["backup"] = {**f["backup"], "source": label, "last_status": "ok" if f["backup"].get("last_ok_at") else None, "since": at}
        if f.get("usage"):
            i["usage"] = f["usage"]
        await db.infra_items.insert_one(dict(i))
        await log(i["id"], f"Added from {acc['name']}", "note")
        got = "added"
    else:
        own = set(i.get("own") or []) - set(FACTS)
        sets: Dict[str, Any] = {k: v for k, v in fields.items() if k not in own and k != "renews_on"}
        sets.update(account_id=acc["id"], external_id=f["external_id"], provider=acc["provider"], provider_name=label, synced_at=at,
                    provider_info={**{k: v for k, v in (i.get("provider_info") or {}).items() if k == "dns_host"}, **f["provider_info"]})
        if i["kind"] == "domain" and (i.get("provider_info") or {}).get("locked") and f["provider_info"].get("locked") is False:
            await raise_event(i, "lock_off", "critical", f"The transfer lock of {i['name']} was switched off", "Someone could move the domain away. If this wasn't us, switch it back on at the registrar.")
        await moved_renewal(i, fields.get("renews_on"), label, sets)
        if f.get("backup") and (f["backup"].get("last_ok_at") or "") >= ((i.get("backup") or {}).get("last_ok_at") or ""):
            b = f["backup"]
            if b.get("last_ok_at"):
                sets.update({"backup.last_ok_at": b["last_ok_at"], "backup.last_status": "ok", "backup.source": label})
                if b.get("size_mb"):
                    sets["backup.size_mb"] = b["size_mb"]
            if b.get("every_hours") and not (i.get("backup") or {}).get("every_hours") and "backup" not in (i.get("own") or []):
                sets["backup.every_hours"] = b["every_hours"]
        if f.get("usage") and not i.get("agent_on"):
            sets["usage"] = {**f["usage"], **{k: v for k, v in (i.get("usage") or {}).items() if k == "disk_full_days"}}
        elif (f.get("usage") or {}).get("traffic_30d_mb"):
            sets["usage.traffic_30d_mb"] = f["usage"]["traffic_30d_mb"]
        await db.infra_items.update_one({"id": i["id"]}, {"$set": sets})
        got = "updated"
    if not i.get("agent_on"):
        last = await db.infra_points.find_one({"item_id": i["id"], "kind": "srv"}, {"_id": 0, "at": 1}, sort=[("at", -1)])
        for p in f.get("points") or []:
            if not last or p["at"] > last["at"]:
                await add_point(i["id"], "srv", p["at"], {k: p.get(k) for k in ("cpu", "ram", "disk")})
    return got


async def sync_account(aid: str) -> dict:
    """Read a provider account and bring our items in line. One sync per account at a time."""
    if lock(f"acc-{aid}").locked():
        return {"busy": True}
    async with lock(f"acc-{aid}"):
        acc = await db.infra_accounts.find_one({"id": aid}, {"_id": 0})
        if not acc or acc.get("paused"):
            return {"skipped": True}
        now = utc_now()
        await db.infra_accounts.update_one({"id": aid}, {"$set": {"syncing_since": now.isoformat(), "last_try_at": now.isoformat()}})
        n: Dict[str, Any] = {"added": 0, "updated": 0, "skipped": 0}
        error, new_ids = "", []
        try:
            found = await providers.FETCH[acc["provider"]](decrypt_secret(acc["token_enc"]))
            seen = set()
            for f in found:
                seen.add((f["kind"], f["external_id"]))
                n[await apply_found(acc, f, now)] += 1
            async for i in db.infra_items.find({"account_id": aid}, {"_id": 0}):
                if (i["kind"], i.get("external_id")) not in seen and not (i.get("provider_info") or {}).get("missing"):
                    await db.infra_items.update_one({"id": i["id"]}, {"$set": {"provider_info.missing": True}})
                new_ids.append(i["id"])
        except providers.ProviderError as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001
            logger.exception("infra sync failed")
            error = f"The sync stopped ({type(e).__name__})"
        count = await db.infra_items.count_documents({"account_id": aid})
        await db.infra_accounts.update_one({"id": aid}, {"$set": {"syncing_since": None, "error": error, "items": count, "last_result": n, **({} if error else {"last_ok_at": utc_now().isoformat()})}})
        await account_alert(acc, "sync", f"{acc['name']} can't sync" if error else "", error, f"{acc['name']} syncs again")
        left = rules.days_to(acc.get("expires_on"), now)
        soon = left is not None and left <= 14
        await account_alert(acc, "token", f"The {acc['name']} token {'has ended' if left < 0 else 'ends ' + ('today' if left == 0 else 'in ' + rules.many(left, 'day'))}" if soon else "",
                            "Make a new one at the provider and paste it in Domains & hosting → Connections.")
    for iid in new_ids:
        i = await refresh(iid)
        if i and i["kind"] == "domain" and not i.get("checked_at"):
            later(check_item(iid))
    return {"error": error, **n}


# ───────────────────────── jobs (scheduler.py) ─────────────────────────
async def claim(job: str, minutes: float) -> bool:
    """One server process runs a job at a time."""
    now = utc_now()
    got = await db.infra_jobs.find_one_and_update({"id": job, "until": {"$lte": now.isoformat()}}, {"$set": {"until": (now + timedelta(minutes=minutes)).isoformat()}})
    if got:
        return True
    if await db.infra_jobs.find_one({"id": job}, {"_id": 1}):
        return False
    try:
        await db.infra_jobs.insert_one({"id": job, "until": (now + timedelta(minutes=minutes)).isoformat()})
        return True
    except Exception:  # noqa: BLE001 — another process was first
        return False


async def run_watch(second_look: float = 45) -> dict:
    """Every 5 minutes: is each website up, has each server reported, and does anyone need to hear about it."""
    now, s = utc_now(), await settings()
    gate = asyncio.Semaphore(8)

    async def look(i: dict) -> Optional[tuple]:
        async with gate:
            return i["id"], await probes.probe(i["site"]["url"], i["site"].get("keyword") or "")

    async def round_of(items: List[dict], again: bool) -> List[dict]:
        """Look at each site; returns those that missed. None are written down if it's our own connection that is gone."""
        got = [x for x in await asyncio.gather(*(look(i) for i in items), return_exceptions=True) if isinstance(x, tuple)]
        if any(not r["ok"] and not r["status"] for _, r in got) and not await probes.online():
            logger.warning("infra watch: this server has no internet right now, so nothing was checked")
            return []
        missed = []
        for iid, r in got:
            fresh = await load(iid)
            if fresh and fresh.get("status") == "active" and (fresh.get("site") or {}).get("watch"):
                if (await note_probe(fresh, r, utc_now(), again))["fails"] == 1:
                    missed.append(fresh)
        return missed

    watched = await db.infra_items.find({"kind": "domain", "status": "active", "site.watch": True}, {"_id": 0}).to_list(2000)
    misses = await round_of(watched, False)
    if misses:                                                   # look again in a minute before calling it down
        await asyncio.sleep(second_look)
        await round_of(misses, True)
    ups = await uptimes([i["id"] for i in watched])
    for iid, u in ups.items():
        await db.infra_items.update_one({"id": iid}, {"$set": {"site.uptime_30": u["uptime"], "site.checks_30": u["checks"]}})
    limit = (utc_now() - timedelta(minutes=s["silent_minutes"])).isoformat()
    if utc_now() - STARTED > timedelta(minutes=7) or probes.RIG:  # after our own restart, give every server a turn to report first
        await db.infra_items.update_many({"kind": "server", "agent_on": True, "status": "active", "silent": {"$ne": True}, "seen_at": {"$lt": limit}}, {"$set": {"silent": True}})
    n = 0
    async for i in db.infra_items.find({"status": "active"}, {"_id": 0, "id": 1}):
        await refresh(i["id"], utc_now(), s)
        n += 1
    await tell_waiting(utc_now(), s)
    return {"sites": len(watched), "items": n, "second_look": len(misses), "took": round((utc_now() - now).total_seconds(), 1)}


async def disk_pace(iid: str) -> Optional[int]:
    """Days until the disk is full, if it keeps filling the way it did over the last two weeks."""
    since = (today_ist() - timedelta(days=14)).isoformat()
    rows = await db.infra_days.find({"item_id": iid, "kind": "srv", "day": {"$gte": since}, "disk_max": {"$ne": None}}, {"_id": 0, "day": 1, "disk_max": 1}).sort("day", 1).to_list(20)
    rows = [r for r in rows if r.get("disk_max") is not None]
    if len(rows) < 4:
        return None
    x = [(date.fromisoformat(r["day"]) - date.fromisoformat(rows[0]["day"])).days for r in rows]
    y = [r["disk_max"] for r in rows]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    var = sum((a - mx) ** 2 for a in x)
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / var if var else 0
    if slope < 0.2:
        return None
    left = (100 - y[-1]) / slope
    return int(left) if left <= 60 else None


async def run_daily() -> dict:
    """Early each morning: the registry, DNS and website protections of every domain; how fast disks fill; tidy old readings."""
    gate, n = asyncio.Semaphore(4), 0

    async def one(iid: str):
        async with gate:
            await check_item(iid)

    ids = [i["id"] for i in await db.infra_items.find({"kind": "domain", "status": "active"}, {"_id": 0, "id": 1}).to_list(2000)]
    n = len(ids)
    await asyncio.gather(*(one(x) for x in ids), return_exceptions=True)
    async for i in db.infra_items.find({"kind": {"$in": ["server", "hosting"]}, "status": "active"}, {"_id": 0, "id": 1, "usage": 1}):
        if i.get("usage"):
            await db.infra_items.update_one({"id": i["id"]}, {"$set": {"usage.disk_full_days": await disk_pace(i["id"])}})
    now = utc_now()
    await db.infra_points.delete_many({"at": {"$lt": (now - timedelta(days=POINT_DAYS)).isoformat()}})
    await db.infra_days.delete_many({"day": {"$lt": (today_ist(now) - timedelta(days=DAY_DAYS)).isoformat()}})
    await db.infra_log.delete_many({"at": {"$lt": (now - timedelta(days=LOG_DAYS)).isoformat()}})
    await db.infra_alerts.delete_many({"status": "resolved", "resolved_at": {"$lt": (now - timedelta(days=LOG_DAYS)).isoformat()}})
    await db.infra_keys.delete_many({"kind": "enrol", "expires_at": {"$lt": now.isoformat()}})
    return {"domains": n}


async def run_sync() -> dict:
    """Every hour: each provider account."""
    out = {}
    for acc in await db.infra_accounts.find({"paused": {"$ne": True}}, {"_id": 0, "id": 1, "name": 1}).to_list(100):
        out[acc["name"]] = await sync_account(acc["id"])
    return out


# ───────────────────────── keys ─────────────────────────
async def new_key(kind: str, iid: str, by: dict, minutes: Optional[int] = None) -> str:
    """kind: agent (a server's own key) | enrol (one-time install code) | beat (backup address). Only the hash is stored."""
    raw = {"agent": "srv_", "enrol": "", "beat": "bk_"}[kind] + secrets.token_urlsafe(32 if kind != "enrol" else 18).replace("-", "x").replace("_", "y")
    if kind != "enrol":
        await db.infra_keys.delete_many({"kind": kind, "item_id": iid})
    await db.infra_keys.insert_one({"id": new_id(), "kind": kind, "item_id": iid, "hash": h(raw), "hint": raw[-4:], "created_at": now_iso(), "created_by": by.get("id"), "last_at": None,
                                    "expires_at": (utc_now() + timedelta(minutes=minutes)).isoformat() if minutes else None})
    return raw


async def ensure_indexes() -> None:
    await ensure_index("infra_items", "id", unique=True)
    await ensure_index("infra_items", [("kind", 1), ("name", 1)])
    await ensure_index("infra_items", "client_id")
    await ensure_index("infra_items", [("account_id", 1), ("external_id", 1)])
    await ensure_index("infra_points", [("item_id", 1), ("kind", 1), ("at", 1)])
    await ensure_index("infra_points", "at")
    await ensure_index("infra_days", [("item_id", 1), ("kind", 1), ("day", 1)], unique=True)
    await ensure_index("infra_alerts", "id", unique=True)
    await ensure_index("infra_alerts", [("status", 1), ("item_id", 1)])
    await ensure_index("infra_log", [("item_id", 1), ("at", -1)])
    await ensure_index("infra_keys", "hash", unique=True)
    await ensure_index("infra_accounts", "id", unique=True)
    await ensure_index("infra_hooks", "id", unique=True)
    await ensure_index("infra_jobs", "id", unique=True)
