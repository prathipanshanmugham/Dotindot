"""Reports → Clients & delivery: "Domains, hosting & servers" — a register of everything that renews, with its health,
for reviews and audits. Same report shape as the others (charts drawn by the app and by the PDF export)."""
from datetime import date, timedelta
from typing import Dict

import infra_core as core
import infra_rules as rules
from database import db
from infra_checks import today_ist, utc_now
from permissions import has_permission

INFRA_TEMPLATES = {
    "hosting": {"name": "Domains, Hosting & Servers",
                "description": "Every domain, hosting plan and server: what renews when and what it costs, uptime, SSL, backups and the security score, with what to fix.",
                "roles": ("admin", "finance", "pm"), "perm": "infra"},
}


async def tpl_hosting(date_from, date_to, branch_ids=None, user=None):
    from routes_infra import _visible
    now, today = utc_now(), today_ist()
    items = [i for i in await _visible(user, {"status": "active"}) if not branch_ids or i.get("location_id") in branch_ids]
    start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
    ids = [i["id"] for i in items]
    ups = {}
    async for d in db.infra_days.find({"item_id": {"$in": ids}, "kind": "web", "day": {"$gte": date_from, "$lte": date_to}}, {"_id": 0}):
        u = ups.setdefault(d["item_id"], [0, 0])
        u[0] += d.get("n") or 0
        u[1] += d.get("ok") or 0
    alerts = await db.infra_alerts.find({"item_id": {"$in": ids}, "opened_at": {"$gte": date_from, "$lt": (end + timedelta(days=1)).isoformat()}}, {"_id": 0}).to_list(5000)
    s = await core.settings()
    rows, fixes, backs = [], [], [0, 0]
    ours = [i for i in items if i.get("paid_by") != "client"]
    for i in sorted(items, key=lambda i: (i.get("renews_on") or "9999", i["name"])):
        left = rules.days_to(i.get("renews_on"), now)
        checks = rules.checks(i, now, s)
        site, b = i.get("site") or {}, i.get("backup") or {}
        cl = rules.cert_left(site.get("cert"), now) if site.get("watch") else None
        u, age = ups.get(i["id"]), rules.backup_age_hours(i, now)
        if i["kind"] in ("server", "hosting") and b.get("every_hours"):
            backs[1] += 1
            backs[0] += 1 if age is not None and age <= b["every_hours"] * 1.5 and b.get("last_status") != "failed" else 0
        rows.append({"name": i["name"], "kind": rules.KINDS[i["kind"]], "client": i.get("client_name") or "Ours", "provider": i.get("provider_name") or "—",
                     "renews": rules.when(date.fromisoformat(i["renews_on"])) if i.get("renews_on") else ("Monthly" if i.get("rolling") else "—"),
                     "left": left if left is not None else "—", "auto": {True: "Yes", False: "No"}.get(i.get("auto_renew"), "—"), "yearly": round(core.yearly(i)) if i.get("cost") else None,
                     "uptime": f"{core.pct(u[1], u[0]):g}%" if u and u[0] else "—", "ssl": f"{int(cl)} days" if cl is not None else "—",
                     "backup": "—" if i["kind"] in ("domain", "other") else "Never" if age is None else f"{int(age / 24)}d ago" if age >= 48 else f"{int(age)}h ago",
                     "score": (rules.score(checks)["value"] if rules.score(checks)["value"] is not None else "—")})
        fixes += [{"name": i["name"], "check": c["title"], "why": c["why"], "fix": c["fix"], "level": "Fix now" if c["state"] == "fail" else "Improve"} for c in checks if c["state"] in ("fail", "warn")]
    # one row per problem with everything that has it: "DMARC: these seven domains" is one afternoon's work, not seven rows
    todo: Dict[tuple, dict] = {}
    for f in fixes:
        g = todo.setdefault((f["level"], f["check"]), {"level": f["level"], "check": f["check"], "fix": f["fix"], "names": [], "whys": set()})
        g["names"].append(f["name"])
        g["whys"].add(f["why"])
    fix_rows = [{"level": g["level"], "check": g["check"], "where": ", ".join(g["names"][:15]) + (f" and {len(g['names']) - 15} more" if len(g["names"]) > 15 else ""),
                 "why": next(iter(g["whys"])) if len(g["whys"]) == 1 else "", "fix": g["fix"]}
                for g in sorted(todo.values(), key=lambda g: (g["level"] != "Fix now", -len(g["names"]), g["check"]))]
    due = [i for i in ours if i.get("renews_on") and today.isoformat() <= i["renews_on"] <= (today + timedelta(days=30)).isoformat()]
    scores = [r["score"] for r in rows if isinstance(r["score"], int)]
    tot = [sum(x) for x in zip(*ups.values())] if ups else [0, 0]
    by_kind, by_prov, months = {}, {}, {}
    for i in ours:
        y = core.yearly(i)
        if y:
            by_kind[rules.KINDS[i["kind"]]] = by_kind.get(rules.KINDS[i["kind"]], 0) + y
            by_prov[i.get("provider_name") or "Not named"] = by_prov.get(i.get("provider_name") or "Not named", 0) + y
        if i.get("renews_on") and i.get("cost") and today.isoformat() <= i["renews_on"] <= (today + timedelta(days=364)).isoformat():
            months[i["renews_on"][:7]] = months.get(i["renews_on"][:7], 0) + core.inr(i["cost"], i.get("currency"))
    trend, y, m = [], today.year, today.month
    for _ in range(12):
        trend.append({"name": date(y, m, 1).strftime("%b %y"), "value": round(months.get(f"{y}-{m:02d}", 0))})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    down = sum(1 for a in alerts if a["key"] == "down")
    summary = [
        {"label": "Tracked", "value": len(items), "note": ", ".join(f"{n} {w}" for n, w in ((sum(1 for i in items if i["kind"] == k), rules.KINDS[k].lower() + "s" if k != "hosting" else "hosting plans") for k in rules.KINDS) if n)},
        {"label": "Cost in a year", "value": round(sum(core.yearly(i) for i in ours)), "money": True, "note": "What we pay; client-paid items aren't counted"},
        {"label": "Renewing in 30 days", "value": len(due), "note": rules.money(sum(core.inr(i.get("cost"), i.get("currency")) for i in due)) if due else "Nothing due", "tone": "bad" if any(not i.get("auto_renew") for i in due) else None},
        {"label": "Website uptime", "value": f"{core.pct(tot[1], tot[0]):g}%" if tot[0] else "—", "note": f"{rules.many(down, 'outage')} in the period", "tone": "bad" if down else "good" if tot[0] else None},
        {"label": "Backups on time", "value": f"{backs[0]} of {backs[1]}" if backs[1] else "—", "note": "Servers and hosting plans", "tone": "bad" if backs[0] < backs[1] else "good" if backs[1] else None},
        {"label": "Security score", "value": round(sum(scores) / len(scores)) if scores else "—", "note": "Average, out of 100", "tone": ("good" if sum(scores) / len(scores) >= 75 else "bad") if scores else None},
    ]
    charts = [
        {"type": "bar", "title": "Renewals in the next 12 months", "sub": "What we pay, in the month each one renews", "fmt": "money", "data": trend, "keys": ["value"], "names": {"value": "Renewals"}, "wide": True},
        {"type": "hbar", "title": "Cost in a year by kind", "fmt": "money", "data": [{"name": k, "value": round(v)} for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1])]},
        {"type": "hbar", "title": "Cost in a year by provider", "fmt": "money", "data": [{"name": k, "value": round(v)} for k, v in sorted(by_prov.items(), key=lambda kv: -kv[1])[:8]]},
    ]
    sections = [
        {"title": "Everything we look after", "columns": [("name", "Name", "text"), ("kind", "Kind", "text"), ("client", "Client", "text"), ("provider", "Provider", "text"), ("renews", "Renews", "text"),
                                                          ("left", "Days left", "num"), ("auto", "Auto-renew", "text"), ("yearly", "Per year", "money"), ("uptime", "Uptime", "text"), ("ssl", "SSL left", "text"),
                                                          ("backup", "Last backup", "text"), ("score", "Security", "num")], "rows": rows},
        {"title": "What to fix", "columns": [("level", "When", "text"), ("check", "Check", "text"), ("where", "Where", "text"), ("why", "Now", "text"), ("fix", "What to do", "text")], "rows": fix_rows,
         "widths": {"level": 0.7, "check": 1.5, "where": 2.6, "why": 2, "fix": 2.8}, "long": {"where": 400, "why": 200, "fix": 300}},
        {"title": "Alerts in the period", "columns": [("date", "Date", "text"), ("name", "Name", "text"), ("title", "What happened", "text"), ("solved", "Solved", "text")],
         "rows": [{"date": a["opened_at"][:10], "name": a["item_name"], "title": a["title"], "solved": "Yes" if a["status"] == "resolved" else "Not yet"} for a in sorted(alerts, key=lambda a: a["opened_at"], reverse=True)[:200]], "widths": {"date": 0.8, "name": 1.6, "title": 3.4, "solved": 0.8}, "long": {"title": 160}},
    ]
    notes = [f"Uptime and alerts cover {rules.when(start)} to {rules.when(end)}; everything else is as it is today.",
             "Costs in other currencies are turned into rupees with fixed rates, only to add them up.",
             "The security score counts a passed check in full and a warning for half; private files that anyone can open, or malware, cap it at 40."]
    if user and not has_permission(user, "infra.manage"):
        notes.append("Only items in your locations are listed." if user.get("branch_assignments") else "")
    return {"title": "Domains, Hosting & Servers", "summary": summary, "charts": charts, "sections": sections, "notes": [n for n in notes if n]}


INFRA_BUILDERS = {"hosting": tpl_hosting}
