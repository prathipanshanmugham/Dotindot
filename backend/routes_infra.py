"""v4.6 Domains & hosting — every domain, website, hosting plan and server in one place: renewals, health, usage, backups
and security, with alerts (permission `infra`; adding and changing: `infra.manage`; deleting: `infra.delete`).

  • Domains and websites are checked from here: up or down every 5 minutes, SSL, DNS, email protection, the registry's
    expiry date, and once a day the site's protections (infra_checks).
  • Provider accounts (Hostinger, GoDaddy, Cloudflare, DigitalOcean) sync every hour (infra_providers). The token is
    encrypted, never shown again, and only ever used to read.
  • Any other server: a small read-only agent, installed with a one-time code, sends its health every 5 minutes.
  • Backups come from the provider, the agent, a private address a backup script calls, or by hand.
  • Alerts go to the bell, the phone and email, and to webhooks (n8n, an AI agent). AI connections can read and work here
    within their access; provider tokens, webhooks and server keys are for people only (ai_connector.refusal).
Rules for alerts and the security score: infra_rules. The engine: infra_core.
"""
import asyncio
import os
import re
import time
from collections import deque
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

import infra_checks as probes
import infra_core as core
import infra_providers as providers
import infra_rules as rules
from auth import client_ip, encrypt_secret, get_current_user, log_activity
from database import db
from infra_checks import today_ist, utc_now
from infra_core import decorate, load, refresh, settings
from permissions import branch_scope, has_permission

router = APIRouter()
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "infra")
PAID_BY = {"us": "We pay", "rebill": "We pay and bill the client", "client": "The client pays"}
CONFIRM = {"access": "Who has access was checked", "contact": "Owner email and phone are right", "payment": "The card on file works"}
MAX_ITEMS = 2000


def _manage(user: dict) -> dict:
    if not has_permission(user, "infra.manage"):
        raise HTTPException(status_code=403, detail="You can look at Domains & hosting but not change it")
    return user


def _company_wide(user: dict) -> dict:
    """Provider accounts, webhooks and alert settings touch everything, so they need access to every location."""
    _manage(user)
    if branch_scope(user) is not None:
        raise HTTPException(status_code=403, detail="Only people who can see every location can change connections and alert settings")
    return user


async def _item(user: dict, iid: str) -> dict:
    i = await load(iid)
    if not i or not await core.can_see(user, i):
        raise HTTPException(status_code=404, detail="That isn't here any more, or it's outside your locations")
    return i


def _date(v: Optional[str], what: str) -> Optional[str]:
    v = (v or "").strip()
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10]).isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{what} must be a date like 2027-03-31")


# ───────────────────────── reading ─────────────────────────
HIDE = {"_id", "own", "external_id", "checking_since"}
SHAPE: Dict[str, Any] = {"client_id": None, "branch_id": None, "responsible_id": None, "account_id": None, "provider": "", "provider_name": "", "plan": "", "panel_url": "", "password_id": None,
                         "subscription_id": None, "renews_on": None, "bills_on": None, "registered_on": None, "auto_renew": None, "cost": None, "currency": "INR", "cycle_months": 12, "rolling": False,
                         "paid_by": "us", "client_price": None, "notes": "", "renewals": [], "confirmed": {}, "runs_on": None, "subdomain": False, "ip": "", "ipv6": "", "hostname": "", "os": "",
                         "location": "", "cpus": None, "ram_mb": None, "disk_mb": None, "php": "", "state": None, "agent_on": False, "silent": False, "seen_at": None, "synced_at": None,
                         "checked_at": None, "registry": None, "dns": None, "site": None, "deep": None, "provider_info": None, "usage": None, "report": None, "backup": None, "sites": [], "muted": []}


def _row(i: dict, now: datetime, live: Dict[str, List[dict]]) -> dict:
    """An item for lists: the facts and a signal for each thing people scan for."""
    left = rules.days_to(i.get("renews_on"), now)
    site, use, b = i.get("site") or {}, i.get("usage") or {}, i.get("backup") or {}
    alerts = live.get(i["id"], [])
    sig: Dict[str, Any] = {}

    def level(*keys) -> str:
        lv = max((rules.LEVELS[a["level"]] for a in alerts if a["key"] in keys), default=-1)
        return {2: "bad", 1: "warn"}.get(lv, "ok")

    if i.get("renews_on"):
        sig["renewal"] = {"state": level("renewal", "domain_state", "verify"), "days": left, "text": "today" if left == 0 else f"{-left}d late" if left < 0 else f"{left}d"}
    elif i.get("rolling"):
        sig["renewal"] = {"state": "ok", "text": "monthly"}
    elif not i.get("subdomain"):
        sig["renewal"] = {"state": "none", "text": "no date"}
    if i["kind"] == "domain" and site.get("watch"):
        sig["online"] = {"state": "none", "text": "checking"} if not site.get("checked_at") else \
            {"state": "bad", "text": "down"} if site.get("state") == "down" else {"state": "ok", "text": f"{site['ms']} ms" if site.get("ms") else "up"}
        if site.get("checked_at") and str(site.get("url", "")).startswith("https:"):
            cl = rules.cert_left(site.get("cert"), now)
            sig["ssl"] = {"state": "bad" if site.get("cert_ok") is False else level("ssl"), "text": "not trusted" if site.get("cert_ok") is False else f"{int(cl)}d" if cl is not None else "—"}
    if i["kind"] == "server":
        on = i.get("agent_on") or i.get("state")
        sig["online"] = {"state": "none", "text": "not connected"} if not on else {"state": "bad", "text": "silent"} if i.get("silent") else \
            {"state": "bad", "text": i["state"]} if i.get("state") in rules.STOPPED else {"state": "ok", "text": "running"}
    if i["kind"] in ("server", "hosting"):
        age = rules.backup_age_hours(i, now)
        sig["backup"] = {"state": "none", "text": "not set"} if not b.get("every_hours") else {"state": "bad", "text": "failed"} if b.get("last_status") == "failed" else \
            {"state": level("backup") if age is not None else "warn", "text": "none yet" if age is None else "just now" if age < 1 else f"{int(age)}h ago" if age < 48 else f"{int(age / 24)}d ago"}
        if use.get("disk") is not None:
            sig["usage"] = {"state": level("disk", "cpu", "ram"), "text": f"{round(use['disk'])}% full"}
    sc = i.get("score") or {}
    if sc.get("value") is not None:
        sig["security"] = {"state": "ok" if sc["value"] >= 75 else "warn" if sc["value"] >= 60 else "bad", "text": f"{sc['value']}", "grade": sc.get("grade")}
    keep = ("id", "kind", "name", "status", "level", "client_id", "client_name", "branch_id", "location_id", "branch_name", "responsible_id", "responsible_name", "provider", "provider_name", "account_id",
            "account_name", "plan", "renews_on", "bills_on", "auto_renew", "cost", "currency", "cycle_months", "paid_by", "client_price", "subdomain", "runs_on", "runs_on_name", "ip", "os",
            "checked_at", "synced_at", "seen_at", "agent_on", "rolling", "score", "usage", "state", "cpus", "ram_mb", "disk_mb")
    return {**{k: i.get(k, SHAPE.get(k)) for k in keep}, "checking": core.busy(i.get("checking_since")), "days_left": left, "yearly": round(core.yearly(i)) if i.get("cost") else None, "signals": sig, "alerts": len(alerts),
            "uptime": site.get("uptime_30"), "ms": site.get("ms"), "url": site.get("url") if i["kind"] == "domain" else None}


async def _live_alerts(ids: List[str], now: datetime) -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = {}
    async for a in db.infra_alerts.find({"item_id": {"$in": ids}, "status": {"$in": ["open", "ack"]}}, {"_id": 0}):
        if not (a.get("snoozed_until") and a["snoozed_until"] > now.isoformat()):
            out.setdefault(a["item_id"], []).append(a)
    return out


async def _visible(user: dict, q: Optional[dict] = None) -> List[dict]:
    parts = [x for x in (await core.scope_q(user), q or {}) if x]
    rows = await db.infra_items.find({"$and": parts} if parts else {}, {"_id": 0}).to_list(MAX_ITEMS)
    return await decorate(rows)


def _alert_out(a: dict, now: datetime) -> dict:
    snoozed = bool(a.get("snoozed_until") and a["snoozed_until"] > now.isoformat())
    return {**{k: a.get(k) for k in ("id", "item_id", "account_id", "item_name", "item_kind", "key", "level", "title", "detail", "status", "opened_at", "updated_at", "resolved_at", "ack_by_name",
                                     "ack_at", "sticky", "snoozed_until")}, "snoozed": snoozed}


async def _alerts_for(user: dict, items: List[dict], state: str, now: datetime, limit: int = 300) -> List[dict]:
    ids = [i["id"] for i in items]
    ors: List[dict] = [{"item_id": {"$in": ids}}]
    if branch_scope(user) is None and has_permission(user, "infra.manage"):
        ors.append({"item_id": None})
    q: Dict[str, Any] = {"$or": ors, "status": {"$in": ["open", "ack"]} if state == "open" else "resolved"}
    rows = await db.infra_alerts.find(q, {"_id": 0}).sort("opened_at" if state == "open" else "resolved_at", -1).to_list(limit)
    out = [_alert_out(a, now) for a in rows]
    if state == "open":
        out.sort(key=lambda a: (a["snoozed"], a["status"] == "ack", -rules.LEVELS[a["level"]], a["opened_at"]))
    return out


@router.get("/infra/overview")
async def overview(request: Request, branch: Optional[str] = None, user: dict = Depends(get_current_user)):
    """What needs attention, what renews next, what it costs, and one line of signals for every domain, hosting plan and server."""
    from ai_connector import base_url
    if has_permission(user, "infra.manage"):                      # links in alerts use the address managers open dotindot at
        await core.remember_base(await base_url(request))
    now, s = utc_now(), await settings()
    items = await _visible(user)
    if branch:
        items = [i for i in items if i.get("location_id") == branch]
    active = [i for i in items if i.get("status") == "active"]
    live = await _live_alerts([i["id"] for i in active], now)
    rows = [_row(i, now, live) for i in active]
    alerts = await _alerts_for(user, active, "open", now)
    awake = [a for a in alerts if not a["snoozed"]]
    today = today_ist(now)
    soon = sorted((r for r in rows if r["days_left"] is not None and r["days_left"] <= 90), key=lambda r: r["days_left"])
    renew30 = [r for r in rows if r["days_left"] is not None and r["days_left"] <= 30]
    by_id = {i["id"]: i for i in active}

    # what renews in each of the next 12 months (monthly plans count every month)
    months, y, m = [], today.year, today.month
    for _ in range(12):
        months.append({"key": f"{y}-{m:02d}", "name": date(y, m, 1).strftime("%b"), "value": 0.0, "count": 0})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    at = {x["key"]: x for x in months}
    for i in active:
        cost, cyc = core.inr(i.get("cost"), i.get("currency")), i.get("cycle_months") or 12
        if i.get("paid_by") == "client" or not cost:
            continue
        d = date.fromisoformat(i["renews_on"]) if i.get("renews_on") else (today if i.get("rolling") else None)
        if not d:
            continue
        if d < today:
            d = today
        n = 0
        while n < 13 and f"{d.year}-{d.month:02d}" <= months[-1]["key"]:
            slot = at.get(f"{d.year}-{d.month:02d}")
            if slot:
                slot["value"] += cost
                slot["count"] += 1
            k = d.month - 1 + cyc
            d, n = date(d.year + k // 12, k % 12 + 1, 1), n + 1
    for x in months:
        x["value"] = round(x["value"])

    def total(rs, key):
        out: Dict[str, float] = {}
        for r in rs:
            if r["yearly"] and r["paid_by"] != "client":
                out[key(r)] = out.get(key(r), 0) + r["yearly"]
        return [{"name": k, "value": round(v)} for k, v in sorted(out.items(), key=lambda kv: -kv[1])]

    sites = [i for i in active if i["kind"] == "domain" and (i.get("site") or {}).get("watch")]
    ups = [i["site"]["uptime_30"] for i in sites if i["site"].get("uptime_30") is not None]
    backs = [r["signals"].get("backup") for r in rows if r["signals"].get("backup")]
    scores = [r["score"]["value"] for r in rows if (r.get("score") or {}).get("value") is not None]
    accounts = await db.infra_accounts.find({}, {"_id": 0, "error": 1, "paused": 1}).to_list(100) if branch_scope(user) is None else []
    rank = {"critical": 0, "warning": 1, "info": 2, "ok": 3}
    return {"today": today.isoformat(), "can_manage": has_permission(user, "infra.manage"), "can_connect": has_permission(user, "infra.manage") and branch_scope(user) is None,
            "counts": {k: sum(1 for r in rows if r["kind"] == k) for k in rules.KINDS}, "paused": len(items) - len(active),
            "attention": {lv: sum(1 for a in awake if a["level"] == lv and a["status"] == "open") for lv in rules.LEVELS}, "alerts": alerts[:50],
            "renew_30": {"count": len(renew30), "cost": round(sum(core.inr(r["cost"], r["currency"]) for r in renew30 if r["paid_by"] != "client")),
                         "manual": sum(1 for r in renew30 if not r["auto_renew"])},
            "sites": {"watched": len(sites), "down": sum(1 for i in sites if i["site"].get("state") == "down"), "uptime": round(sum(ups) / len(ups), 2) if ups else None},
            "backups": {"total": len(backs), "ok": sum(1 for b in backs if b["state"] == "ok"), "unset": sum(1 for b in backs if b["state"] == "none")},
            "security": {"score": round(sum(scores) / len(scores)) if scores else None, "weak": sum(1 for v in scores if v < 60)},
            "yearly": round(sum(r["yearly"] or 0 for r in rows if r["paid_by"] != "client")), "months": months, "upcoming": soon[:12],
            "by_kind": [{**x, "name": rules.KINDS[x["name"]]} for x in total(rows, lambda r: r["kind"])], "by_provider": total(rows, lambda r: r["provider_name"] or "Not named")[:8],
            "board": sorted(rows, key=lambda r: (rank.get(r["level"] or "ok", 3), r["days_left"] if r["days_left"] is not None else 9999, r["name"])),
            "servers": [{**{k: r[k] for k in ("id", "name", "usage", "state", "level", "os", "agent_on", "seen_at", "provider_name", "cpus", "ram_mb", "disk_mb")}, "silent": bool(by_id[r["id"]].get("silent"))}
                        for r in rows if r["kind"] == "server"],
            "accounts": {"total": len(accounts), "failing": sum(1 for a in accounts if a.get("error") and not a.get("paused"))},
            "suggestions": len(await _suggest(user, s)) if has_permission(user, "infra.manage") else 0}


@router.get("/infra/items")
async def list_items(kind: Optional[str] = Query(None, pattern="^(domain|hosting|server|other)$"), client_id: Optional[str] = None, q: Optional[str] = Query(None, max_length=80),
                     status: str = Query("active", pattern="^(active|paused|ended|all)$"), user: dict = Depends(get_current_user)):
    """Domains (and websites), hosting plans, servers and other renewing services, the ones that need attention first."""
    f: Dict[str, Any] = {}
    if kind:
        f["kind"] = kind
    if client_id:
        f["client_id"] = client_id
    if status != "all":
        f["status"] = status
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        cids = [c["id"] for c in await db.clients.find({"name": rx}, {"_id": 0, "id": 1}).to_list(20000)]
        f["$or"] = [{"name": rx}, {"provider_name": rx}, {"plan": rx}, {"ip": rx}, {"hostname": rx}, {"client_id": {"$in": cids}}]
    now, rows = utc_now(), await _visible(user, f)
    live = await _live_alerts([i["id"] for i in rows], now)
    rank = {"critical": 0, "warning": 1, "info": 2, "ok": 3, "paused": 4}
    out = sorted((_row(i, now, live) for i in rows), key=lambda r: (rank.get(r["level"] or "ok", 3), r["name"].lower()))
    return {"items": out, "count": len(out)}


@router.get("/infra/items/{iid}")
async def get_item(iid: str, user: dict = Depends(get_current_user)):
    """Everything about one domain, hosting plan or server: renewal, health, usage, backups, security checks, alerts and history."""
    i = await _item(user, iid)
    now, s = utc_now(), await settings()
    await decorate([i])
    checks = rules.checks(i, now, s)
    alerts = [_alert_out(a, now) for a in await db.infra_alerts.find({"item_id": iid, "status": {"$in": ["open", "ack"]}}, {"_id": 0}).to_list(50)]
    alerts.sort(key=lambda a: (a["snoozed"], -rules.LEVELS[a["level"]]))
    logs = await db.infra_log.find({"item_id": iid}, {"_id": 0}).sort("at", -1).to_list(40)
    keys = {k["kind"]: k for k in await db.infra_keys.find({"item_id": iid, "kind": {"$in": ["agent", "beat"]}}, {"_id": 0, "kind": 1, "hint": 1, "last_at": 1, "created_at": 1}).to_list(10)}
    here = [{"id": x["id"], "name": x["name"], "level": x.get("level"), "kind": x["kind"], "state": (x.get("site") or {}).get("state")}
            for x in await db.infra_items.find({"runs_on": iid, "status": "active"}, {"_id": 0, "id": 1, "name": 1, "level": 1, "kind": 1, "site": 1}).sort("name", 1).to_list(200)]
    tracked = {x["name"] for x in here} | {x["name"] for x in await db.infra_items.find({"kind": "domain"}, {"_id": 0, "name": 1}).to_list(5000)}
    names = sorted({n.removeprefix("www.") for n in ((i.get("report") or {}).get("sites") or []) + (i.get("sites") or [])} - tracked)
    limit = rules.cert_limit((i.get("site") or {}).get("cert")) if i["kind"] == "domain" else None
    row = _row(i, now, {iid: [a for a in alerts if not a["snoozed"]]})
    return {**SHAPE, **{k: v for k, v in i.items() if k not in HIDE}, "checking": row["checking"], "days_left": row["days_left"], "signals": row["signals"], "yearly": row["yearly"], "checks": checks, "score": rules.score(checks),
            "alerts": alerts, "log": logs, "sites_here": here, "sites_untracked": names[:60], "agent": keys.get("agent"), "beat": keys.get("beat"), "cert_warn_days": round(limit) if limit else None,
            "os_ends": rules.os_support(i), "synced_fields": [k for k in core.SYNCED if k not in set(i.get("own") or []) - set(core.FACTS)] if i.get("account_id") else [],
            "can_manage": has_permission(user, "infra.manage"), "can_delete": has_permission(user, "infra.delete"), "can_ledger": user.get("role") in ("super_admin", "admin", "finance") and has_permission(user, "finance.ledger"),
            "confirm_words": CONFIRM}


@router.get("/infra/items/{iid}/history")
async def history(iid: str, span: str = Query("24h", pattern="^(24h|7d|30d|90d)$"), user: dict = Depends(get_current_user)):
    """Readings for the charts. 24h and 7d: single readings (thinned out); 30d and 90d: one per day. Uptime days always cover 90 days."""
    i = await _item(user, iid)
    now, today = utc_now(), today_ist()
    kind = "web" if i["kind"] == "domain" else "srv"
    pts: List[dict] = []
    if span in ("24h", "7d"):
        since = (now - timedelta(days=1 if span == "24h" else 7)).isoformat()
        raw = await db.infra_points.find({"item_id": iid, "kind": kind, "at": {"$gte": since}}, {"_id": 0, "item_id": 0, "kind": 0}).sort("at", 1).to_list(5000)
        step = max(1, len(raw) // 144)
        for n in range(0, len(raw), step):
            part = raw[n:n + step]
            row: Dict[str, Any] = {"at": part[-1]["at"]}
            for k in ("ms", "cpu", "ram", "disk"):
                vals = [p[k] for p in part if p.get(k) is not None]
                row[k] = round(sum(vals) / len(vals), 1) if vals else None
            if kind == "web":
                row["ok"] = all(p.get("ok") for p in part)
            pts.append(row)
    days = {d["day"]: d for d in await db.infra_days.find({"item_id": iid, "kind": kind, "day": {"$gte": (today - timedelta(days=89)).isoformat()}}, {"_id": 0}).to_list(100)}
    if span in ("30d", "90d"):
        for n in range(int(span[:-1]) - 1, -1, -1):
            d = days.get((today - timedelta(days=n)).isoformat())
            avg = lambda k: round(d[k] / d[f"{k}_n"], 1) if d and d.get(f"{k}_n") else None                              # noqa: E731
            pts.append({"at": (today - timedelta(days=n)).isoformat(), **({"ms": avg("ms")} if kind == "web" else {k: avg(k) for k in ("cpu", "ram", "disk")})})
    strip = []
    if kind == "web":
        for n in range(89, -1, -1):
            day = (today - timedelta(days=n)).isoformat()
            d = days.get(day)
            strip.append({"day": day, "uptime": core.pct(d["ok"], d["n"]) if d and d.get("n") else None, "down_min": (d["n"] - d["ok"]) * 5 if d else 0})
    known = [x for x in strip if x["uptime"] is not None]
    tot = {k: sum(days[x["day"]][k] for x in known) for k in ("n", "ok")} if known else {}
    return {"span": span, "points": pts, "days": strip, "uptime_90": core.pct(tot["ok"], tot["n"]) if tot.get("n") else None}


@router.get("/infra/options")
async def options(user: dict = Depends(get_current_user)):
    """What the forms offer: people, clients, servers and hosting plans, and (if you may see them) logins and Finance's subscriptions."""
    from permissions import scoped_client_ids
    _manage(user)
    scope = await scoped_client_ids(user)
    names = {"_id": 0, "id": 1, "name": 1}
    out: Dict[str, Any] = {
        "people": await db.users.find({"is_active": {"$ne": False}}, names).sort("name", 1).to_list(20000),
        "clients": await db.clients.find({} if scope is None else {"id": {"$in": scope}}, names).sort("name", 1).to_list(20000),
        "hosts": [{"id": i["id"], "name": i["name"], "kind": i["kind"]} for i in await _visible(user, {"kind": {"$in": ["server", "hosting"]}, "status": "active"})],
        "logins": None, "subscriptions": None, "currencies": list(core.FX), "providers": sorted({n for _, n in probes.REGISTRARS} | {"DigitalOcean", "AWS", "Contabo", "Hetzner", "Google Workspace"})}
    if has_permission(user, "password_manager"):
        from routes_passwords import _scope_q
        out["logins"] = await db.password_entries.find(_scope_q(user), names).sort("name", 1).to_list(20000)
    if has_permission(user, "finance.subscriptions") and branch_scope(user) is None:
        out["subscriptions"] = await db.subscriptions.find({"status": "active"}, names).sort("name", 1).to_list(20000)
    return out


# ───────────────────────── adding and changing ─────────────────────────
class ItemIn(BaseModel):
    kind: Optional[str] = None                 # domain | hosting | server | other (only when adding)
    name: Optional[str] = None
    status: Optional[str] = None               # active | paused | ended
    client_id: Optional[str] = None            # empty: ours
    branch_id: Optional[str] = None            # our own item: the location it belongs to (empty: the whole company)
    responsible_id: Optional[str] = None
    provider_name: Optional[str] = None        # GoDaddy, Hostinger, BigRock…
    plan: Optional[str] = None
    panel_url: Optional[str] = None
    password_id: Optional[str] = None          # its login in the Password Manager
    renews_on: Optional[str] = None            # YYYY-MM-DD
    registered_on: Optional[str] = None
    auto_renew: Optional[bool] = None
    cost: Optional[float] = None               # each renewal
    currency: Optional[str] = None
    cycle_months: Optional[int] = None         # 12 = yearly
    rolling: Optional[bool] = None             # billed as you go, nothing to renew
    paid_by: Optional[str] = None              # us | rebill | client
    client_price: Optional[float] = None       # what we bill the client for each renewal
    notes: Optional[str] = None
    # a website
    watch: Optional[bool] = None
    site_url: Optional[str] = None
    keyword: Optional[str] = None              # must be on the page
    runs_on: Optional[str] = None              # the server or hosting plan it sits on
    # a server or hosting plan
    ip: Optional[str] = None
    hostname: Optional[str] = None
    os: Optional[str] = None
    location: Optional[str] = None
    cpus: Optional[int] = None
    ram_mb: Optional[float] = None
    disk_mb: Optional[float] = None
    php: Optional[str] = None
    disk_pct: Optional[float] = None           # hosting: how full the plan is, when nothing reports it
    backup_hours: Optional[int] = None         # 0 = no backups, 24 = daily, 168 = weekly
    backup_where: Optional[str] = None
    subscription_id: Optional[str] = None      # the same thing in Finance → Subscriptions


TEXT = {"provider_name": 80, "plan": 80, "notes": 2000, "hostname": 120, "os": 80, "location": 80, "php": 10, "ip": 45}


async def _fields(body: ItemIn, user: dict, i: Optional[dict]) -> dict:
    """Check what was typed and turn it into stored fields. `i` is the item being changed, or None when adding."""
    p = body.model_dump(exclude_unset=True)
    kind = i["kind"] if i else p.get("kind")
    out: Dict[str, Any] = {}
    if "name" in p and kind != "domain":
        name = " ".join((p["name"] or "").split())[:80]
        if len(name) < 2:
            raise HTTPException(status_code=400, detail="Give it a name, for example “n8n server” or “Hostinger Business”")
        out["name"] = name
    for k, n in TEXT.items():
        if k in p:
            out[k] = (p[k] or "").strip()[:n]
    if out.get("ip"):
        import ipaddress
        try:
            ipaddress.ip_address(out["ip"])
        except ValueError:
            raise HTTPException(status_code=400, detail="That isn't a valid IP address")
    if p.get("panel_url"):
        try:
            out["panel_url"] = probes.clean_url(p["panel_url"]) if not re.match(r"^https?://\d", p["panel_url"].strip()) else p["panel_url"].strip()[:300]
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Control panel address: {e}")
    elif "panel_url" in p:
        out["panel_url"] = ""
    for k, what in (("renews_on", "The renewal date"), ("registered_on", "The start date")):
        if k in p:
            out[k] = _date(p[k], what)
    for k in ("auto_renew", "rolling"):
        if k in p:
            out[k] = p[k]
    for k in ("cost", "client_price"):
        if k in p:
            if p[k] is not None and (p[k] < 0 or p[k] > 1e9):
                raise HTTPException(status_code=400, detail="That amount isn't right")
            out[k] = round(p[k], 2) if p[k] is not None else None
    if p.get("currency"):
        if p["currency"] not in core.FX:
            raise HTTPException(status_code=400, detail=f"Currency is one of {', '.join(core.FX)}")
        out["currency"] = p["currency"]
    if "cycle_months" in p:
        if p["cycle_months"] is not None and not 1 <= p["cycle_months"] <= 120:
            raise HTTPException(status_code=400, detail="It renews every 1 to 120 months")
        out["cycle_months"] = p["cycle_months"]
    if p.get("paid_by"):
        if p["paid_by"] not in PAID_BY:
            raise HTTPException(status_code=400, detail="paid_by is us, rebill or client")
        out["paid_by"] = p["paid_by"]
    if p.get("status"):
        if p["status"] not in ("active", "paused", "ended"):
            raise HTTPException(status_code=400, detail="status is active, paused or ended")
        out["status"] = p["status"]
    if "client_id" in p:
        cid = p["client_id"] or None
        if cid and cid != (i or {}).get("client_id"):             # the client it already has may stay
            from permissions import scoped_client_ids
            scope = await scoped_client_ids(user)
            if (scope is not None and cid not in scope) or not await db.clients.find_one({"id": cid}, {"_id": 0, "id": 1}):
                raise HTTPException(status_code=404, detail="That client isn't in your locations")
        out["client_id"] = cid
    if "branch_id" in p:
        from locations_util import valid_branch
        out["branch_id"] = await valid_branch(p["branch_id"])
    scope = branch_scope(user)
    if scope is not None:                                         # people with a few locations can't make company-wide items
        cid = out.get("client_id", (i or {}).get("client_id"))
        bid = out.get("branch_id", (i or {}).get("branch_id"))
        if not cid:
            if bid and bid not in scope:
                raise HTTPException(status_code=403, detail="Choose one of your own locations")
            if not bid:
                out["branch_id"] = scope[0]
    if "responsible_id" in p:
        rid = p["responsible_id"] or None
        if rid and rid != (i or {}).get("responsible_id") and not await db.users.find_one({"id": rid, "is_active": {"$ne": False}}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Choose someone who still works here")
        out["responsible_id"] = rid
    if "password_id" in p:
        pid = p["password_id"] or None
        if pid and pid != (i or {}).get("password_id"):
            if not has_permission(user, "password_manager"):
                raise HTTPException(status_code=403, detail="Linking a login needs access to the Password Manager")
            from routes_passwords import _scope_q
            sq = _scope_q(user)
            if not await db.password_entries.find_one({"$and": [{"id": pid}, sq]} if sq else {"id": pid}, {"_id": 0, "id": 1}):
                raise HTTPException(status_code=404, detail="That login isn't in your Password Manager")
        out["password_id"] = pid
    if "subscription_id" in p:
        sid = p["subscription_id"] or None
        if sid and not await db.subscriptions.find_one({"id": sid}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="That subscription isn't there any more")
        out["subscription_id"] = sid
    if "runs_on" in p:
        host = p["runs_on"] or None
        if host and host != (i or {}).get("runs_on"):
            x = await _item(user, host)
            if x["kind"] not in ("server", "hosting") or (i and x["id"] == i["id"]):
                raise HTTPException(status_code=400, detail="Choose the server or hosting plan the site sits on")
        out["runs_on"] = host
    for k, lo, hi in (("cpus", 1, 1024), ("ram_mb", 64, 1e8), ("disk_mb", 64, 1e10)):
        if k in p:
            if p[k] is not None and not lo <= p[k] <= hi:
                raise HTTPException(status_code=400, detail="That size isn't right")
            out[k] = p[k]
    if kind == "domain" and ({"watch", "site_url", "keyword"} & set(p)):
        old = (i or {}).get("site") or {}
        url, typed = old.get("url") or (f"https://{i['name']}/" if i else ""), (p.get("site_url") or "").strip()
        if typed:
            try:
                url = probes.clean_url(typed)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
        site = dict(old) if url == old.get("url") else {}          # a new address starts with a clean slate
        site.update(url=url, watch=p["watch"] if p.get("watch") is not None else old.get("watch", True), keyword=(p["keyword"] or "").strip()[:80] if "keyword" in p else old.get("keyword", ""))
        out["site"] = site
    if kind in ("server", "hosting"):
        if "backup_hours" in p:
            hrs = p["backup_hours"]
            if hrs and not 1 <= hrs <= 2208:
                raise HTTPException(status_code=400, detail="Backups run every 1 hour to 3 months")
            out["backup.every_hours"] = hrs or None
            out["backup.since"] = ((i or {}).get("backup") or {}).get("since") or core.now_iso()
        if "backup_where" in p:
            out["backup.where"] = (p["backup_where"] or "").strip()[:120]
        if "disk_pct" in p and not (i or {}).get("agent_on"):
            if p["disk_pct"] is not None and not 0 <= p["disk_pct"] <= 100:
                raise HTTPException(status_code=400, detail="How full is a number from 0 to 100")
            out["usage.disk"] = p["disk_pct"]
    return out


def _nest(flat: dict) -> dict:
    """{'backup.where': x} → {'backup': {'where': x}} (for new items; updates use the dotted names as they are)."""
    out: Dict[str, Any] = {}
    for k, v in flat.items():
        a, _, b = k.partition(".")
        if b:
            out.setdefault(a, {})[b] = v
        else:
            out[k] = v
    return out


@router.post("/infra/items")
async def add_item(body: ItemIn, user: dict = Depends(get_current_user)):
    """Add a domain or website (its name is enough: the rest is looked up), a hosting plan, a server or another renewing service."""
    _manage(user)
    if body.kind not in rules.KINDS:
        raise HTTPException(status_code=400, detail="kind is domain, hosting, server or other")
    flat = await _fields(body, user, None)
    i: Dict[str, Any] = {"id": core.new_id(), "kind": body.kind, "status": "active", "client_id": None, "branch_id": None, "responsible_id": user["id"] if not user.get("is_agent") else None, "provider": "",
                         "provider_name": "", "paid_by": "us", "currency": "INR", "cycle_months": 12, "auto_renew": None, "renewals": [], "own": [], "notes": "", "created_at": core.now_iso(),
                         "created_by": user["id"], "added_by": user["name"]}
    if body.kind == "domain":
        try:
            name = probes.clean_host(body.name or "").removeprefix("www.")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        have = await db.infra_items.find_one({"kind": "domain", "name": name}, {"_id": 0})
        if have:
            raise HTTPException(status_code=409, detail=f"{name} is already in the list" + ("" if await core.can_see(user, have) else ", in another location"))
        i.update(name=name, subdomain=probes.on_platform(name) or probes.registrable(name) != name, site={"url": f"https://{name}/", "watch": True, "keyword": ""})
        if flat.get("site") and not flat["site"].get("url"):
            flat["site"]["url"] = i["site"]["url"]
    elif "name" not in flat:
        raise HTTPException(status_code=400, detail="Give it a name, for example “n8n server” or “Hostinger Business”")
    i.update(_nest(flat))
    await db.infra_items.insert_one(dict(i))
    await core.log(i["id"], f"Added by {user['name']}", "note", user["name"])
    await log_activity(user, "infra_added", "infra", i["id"], f"{rules.KINDS[i['kind']]}: {i['name']}")
    if i["kind"] == "domain":
        core.later(core.check_item(i["id"]))
    else:
        await refresh(i["id"])
    return await get_item(i["id"], user)


@router.put("/infra/items/{iid}")
async def change_item(iid: str, body: ItemIn, user: dict = Depends(get_current_user)):
    """Change what was typed in. Facts that come from a connected provider (dates, auto-renew, state) stay the provider's."""
    _manage(user)
    i = await _item(user, iid)
    if body.kind and body.kind != i["kind"]:
        raise HTTPException(status_code=400, detail="Add it again as the other kind instead")
    if i["kind"] == "domain" and body.name and body.name.strip().lower().removeprefix("www.") != i["name"]:
        raise HTTPException(status_code=400, detail="A domain can't be renamed. Add the new one, then delete this one.")
    sets = await _fields(body, user, i)
    if i.get("account_id"):
        for k in core.FACTS:
            sets.pop(k, None)
        mine = {k for k in sets if k in core.SYNCED and sets[k] != i.get(k)} | ({"backup"} if "backup.every_hours" in sets else set())
        if mine:
            sets["own"] = sorted(set(i.get("own") or []) | mine)
    if not sets:
        return await get_item(iid, user)
    sets.update(updated_at=core.now_iso(), updated_by=user["id"])
    if any(k.startswith("backup.") for k in sets) and i.get("backup") is None:
        await db.infra_items.update_one({"id": iid}, {"$set": {"backup": {}}})
    if "usage.disk" in sets and i.get("usage") is None:
        await db.infra_items.update_one({"id": iid}, {"$set": {"usage": {}}})
    await db.infra_items.update_one({"id": iid}, {"$set": sets})
    if sets.get("renews_on") and i.get("subscription_id"):
        await db.subscriptions.update_one({"id": i["subscription_id"]}, {"$set": {"next_renewal_date": sets["renews_on"]}})
    await log_activity(user, "infra_updated", "infra", iid, i["name"])
    if i["kind"] == "domain" and (sets.get("site") or {}).get("watch") and sets["site"].get("url") != (i.get("site") or {}).get("url"):
        core.later(core.check_item(iid))
    await refresh(iid)
    return await get_item(iid, user)


@router.post("/infra/items/{iid}/check")
async def check_now(iid: str, user: dict = Depends(get_current_user)):
    """Check it now. A domain or website: is it up, SSL, DNS, the registry and its protections. Anything from a connected
    provider: read the provider again. Takes up to 20 seconds."""
    i = await _item(user, iid)
    if i["kind"] != "domain":
        if i.get("account_id"):                                   # its provider knows: read the account again (at most every 2 minutes)
            acc = await db.infra_accounts.find_one({"id": i["account_id"]}, {"_id": 0, "last_try_at": 1})
            if not core.busy((acc or {}).get("last_try_at"), 0 if probes.RIG else 2):
                await asyncio.wait({core.later(core.sync_account(i["account_id"]))}, timeout=20)
        await refresh(iid)
        return await get_item(iid, user)
    last = i.get("checked_at")
    if last and (utc_now() - datetime.fromisoformat(last)).total_seconds() < (0 if probes.RIG else 20):
        return await get_item(iid, user)
    await core.check_item(iid, asked=True)
    return await get_item(iid, user)


class RenewedIn(BaseModel):
    renews_on: Optional[str] = None            # the new date; empty: one more period
    cost: Optional[float] = None
    note: Optional[str] = ""
    ledger: bool = False                       # also add the cost to Finance → Ledger


@router.post("/infra/items/{iid}/renewed")
async def renewed(iid: str, body: RenewedIn, user: dict = Depends(get_current_user)):
    """It has been renewed: move the date on, keep the price, and (if asked) add the cost to the ledger."""
    _manage(user)
    i = await _item(user, iid)
    old = i.get("renews_on")
    new = _date(body.renews_on, "The new date")
    if not new:
        base = date.fromisoformat(old) if old else today_ist()
        k = base.month - 1 + (i.get("cycle_months") or 12)
        y, m = base.year + k // 12, k % 12 + 1
        last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
        new = date(y, m, min(base.day, last)).isoformat()
    if old and new <= old:
        raise HTTPException(status_code=400, detail=f"The new date must be after {rules.when(date.fromisoformat(old))}")
    if body.cost is not None and not 0 <= body.cost <= 1e9:
        raise HTTPException(status_code=400, detail="That amount isn't right")
    cost = body.cost if body.cost is not None else i.get("cost")
    tx = None
    if body.ledger:
        if user.get("role") not in ("super_admin", "admin", "finance") or not has_permission(user, "finance.ledger"):
            raise HTTPException(status_code=403, detail="Adding to the ledger needs Finance access")
        if not cost:
            raise HTTPException(status_code=400, detail="Type what it cost to add it to the ledger")
        cur = i.get("currency") or "INR"
        tx = {"id": core.new_id(), "type": "expense", "date": today_ist().isoformat(), "amount": round(core.inr(cost, cur), 2), "category": "tools",
              "description": f"{i['name']} renewed until {rules.when(date.fromisoformat(new))}" + (f" ({rules.money(cost, cur)})" if cur != "INR" else ""), "client_id": i.get("client_id"),
              "project_id": None, "invoice_ref": "", "payment_method": "card", "campaign_id": None, "ai_tool": None, "source": "infra", "currency": "INR", "branch_id": i.get("branch_id"),
              "subscription_id": i.get("subscription_id"), "created_by": user["id"], "created_at": core.now_iso()}
        await db.transactions.insert_one(dict(tx))
        await log_activity(user, "transaction_created", "transaction", tx["id"], f"expense ₹{tx['amount']}")
    row = {"id": core.new_id(), "at": core.now_iso(), "by": user["name"], "from": old, "to": new, "cost": cost, "currency": i.get("currency") or "INR", "note": (body.note or "").strip()[:200],
           "source": "person", "transaction_id": tx["id"] if tx else None}
    await db.infra_items.update_one({"id": iid}, {"$set": {"renews_on": new, "bills_on": None, **({"cost": round(cost, 2)} if cost is not None else {})}, "$push": {"renewals": row}})
    if i.get("subscription_id"):
        await db.subscriptions.update_one({"id": i["subscription_id"]}, {"$set": {"next_renewal_date": new}})
    await core.log(iid, f"Renewed until {rules.when(date.fromisoformat(new))}", "renewed", user["name"])
    await log_activity(user, "infra_renewed", "infra", iid, f"{i['name']} until {new}")
    await refresh(iid)
    return await get_item(iid, user)


class BackupIn(BaseModel):
    ok: bool = True
    size_mb: Optional[float] = None
    note: Optional[str] = ""


@router.post("/infra/items/{iid}/backup")
async def log_backup(iid: str, body: BackupIn, user: dict = Depends(get_current_user)):
    """Write down a backup that was made (or that failed)."""
    _manage(user)
    i = await _item(user, iid)
    if i["kind"] not in ("server", "hosting"):
        raise HTTPException(status_code=400, detail="Backups belong to servers and hosting plans")
    await core.take_backup(i, body.ok, "by hand", body.size_mb, (body.note or "").strip(), by=user["name"])
    return await get_item(iid, user)


class TestIn(BaseModel):
    on: Optional[str] = None
    ok: bool = True
    note: Optional[str] = ""


@router.post("/infra/items/{iid}/restore-test")
async def restore_test(iid: str, body: TestIn, user: dict = Depends(get_current_user)):
    """A backup was restored somewhere to see that it works."""
    _manage(user)
    i = await _item(user, iid)
    on = _date(body.on, "The day") or today_ist().isoformat()
    if on > today_ist().isoformat():
        raise HTTPException(status_code=400, detail="That day hasn't come yet")
    if i.get("backup") is None:
        await db.infra_items.update_one({"id": iid}, {"$set": {"backup": {}}})
    note = (body.note or "").strip()[:200]
    await db.infra_items.update_one({"id": iid}, {"$set": {"backup.restore_test": {"on": on, "ok": body.ok, "note": note, "by": user["name"]} if body.ok else None}})
    await core.log(iid, f"Restore tried on {rules.when(date.fromisoformat(on))}: {'it works' if body.ok else 'it did not work'}{f'. {note}' if note else ''}", "backup" if body.ok else "alert", user["name"])
    await refresh(iid)
    return await get_item(iid, user)


class ConfirmIn(BaseModel):
    key: str
    ok: bool = True


@router.post("/infra/items/{iid}/confirm")
async def confirm(iid: str, body: ConfirmIn, user: dict = Depends(get_current_user)):
    """Tick off something only a person can know: who has access, the owner's contact details, the card on file."""
    _manage(user)
    await _item(user, iid)
    if body.key not in CONFIRM:
        raise HTTPException(status_code=400, detail=f"key is one of {', '.join(CONFIRM)}")
    await db.infra_items.update_one({"id": iid}, {"$set": {f"confirmed.{body.key}": {"at": core.now_iso(), "by": user["name"]} if body.ok else None}})
    if body.ok:
        await core.log(iid, CONFIRM[body.key], "ok", user["name"])
    return await get_item(iid, user)


class MuteIn(BaseModel):
    service: str
    watch: bool = False


@router.post("/infra/items/{iid}/service")
async def watch_service(iid: str, body: MuteIn, user: dict = Depends(get_current_user)):
    """Stop (or start again) alerting when one service on a server isn't running, because it's meant to be off."""
    _manage(user)
    await _item(user, iid)
    name = body.service.strip()[:60]
    await db.infra_items.update_one({"id": iid}, {"$pull": {"muted": name}} if body.watch else {"$addToSet": {"muted": name}})
    await core.log(iid, f"{name} is {'watched again' if body.watch else 'not watched any more'}", "note", user["name"])
    await refresh(iid)
    return await get_item(iid, user)


# ───────────────────────── alerts ─────────────────────────
@router.get("/infra/alerts")
async def list_alerts(state: str = Query("open", pattern="^(open|resolved)$"), user: dict = Depends(get_current_user)):
    """Alerts for the items you can see: open (the serious ones first), or solved ones from the last two years."""
    now = utc_now()
    items = await _visible(user)
    rows = await _alerts_for(user, items, state, now)
    return {"alerts": rows, "count": len(rows)}


class AlertIn(BaseModel):
    action: str                                # take | release | snooze | done
    days: Optional[int] = None                 # snooze


@router.post("/infra/alerts/{aid}")
async def handle_alert(aid: str, body: AlertIn, user: dict = Depends(get_current_user)):
    """take: you're on it. release: hand it back. snooze: quiet for 1–90 days. done: solved, or it was us."""
    _manage(user)
    a = await db.infra_alerts.find_one({"id": aid}, {"_id": 0})
    if not a or a["status"] == "resolved":
        raise HTTPException(status_code=404, detail="That alert is already closed")
    if a.get("item_id"):
        await _item(user, a["item_id"])
    else:
        _company_wide(user)
    now = utc_now()
    if body.action == "take":
        sets = {"status": "ack", "ack_by": user["id"], "ack_by_name": user["name"], "ack_at": now.isoformat(), "snoozed_until": None}
        said = f"{user['name']} is on it: {a['title']}"
    elif body.action == "release":
        sets, said = {"status": "open", "ack_by": None, "ack_by_name": None, "ack_at": None}, ""
    elif body.action == "snooze":
        n = body.days or 1
        if not 1 <= n <= 90:
            raise HTTPException(status_code=400, detail="Snooze for 1 to 90 days")
        sets = {"status": "open", "snoozed_until": (now + timedelta(days=n)).isoformat()}
        said = f"Snoozed for {rules.many(n, 'day')}: {a['title']}"
    elif body.action == "done":
        if not a.get("sticky") and a.get("item_id"):                       # still true? then closing it would only bring it back
            i = await refresh(a["item_id"])
            still = await db.infra_alerts.find_one({"id": aid}, {"_id": 0, "status": 1})
            if still and still["status"] != "resolved":
                raise HTTPException(status_code=400, detail=f"It's still happening, so it stays open. Fix it first, or snooze it. ({i['name']})" if i else "It's still happening")
            return {"ok": True}
        sets, said = {"status": "resolved", "resolved_at": now.isoformat(), "resolved_by": user["name"], "live": False}, f"Closed: {a['title']}"
    else:
        raise HTTPException(status_code=400, detail="action is take, release, snooze or done")
    await db.infra_alerts.update_one({"id": aid}, {"$set": sets})
    if body.action != "release":
        await core.clear_bell(a)
    if a.get("item_id"):
        if said:
            await core.log(a["item_id"], said, "note", user["name"])
        await refresh(a["item_id"])
    return {"ok": True, "alert": _alert_out({**a, **sets}, now)}


# ───────────────────────── things we could add ─────────────────────────
FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.in", "yahoo.co.in", "hotmail.com", "outlook.com", "live.com", "icloud.com", "rediffmail.com", "protonmail.com", "proton.me", "zoho.com",
             "aol.com", "example.com"}
HOST_WORDS = re.compile(r"hosting|hostinger|\bvps\b|\bserver\b|domain|godaddy|bigrock|namecheap|cloudflare|digital ?ocean|\bssl\b|cpanel|google workspace|zoho mail|business email|\bn8n\b", re.I)


async def _suggest(user: dict, s: dict) -> List[dict]:
    """What the app already knows about but doesn't track: clients' domains, sites found on our servers, subscriptions in Finance."""
    have = await db.infra_items.find({}, {"_id": 0, "kind": 1, "name": 1, "client_id": 1, "subscription_id": 1, "provider_name": 1, "cost": 1}).to_list(5000)
    names = {x["name"] for x in have if x["kind"] == "domain"}
    subs_have = {x.get("subscription_id") for x in have}
    hosted = {x.get("client_id") for x in have if x["kind"] == "hosting"}
    hidden, out, seen = set(s.get("hidden") or []), [], set()

    def add(key: str, **f):
        if key not in hidden and key not in seen:
            seen.add(key)
            out.append({"key": key, **f})

    from permissions import scoped_client_ids
    scope = await scoped_client_ids(user)
    cq: Dict[str, Any] = {"status": {"$ne": "churned"}}
    if scope is not None:
        cq["id"] = {"$in": scope}
    for x in await _visible(user, {"kind": {"$in": ["server", "hosting"]}}):
        for n in ((x.get("report") or {}).get("sites") or []) + (x.get("sites") or []):
            n = n.removeprefix("www.")
            if n not in names and probes.HOST_RE.match(n):
                add(f"site:{n}", kind="domain", name=n, why=f"Found on {x['name']}", runs_on=x["id"], client_id=x.get("client_id"), client_name=x.get("client_name"))
    async for c in db.clients.find(cq, {"_id": 0, "id": 1, "name": 1, "contacts": 1, "domain_hosting": 1}):
        dh = c.get("domain_hosting") or {}
        mails = [str((p or {}).get("email") or "").lower().split("@")[-1] for p in c.get("contacts") or [] if isinstance(p, dict) and "@" in str((p or {}).get("email") or "")]
        doms = [d for d in dict.fromkeys(mails) if d not in FREE_MAIL and probes.HOST_RE.match(d) and not d.endswith((".test", ".local"))]
        if doms and probes.registrable(doms[0]) not in names:
            add(f"client:{c['id']}", kind="domain", name=probes.registrable(doms[0]), why=f"From {c['name']}'s email address", client_id=c["id"], client_name=c["name"],
                provider_name=dh.get("registrar") or "", renews_on=dh.get("domain_expiry") or None)
        if dh.get("host") and dh.get("hosting_expiry") and c["id"] not in hosted:
            add(f"host:{c['id']}", kind="hosting", name=f"{c['name']} hosting", why="From the client's record", client_id=c["id"], client_name=c["name"], provider_name=dh["host"], renews_on=dh["hosting_expiry"])
    if has_permission(user, "finance.subscriptions") and branch_scope(user) is None:
        async for x in db.subscriptions.find({"status": "active"}, {"_id": 0}):
            text = f"{x.get('name', '')} {x.get('vendor', '')} {x.get('category', '')}"
            if x["id"] in subs_have or not HOST_WORDS.search(text):
                continue
            low = text.lower()
            kind = "server" if re.search(r"\bvps\b|\bserver\b|droplet|\bn8n\b", low) else "other" if re.search(r"domain|workspace|mail|\bssl\b", low) else "hosting"
            add(f"sub:{x['id']}", kind=kind, name=x["name"], why="From Finance → Subscriptions", provider_name=x.get("vendor") or "", renews_on=x.get("next_renewal_date"), cost=x.get("cost"),
                cycle_months={"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}.get(x.get("billing_cycle"), 12), subscription_id=x["id"])
    return out


@router.get("/infra/suggestions")
async def suggestions(user: dict = Depends(get_current_user)):
    """Domains, sites and subscriptions the app already knows about that aren't tracked yet."""
    _manage(user)
    return {"suggestions": await _suggest(user, await settings())}


class PickIn(BaseModel):
    keys: List[str]
    hide: bool = False                         # don't suggest these again


@router.post("/infra/suggestions")
async def add_suggestions(body: PickIn, user: dict = Depends(get_current_user)):
    """Add the chosen suggestions, or hide them."""
    _manage(user)
    s = await settings()
    rows = {x["key"]: x for x in await _suggest(user, s)}
    if body.hide:
        _company_wide(user)
        await db.settings.update_one({"id": "infra"}, {"$addToSet": {"hidden": {"$each": [k for k in body.keys if k in rows][:500]}}}, upsert=True)
        return {"hidden": len(body.keys)}
    added, failed = [], []
    for k in body.keys[:100]:
        x = rows.get(k)
        if not x:
            continue
        f = {n: x[n] for n in ("kind", "name", "client_id", "provider_name", "renews_on", "cost", "cycle_months", "subscription_id", "runs_on") if x.get(n) is not None}
        try:
            made = await add_item(ItemIn(**f), user)
            added.append(made["id"])
        except HTTPException as e:
            failed.append({"name": x["name"], "why": e.detail})
    return {"added": len(added), "ids": added, "failed": failed}


# ───────────────────────── provider accounts ─────────────────────────
def _account_out(a: dict) -> dict:
    return {**{k: a.get(k) for k in ("id", "provider", "name", "hint", "error", "last_ok_at", "last_try_at", "items", "last_result", "paused", "import_new", "expires_on", "responsible_id",
                                     "created_at", "created_by_name")}, "syncing": core.busy(a.get("syncing_since"), 10), "label": providers.PROVIDERS[a["provider"]]["label"]}


@router.get("/infra/connections")
async def connections(request: Request, user: dict = Depends(get_current_user)):
    """Provider accounts, webhooks and alert settings (tokens and secrets are never returned)."""
    from ai_connector import base_url
    base = await base_url(request)
    wide = branch_scope(user) is None and has_permission(user, "infra.manage")
    if wide:
        await core.remember_base(base)
    accounts = [_account_out(a) for a in await db.infra_accounts.find({}, {"_id": 0}).sort("created_at", 1).to_list(100)] if wide else []
    hooks = [{k: x.get(k) for k in ("id", "name", "url", "events", "active", "last_at", "last_status", "last_error", "sent", "failed", "created_at")}
             for x in await db.infra_hooks.find({}, {"_id": 0}).sort("created_at", 1).to_list(50)] if wide else []
    s = await settings()
    return {"can_connect": wide, "accounts": accounts, "hooks": hooks, "providers": [{"key": k, **v} for k, v in providers.PROVIDERS.items()],
            "settings": {k: s[k] for k in rules.DEFAULTS}, "base_url": base, "agents": await _ai_access(user) if wide else None}


async def _ai_access(user: dict) -> dict:
    """Which AI connections can open Domains & hosting (Settings → AI looks after them)."""
    from ai_connector import conn_settings, today_ist as today_s
    st, out = await conn_settings(), []
    runners = {u["id"]: u for u in await db.users.find({"is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0}).to_list(20000)}
    async for c in db.ai_connections.find({"status": "active"}, {"_id": 0}):
        r = runners.get(c.get("run_as_user_id"))
        if not r or not has_permission(r, "infra") or (c.get("areas") and "infra" not in c["areas"]) or (c.get("expires_on") and c["expires_on"] < today_s()):
            continue
        out.append({"id": c["id"], "name": c["name"], "access": c.get("access", "read"), "only_here": c.get("areas") == ["infra"], "last_used_at": c.get("last_used_at")})
    return {"enabled": st["enabled"], "connections": out, "can_manage": has_permission(user, "ai_settings")}


class AccountIn(BaseModel):
    provider: Optional[str] = None
    name: Optional[str] = None
    token: Optional[str] = None
    import_new: Optional[bool] = None
    paused: Optional[bool] = None
    expires_on: Optional[str] = None           # when the token ends, to be reminded in time
    responsible_id: Optional[str] = None       # looks after what this account adds


async def _good_token(provider: str, token: str) -> str:
    t = (token or "").strip()
    if not providers.TOKEN_RE.match(t):
        raise HTTPException(status_code=400, detail="That doesn't look like a token. Copy all of it, without spaces.")
    try:
        await providers.test_token(provider, t)
    except providers.ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return t


@router.post("/infra/accounts")
async def add_account(body: AccountIn, user: dict = Depends(get_current_user)):
    """Connect a provider account. The token is tried first, then encrypted."""
    _company_wide(user)
    if body.provider not in providers.PROVIDERS:
        raise HTTPException(status_code=400, detail=f"provider is one of {', '.join(providers.PROVIDERS)}")
    t = await _good_token(body.provider, body.token or "")
    label = providers.PROVIDERS[body.provider]["label"]
    acc = {"id": core.new_id(), "provider": body.provider, "name": " ".join((body.name or "").split())[:60] or label, "token_enc": encrypt_secret(t), "hint": t[-4:], "error": "",
           "import_new": body.import_new is not False, "paused": False, "expires_on": _date(body.expires_on, "The token's end date"), "responsible_id": body.responsible_id or user["id"],
           "created_at": core.now_iso(), "created_by": user["id"], "created_by_name": user["name"], "items": 0, "syncing_since": core.now_iso()}
    await db.infra_accounts.insert_one(dict(acc))
    await log_activity(user, "infra_account_connected", "infra", acc["id"], f"{acc['name']} ({label})")
    core.later(core.sync_account(acc["id"]))
    return _account_out(acc)


async def _account(aid: str) -> dict:
    a = await db.infra_accounts.find_one({"id": aid}, {"_id": 0})
    if not a:
        raise HTTPException(status_code=404, detail="That account isn't connected any more")
    return a


@router.put("/infra/accounts/{aid}")
async def change_account(aid: str, body: AccountIn, user: dict = Depends(get_current_user)):
    """Rename it, pause it, or give it a new token."""
    _company_wide(user)
    a = await _account(aid)
    p, sets = body.model_dump(exclude_unset=True), {}
    if p.get("name"):
        sets["name"] = " ".join(p["name"].split())[:60]
    for k in ("import_new", "paused"):
        if p.get(k) is not None:
            sets[k] = p[k]
    if "expires_on" in p:
        sets["expires_on"] = _date(p["expires_on"], "The token's end date")
    if "responsible_id" in p:
        sets["responsible_id"] = p["responsible_id"] or None
    if p.get("token"):
        t = await _good_token(a["provider"], p["token"])
        sets.update(token_enc=encrypt_secret(t), hint=t[-4:], error="")
    if sets:
        await db.infra_accounts.update_one({"id": aid}, {"$set": sets})
        await log_activity(user, "infra_account_updated", "infra", aid, a["name"])
    if p.get("token"):
        core.later(core.sync_account(aid))
    return _account_out({**a, **sets})


@router.post("/infra/accounts/{aid}/sync")
async def sync_now(aid: str, user: dict = Depends(get_current_user)):
    """Read the provider account now."""
    _company_wide(user)
    a = await _account(aid)
    if a.get("paused"):
        raise HTTPException(status_code=400, detail="This account is paused")
    r = await core.sync_account(aid)
    if r.get("busy"):
        return {**_account_out(await _account(aid)), "message": "It's syncing already"}
    a = await _account(aid)
    n = a.get("last_result") or {}
    return {**_account_out(a), "message": a["error"] or f"{rules.many((n.get('added') or 0), 'new item')}, {(n.get('updated') or 0)} brought up to date"}


@router.delete("/infra/accounts/{aid}")
async def remove_account(aid: str, user: dict = Depends(get_current_user)):
    """Disconnect: the token is erased. What it added stays, and is then kept up to date by hand."""
    _company_wide(user)
    a = await _account(aid)
    await db.infra_accounts.delete_one({"id": aid})
    ids = [x["id"] for x in await db.infra_items.find({"account_id": aid}, {"_id": 0, "id": 1}).to_list(5000)]
    await db.infra_items.update_many({"account_id": aid}, {"$set": {"account_id": None, "external_id": None}, "$unset": {"provider_info.missing": ""}})
    await core.clear_bell(*await db.infra_alerts.find({"account_id": aid}, {"_id": 0}).to_list(20))
    await db.infra_alerts.delete_many({"account_id": aid})
    for x in ids:
        await refresh(x)
    await log_activity(user, "infra_account_removed", "infra", aid, a["name"])
    return {"ok": True, "message": f"{a['name']} is disconnected. {rules.many(len(ids), 'item')} stay in the list."}


# ───────────────────────── webhooks and alert settings ─────────────────────────
class HookIn(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    events: Optional[str] = None               # all | critical
    active: Optional[bool] = None


async def _hook_url(url: str) -> str:
    u = (url or "").strip()[:500]
    if not await probes.public_url(u):
        raise HTTPException(status_code=400, detail="Use a public https:// address, like the one on an n8n Webhook node")
    return u


@router.post("/infra/hooks")
async def add_hook(body: HookIn, user: dict = Depends(get_current_user)):
    """Send every alert to an address as signed JSON. The signing secret is shown once."""
    _company_wide(user)
    import secrets
    if await db.infra_hooks.count_documents({}) >= 20:
        raise HTTPException(status_code=400, detail="20 webhooks is the most")
    url, secret = await _hook_url(body.url or ""), "whk_" + secrets.token_urlsafe(24)
    hook = {"id": core.new_id(), "name": " ".join((body.name or "").split())[:60] or "Webhook", "url": url, "events": body.events if body.events in ("all", "critical") else "all", "active": True,
            "secret_enc": encrypt_secret(secret), "sent": 0, "failed": 0, "last_at": None, "last_status": None, "last_error": "", "created_at": core.now_iso(), "created_by": user["id"]}
    await db.infra_hooks.insert_one(dict(hook))
    await log_activity(user, "infra_webhook_added", "infra", hook["id"], hook["name"])
    return {**{k: hook[k] for k in ("id", "name", "url", "events", "active")}, "secret": secret}


@router.put("/infra/hooks/{hid}")
async def change_hook(hid: str, body: HookIn, user: dict = Depends(get_current_user)):
    """Change where it goes, what it gets, or switch it off."""
    _company_wide(user)
    if not await db.infra_hooks.find_one({"id": hid}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="That webhook isn't there any more")
    p, sets = body.model_dump(exclude_unset=True), {}
    if p.get("name"):
        sets["name"] = " ".join(p["name"].split())[:60]
    if p.get("url"):
        sets["url"] = await _hook_url(p["url"])
    if p.get("events") in ("all", "critical"):
        sets["events"] = p["events"]
    if p.get("active") is not None:
        sets["active"] = p["active"]
    if sets:
        await db.infra_hooks.update_one({"id": hid}, {"$set": sets})
    return {"ok": True}


@router.post("/infra/hooks/{hid}/test")
async def test_hook(hid: str, user: dict = Depends(get_current_user)):
    """Send a made-up alert to see that it arrives."""
    _company_wide(user)
    hook = await db.infra_hooks.find_one({"id": hid}, {"_id": 0})
    if not hook:
        raise HTTPException(status_code=404, detail="That webhook isn't there any more")
    s = await settings()
    a = {"id": "test", "key": "test", "level": "info", "title": "Test from dotindot", "detail": "Alerts for domains, hosting and servers will arrive like this.", "status": "open", "opened_at": core.now_iso()}
    return await core.post_hook(hook, core.hook_payload(a, None, "test", s))


@router.delete("/infra/hooks/{hid}")
async def remove_hook(hid: str, user: dict = Depends(get_current_user)):
    _company_wide(user)
    await db.infra_hooks.delete_one({"id": hid})
    await log_activity(user, "infra_webhook_removed", "infra", hid, "")
    return {"ok": True}


class SettingsIn(BaseModel):
    renew_days: Optional[List[int]] = None
    disk_warn: Optional[int] = None
    disk_bad: Optional[int] = None
    hot: Optional[int] = None
    silent_minutes: Optional[int] = None
    quiet: Optional[bool] = None
    quiet_from: Optional[int] = None
    quiet_to: Optional[int] = None
    email: Optional[bool] = None


@router.put("/infra/settings")
async def save_settings(body: SettingsIn, user: dict = Depends(get_current_user)):
    """When to remind about renewals, how full is too full, the quiet hours, and email for the serious ones."""
    _company_wide(user)
    p = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "renew_days" in p:
        p["renew_days"] = sorted({d for d in p["renew_days"] if 1 <= d <= 120}, reverse=True)[:8]
        if not p["renew_days"]:
            raise HTTPException(status_code=400, detail="Choose at least one reminder, from 1 to 120 days before")
    for k, lo, hi in (("disk_warn", 50, 98), ("disk_bad", 60, 99), ("hot", 50, 100), ("silent_minutes", 11, 1440), ("quiet_from", 0, 23), ("quiet_to", 0, 23)):
        if k in p and not lo <= p[k] <= hi:
            raise HTTPException(status_code=400, detail=f"Choose a number from {lo} to {hi}")
    now = await settings()
    if {**now, **p}["disk_warn"] >= {**now, **p}["disk_bad"]:
        raise HTTPException(status_code=400, detail="The warning has to come before the serious one")
    if p:
        await db.settings.update_one({"id": "infra"}, {"$set": {"id": "infra", **p}}, upsert=True)
        await log_activity(user, "infra_settings", "infra", "settings", "Alert settings")
    s = await settings()
    return {k: s[k] for k in rules.DEFAULTS}


# ───────────────────────── the server agent and backup addresses ─────────────────────────
class AgentIn(BaseModel):
    backups: Optional[str] = ""                # a folder on that server whose newest file is the last backup


@router.post("/infra/items/{iid}/agent")
async def make_agent(iid: str, body: AgentIn, request: Request, user: dict = Depends(get_current_user)):
    """The command that installs the read-only agent on a server. Its code works once, for an hour."""
    from ai_connector import base_url
    _manage(user)
    i = await _item(user, iid)
    if i["kind"] != "server":
        raise HTTPException(status_code=400, detail="The agent is for servers")
    folder = (body.backups or "").strip()
    if folder and not re.match(r"^/[\w./-]{1,200}$", folder):
        raise HTTPException(status_code=400, detail="The backup folder is a full path like /var/backups")
    code, base = await core.new_key("enrol", iid, user, minutes=60), await base_url(request)
    await log_activity(user, "infra_agent_code", "infra", iid, i["name"])
    cmd = f"curl -fsSL {base}/api/infra/agent/install.sh | sudo bash -s -- {base} {code}" + (f" --backups {folder}" if folder else "")
    return {"command": cmd, "minutes": 60, "script_url": f"{base}/api/infra/agent/install.sh", "agent_url": f"{base}/api/infra/agent/agent.sh"}


@router.delete("/infra/items/{iid}/agent")
async def drop_agent(iid: str, user: dict = Depends(get_current_user)):
    """Stop listening to this server's agent. (Remove it there with: sudo dotindot-agent --uninstall)"""
    _manage(user)
    i = await _item(user, iid)
    await db.infra_keys.delete_many({"item_id": iid, "kind": {"$in": ["agent", "enrol"]}})
    await db.infra_items.update_one({"id": iid}, {"$set": {"agent_on": False, "silent": False}, "$unset": {"report": "", "hot": ""}})
    await core.log(iid, "The server agent was disconnected", "note", user["name"])
    await log_activity(user, "infra_agent_removed", "infra", iid, i["name"])
    await refresh(iid)
    return await get_item(iid, user)


@router.post("/infra/items/{iid}/beat")
async def make_beat(iid: str, request: Request, user: dict = Depends(get_current_user)):
    """A private address a backup script calls when it's done. Making a new one stops the old one."""
    from ai_connector import base_url
    _manage(user)
    i = await _item(user, iid)
    if i["kind"] not in ("server", "hosting"):
        raise HTTPException(status_code=400, detail="Backups belong to servers and hosting plans")
    raw, base = await core.new_key("beat", iid, user), await base_url(request)
    await log_activity(user, "infra_backup_address", "infra", iid, i["name"])
    url = f"{base}/api/infra/beat/{raw}"
    return {"url": url, "ok_line": f"curl -fsS -m 20 {url}", "fail_line": f"curl -fsS -m 20 '{url}?status=fail&note=disk+full'"}


_TRIES: Dict[str, deque] = {}


def _slow_down(key: str, most: int, seconds: int) -> None:
    now, q = time.monotonic(), _TRIES.setdefault(key, deque())
    while q and now - q[0] > seconds:
        q.popleft()
    if len(q) >= most:
        raise HTTPException(status_code=429, detail="Too many tries. Wait a few minutes.")
    q.append(now)
    if len(_TRIES) > 5000:
        for k in [k for k, v in _TRIES.items() if not v or now - v[-1] > 900]:
            _TRIES.pop(k, None)


def _script(name: str) -> PlainTextResponse:
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return PlainTextResponse(f.read(), headers={"Cache-Control": "no-store"})


@router.get("/infra/agent/install.sh", include_in_schema=False)
async def install_script():
    return _script("install.sh")


@router.get("/infra/agent/agent.sh", include_in_schema=False)
async def agent_script():
    return _script("agent.sh")


class EnrolIn(BaseModel):
    code: str


@router.post("/infra/agent/enrol", include_in_schema=False)
async def enrol(body: EnrolIn, request: Request):
    """The installer swaps its one-time code for this server's own key."""
    _slow_down(f"enrol-{client_ip(request)}", 10, 600)
    k = await db.infra_keys.find_one_and_delete({"kind": "enrol", "hash": core.h(body.code.strip()[:200])})
    if not k or (k.get("expires_at") or "") < core.now_iso():
        raise HTTPException(status_code=403, detail="That code isn't valid any more")
    i = await load(k["item_id"])
    if not i:
        raise HTTPException(status_code=403, detail="That server was removed from dotindot")
    raw = await core.new_key("agent", i["id"], {"id": k.get("created_by")})
    return PlainTextResponse(raw, headers={"Cache-Control": "no-store"})


@router.post("/infra/agent/report", include_in_schema=False)
async def report(request: Request):
    """A server's own report, sent with its own key. Nothing is ever sent back but 'ok'."""
    auth = request.headers.get("authorization") or ""
    raw = auth[7:].strip() if auth.startswith("Bearer srv_") else ""
    k = await db.infra_keys.find_one({"kind": "agent", "hash": core.h(raw)}, {"_id": 0}) if raw else None
    if not k:
        _slow_down(f"report-{client_ip(request)}", 30, 600)
        raise HTTPException(status_code=401, detail="Unknown server key")
    _slow_down(f"srv-{k['id']}", 30, 600)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > 64 * 1024:
            raise HTTPException(status_code=413, detail="That report is too big")
    try:
        data = probes.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="That report couldn't be read")
    i = await load(k["item_id"])
    if not i:
        raise HTTPException(status_code=401, detail="Unknown server key")
    await db.infra_keys.update_one({"id": k["id"]}, {"$set": {"last_at": core.now_iso()}})
    await core.take_report(i, data, client_ip(request))
    return PlainTextResponse("ok")


@router.api_route("/infra/beat/{token}", methods=["GET", "POST"], include_in_schema=False)
async def beat(token: str, request: Request, status: str = "ok", size_mb: Optional[float] = None, note: str = ""):
    """A backup script says it's done (or that it failed)."""
    k = await db.infra_keys.find_one({"kind": "beat", "hash": core.h(token[:200])}, {"_id": 0})
    if not k:
        _slow_down(f"beat-{client_ip(request)}", 30, 600)
        raise HTTPException(status_code=404, detail="This backup address isn't valid any more")
    _slow_down(f"bk-{k['id']}", 60, 600)
    i = await load(k["item_id"])
    if not i:
        raise HTTPException(status_code=404, detail="This backup address isn't valid any more")
    await db.infra_keys.update_one({"id": k["id"]}, {"$set": {"last_at": core.now_iso()}})
    good = status.lower() not in ("fail", "failed", "error", "0", "false")
    size = size_mb if size_mb is not None and 0 <= size_mb <= 1e9 else None
    await core.take_backup(i, good, "the backup address", size, re.sub(r"[\x00-\x1f<>]", "", note)[:200])
    return PlainTextResponse("ok")


# ───────────────────────── used elsewhere ─────────────────────────
@router.post("/infra/run")
async def run_now(job: str = Query("watch", pattern="^(watch|daily|sync)$"), user: dict = Depends(get_current_user)):
    """Super admins can run a job now: watch (websites and servers, normally every 5 minutes), daily or sync (hourly)."""
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can run this by hand")
    if job == "watch":
        return await core.run_watch(0.05 if probes.RIG else 45)
    return await (core.run_daily() if job == "daily" else core.run_sync())


async def calendar_rows(user: dict, since: str, until: str) -> List[dict]:
    """Renewals for the person's phone calendar."""
    if not has_permission(user, "infra"):
        return []
    return await _visible(user, {"status": "active", "renews_on": {"$gte": since, "$lte": until}})
