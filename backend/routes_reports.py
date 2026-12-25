"""Reports module: pre-built templates + custom report builder. Employee role: 403 on everything."""
from datetime import timedelta
from typing import Optional, List, Dict
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Depends
from database import db
from clock import ist_span, ist_today
from auth import require_roles, log_activity
from export_engine import build_xlsx, build_pdf
from routes_finance import monthly_equiv, name_maps
from routes_sales import targets_with_actuals, won_at, STAGES
from routes_clients import compute_health, project_counts_map
from routes_exports import file_response, _umap
from permissions import branch_scope, has_permission, may
from scope import of_locations

router = APIRouter()

REPORT_ROLES = ("admin", "finance", "sales", "pm", "hr")


def _today():
    return ist_today()


def _default_range():
    t = _today()
    return t.replace(day=1).isoformat(), t.isoformat()


# ---------------- Branch (location) filtering helpers ----------------
async def _resolve_branches(user, branches: Optional[str]):
    """Intersect the requested branch ids with the user's allowed scope.
    Returns a list of branch ids, or None = no branch filter (all allowed)."""
    allowed = branch_scope(user) if user else None
    selected = [b for b in (branches or "").split(",") if b]
    if allowed is not None:
        selected = [b for b in selected if b in allowed] or list(allowed)
    return selected or None


async def _branch_names(branch_ids):
    if not branch_ids:
        return None
    rows = await db.branches.find({"id": {"$in": branch_ids}}, {"_id": 0, "name": 1}).to_list(50)
    return ", ".join(r["name"] for r in rows)


TEMPLATES = {
    "monthly-financial": {
        "name": "Monthly Financial Summary",
        "description": "Income, expenses by category, net, budget variance, subscription burn and AI spend for a period.",
        "roles": ("admin", "finance"), "key": "finance.ledger",
    },
    "client-status": {
        "name": "Client Status Report",
        "description": "Per client: status, active projects, revenue billed in period, contract expiries and health.",
        "roles": ("admin", "finance", "pm"), "key": "clients",
    },
    "sales-pipeline": {
        "name": "Sales Pipeline Report",
        "description": "Funnel counts and values, win rate, targets vs actuals and quotes summary.",
        "roles": ("admin", "sales"), "key": "sales.pipeline",
    },
    "employee-activity": {
        "name": "Employee Activity Report",
        "description": "Per employee: attributed revenue, projects, training completion and platform activity in period.",
        "roles": ("admin",), "key": "employees",
    },
    "ads-performance": {
        "name": "Ads Performance Report",
        "description": "Spend, revenue, ROAS and platform breakdown across ad campaigns — with a client-ready variant for sharing.",
        "roles": ("admin", "finance", "sales"), "key": "ads",
    },
    "location-comparison": {
        "name": "Location Comparison Report",
        "description": "Location by location: revenue, clients, projects, pipeline, headcount and asset base.",
        "roles": ("admin", "finance"), "key": "locations",
    },
}


# ---------------- template builders → {title, period, summary, sections} ----------------
async def tpl_monthly_financial(date_from, date_to, branch_ids=None):
    tx = (await of_locations(branch_ids)).only("transactions", await db.transactions.find({"date": {"$gte": date_from, "$lte": date_to}}, {"_id": 0}).to_list(200000))
    income = sum(x["amount"] for x in tx if x["type"] == "income")
    expense = sum(x["amount"] for x in tx if x["type"] == "expense")
    by_cat = {}
    for x in tx:
        if x["type"] == "expense":
            by_cat[x["category"]] = by_cat.get(x["category"], 0) + x["amount"]
    cat_rows = [{"category": k, "amount": round(v, 2)} for k, v in sorted(by_cat.items(), key=lambda i: -i[1])]

    period = date_from[:7]
    budgets = await db.budgets.find({"period": period}, {"_id": 0}).to_list(100)
    bud_rows = []
    for b in budgets:
        actual = round(by_cat.get(b["category"], 0), 2)
        bud_rows.append({"category": b["category"], "budget": b["amount"], "actual": actual,
                         "variance": round(b["amount"] - actual, 2),
                         "status": "Over" if actual > b["amount"] else "Within"})

    subs = await db.subscriptions.find({"status": "active"}, {"_id": 0}).to_list(20000)
    burn = round(sum(monthly_equiv(s["cost"], s["billing_cycle"]) for s in subs), 2)
    ai_spend = sum(x["amount"] for x in tx if x["type"] == "expense" and (x.get("category") == "ai" or x.get("ai_tool")))

    whole = not branch_ids         # budgets and shared tools are the whole company's, so they say nothing about one location
    return {
        "title": "Monthly Financial Summary",
        "notes": [] if whole else ["Budgets, shared tools and entries without a location are company-wide, so they are left out when locations are picked."],
        "summary": [
            {"label": "Income", "value": round(income, 2), "money": True},
            {"label": "Expenses", "value": round(expense, 2), "money": True},
            {"label": "Net", "value": round(income - expense, 2), "money": True},
            *([{"label": "Subscription burn /mo", "value": burn, "money": True}] if whole else []),
            {"label": "AI spend", "value": round(ai_spend, 2), "money": True},
        ],
        "charts": [
            {"type": "donut", "title": "Expenses by category", "fmt": "money",
             "data": [{"name": r["category"], "value": r["amount"]} for r in cat_rows]},
            *([{"type": "bar", "title": "Budget vs actual", "fmt": "money",
                "data": [{"name": r["category"], "budget": r["budget"], "actual": r["actual"]} for r in bud_rows],
                "keys": ["budget", "actual"]}] if whole else []),
        ],
        "sections": [
            {"title": "Expenses by category", "fmt": "money", "columns": [("category", "Category", "text"), ("amount", "Amount", "money")], "rows": cat_rows},
            *([{"title": f"Budget variance ({period})", "columns": [
                ("category", "Category", "text"), ("budget", "Budget", "money"), ("actual", "Actual", "money"),
                ("variance", "Variance", "money"), ("status", "Status", "text")], "rows": bud_rows},
               {"title": "Active subscriptions", "columns": [
                ("name", "Tool", "text"), ("billing_cycle", "Cycle", "text"), ("cost", "Cost", "money"),
                ("next_renewal_date", "Next renewal", "text")], "rows": subs}] if whole else []),
        ],
    }


async def tpl_client_status(date_from, date_to, branch_ids=None):
    cq = {"branch_id": {"$in": branch_ids}} if branch_ids else {}
    clients = await db.clients.find(cq, {"_id": 0, "credentials": 0}).sort("name", 1).to_list(20000)
    counts = await project_counts_map()
    income = await db.transactions.find(
        {"type": "income", "date": {"$gte": date_from, "$lte": date_to}, "client_id": {"$nin": [None, ""]}},
        {"_id": 0, "client_id": 1, "amount": 1}).to_list(200000)
    rev = {}
    for x in income:
        rev[x["client_id"]] = rev.get(x["client_id"], 0) + x["amount"]
    limit30 = (_today() + timedelta(days=30)).isoformat()
    rows = []
    expiring = 0
    for c in clients:
        pc = counts.get(c["id"], {"total": 0, "active": 0})
        exps = sorted([ct["expiry_date"] for ct in (c.get("contracts") or []) if ct.get("expiry_date") and ct["expiry_date"] >= _today().isoformat()])
        next_expiry = exps[0] if exps else None
        if next_expiry and next_expiry <= limit30:
            expiring += 1
        rows.append({
            "name": c["name"], "status": c.get("status"), "active_projects": pc["active"],
            "revenue": round(rev.get(c["id"], 0), 2), "next_contract_expiry": next_expiry or "—",
            "health": compute_health(c, pc["active"]),
        })
    return {
        "title": "Client Status Report",
        "summary": [
            {"label": "Clients", "value": len(rows)},
            {"label": "Active", "value": sum(1 for r in rows if r["status"] == "active")},
            {"label": "Revenue billed", "value": sum(r["revenue"] for r in rows), "money": True},
            {"label": "Contracts expiring ≤30d", "value": expiring},
            {"label": "At risk", "value": sum(1 for r in rows if r["health"] == "at_risk")},
        ],
        "charts": [
            {"type": "donut", "title": "Clients by health",
             "data": [{"name": h, "value": sum(1 for r in rows if r["health"] == h)}
                      for h in ("healthy", "watch", "at_risk") if any(r["health"] == h for r in rows)]},
            {"type": "bar", "title": "Revenue billed by client (top 8)", "fmt": "money",
             "data": sorted([{"name": r["name"], "value": r["revenue"]} for r in rows if r["revenue"]],
                            key=lambda x: -x["value"])[:8]},
        ],
        "sections": [{"title": "Clients", "columns": [
            ("name", "Client", "text"), ("status", "Status", "text"), ("active_projects", "Active projects", "num"),
            ("revenue", "Revenue billed", "money"), ("next_contract_expiry", "Next contract expiry", "text"),
            ("health", "Health", "text")], "rows": rows}],
    }


async def tpl_sales_pipeline(date_from, date_to, branch_ids=None):
    sees = await of_locations(branch_ids)
    leads = sees.only("leads", await db.leads.find({}, {"_id": 0}).to_list(20000))
    funnel = []
    for s in STAGES:
        col = [l for l in leads if l["stage"] == s]
        funnel.append({"stage": s, "count": len(col), "value": round(sum((l.get("estimated_value") or 0) for l in col), 2)})
    won_in = [l for l in leads if (won_at(l) or "") >= date_from and (won_at(l) or "z") <= date_to]
    lost = sum(1 for l in leads if l["stage"] == "lost")
    won = sum(1 for l in leads if l["stage"] == "won")
    win_rate = round(won / (won + lost) * 100, 1) if (won + lost) else 0
    targets = await targets_with_actuals({}, sees)
    quotes = sees.only("quotes", await db.quotes.find({"created_at": ist_span(date_from, date_to)}, {"_id": 0}).to_list(20000))
    q_by_status = {}
    for q in quotes:
        b = q_by_status.setdefault(q["status"], {"status": q["status"], "count": 0, "value": 0})
        b["count"] += 1
        b["value"] = round(b["value"] + (q.get("total") or 0), 2)
    return {
        "title": "Sales Pipeline Report",
        "summary": [
            {"label": "Total leads", "value": len(leads)},
            {"label": "Open pipeline value", "value": sum(f["value"] for f in funnel if f["stage"] not in ("won", "lost")), "money": True},
            {"label": "Win rate", "value": f"{win_rate}%"},
            {"label": "Won in period", "value": len(won_in)},
            {"label": "Won value in period", "value": sum((l.get("estimated_value") or 0) for l in won_in), "money": True},
        ],
        "charts": [
            {"type": "bar", "title": "Pipeline value by stage", "fmt": "money",
             "data": [{"name": f["stage"], "value": f["value"]} for f in funnel]},
            {"type": "donut", "title": "Leads by stage",
             "data": [{"name": f["stage"], "value": f["count"]} for f in funnel if f["count"]]},
        ],
        "sections": [
            {"title": "Funnel by stage", "columns": [("stage", "Stage", "text"), ("count", "Leads", "num"), ("value", "Value", "money")], "rows": funnel},
            {"title": "Targets vs actuals", "columns": [
                ("user_name", "Owner", "text"), ("period", "Period", "text"), ("amount", "Target", "money"),
                ("actual", "Actual", "money"), ("pct", "% achieved", "num")], "rows": targets},
            {"title": "Quotes created in period", "columns": [("status", "Status", "text"), ("count", "Count", "num"), ("value", "Value", "money")], "rows": list(q_by_status.values())},
        ],
    }


async def tpl_employee_activity(date_from, date_to, branch_ids=None):
    sees = await of_locations(branch_ids)                                   # the people there, and the projects there
    users = sees.only("users", await db.users.find({"is_active": True, "deleted": {"$ne": True}}, {"_id": 0, "password_hash": 0}).sort("name", 1).to_list(20000))
    projects = [p for p in await db.projects.find({}, {"_id": 0, "id": 1, "team_member_ids": 1, "client_id": 1}).to_list(20000) if sees.project(p["id"])]
    team_map = {p["id"]: (p.get("team_member_ids") or []) for p in projects}
    income = await db.transactions.find(
        {"type": "income", "project_id": {"$nin": [None, ""]}, "date": {"$gte": date_from, "$lte": date_to}}, {"_id": 0}).to_list(200000)
    rev = {}
    for x in income:
        members = team_map.get(x["project_id"], [])
        for uid in members:
            rev[uid] = rev.get(uid, 0) + x["amount"] / len(members)
    assignments = await db.training_assignments.find({}, {"_id": 0, "user_id": 1, "status": 1}).to_list(20000)
    logs = await db.activity_logs.aggregate([
        {"$match": {"timestamp": ist_span(date_from, date_to)}},
        {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
    ]).to_list(300)
    log_map = {l["_id"]: l["count"] for l in logs}
    rows = []
    for u in users:
        tr = [a for a in assignments if a["user_id"] == u["id"]]
        done = sum(1 for a in tr if a["status"] == "completed")
        rows.append({
            "name": u["name"], "role": u["role"], "designation": u.get("designation", ""),
            "revenue": round(rev.get(u["id"], 0), 2),
            "projects": sum(1 for p in projects if u["id"] in team_map.get(p["id"], [])),
            "training": f"{done}/{len(tr)}" if tr else "—",
            "actions": log_map.get(u["id"], 0),
        })
    rows.sort(key=lambda r: -r["revenue"])
    return {
        "title": "Employee Activity Report",
        "summary": [
            {"label": "Team members", "value": len(rows)},
            {"label": "Attributed revenue", "value": sum(r["revenue"] for r in rows), "money": True},
            {"label": "Platform actions in period", "value": sum(r["actions"] for r in rows)},
        ],
        "charts": [
            {"type": "bar", "title": "Attributed revenue by employee (top 8)", "fmt": "money",
             "data": [{"name": r["name"], "value": r["revenue"]} for r in rows[:8] if r["revenue"]]},
            {"type": "bar", "title": "Platform actions by employee (top 8)",
             "data": sorted([{"name": r["name"], "value": r["actions"]} for r in rows if r["actions"]],
                            key=lambda x: -x["value"])[:8]},
        ],
        "sections": [{"title": "Per employee", "columns": [
            ("name", "Employee", "text"), ("role", "Role", "text"), ("designation", "Designation", "text"),
            ("revenue", "Revenue in period", "money"), ("projects", "Projects", "num"),
            ("training", "Training done", "text"), ("actions", "Actions", "num")], "rows": rows}],
    }


async def tpl_ads_performance(date_from, date_to, client_id=None, variant=None, branch_ids=None):
    from routes_ads import compute_metrics
    q, sees = {"client_id": client_id} if client_id else {}, await of_locations(branch_ids)
    campaigns = sees.only("ad_campaigns", await db.ad_campaigns.find(q, {"_id": 0}).to_list(20000))
    cmap = {c["id"]: c["name"] for c in await db.clients.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    client_ready = variant == "client"
    rows, by_platform = [], {}
    for c in campaigns:
        c["metrics_history"] = [m for m in (c.get("metrics_history") or []) if date_from <= m["date"] <= date_to]
        compute_metrics(c)
        m = c["metrics"]
        row = {"name": c["name"], "platform": c["platform"], "status": c["status"],
               "spend": m["spend"], "revenue": m["revenue"], "roas": m["roas"],
               "conversions": m["conversions"], "ctr": m["ctr"]}
        if not client_ready:
            row["client"] = cmap.get(c.get("client_id"), "")
            row["budget"] = (c.get("budget") or 0)
        rows.append(row)
        b = by_platform.setdefault(c["platform"], {"name": c["platform"], "spend": 0, "revenue": 0})
        b["spend"] = round(b["spend"] + m["spend"], 2)
        b["revenue"] = round(b["revenue"] + m["revenue"], 2)
    spend = round(sum(r["spend"] for r in rows), 2)
    revenue = round(sum(r["revenue"] for r in rows), 2)
    title = "Ads Performance Report"
    if client_id and sees.client(client_id):
        title += f" — {cmap.get(client_id, 'Client')}"
    if client_ready:
        title += " (Client copy)"
    cols = [("name", "Campaign", "text"), ("platform", "Platform", "text"), ("status", "Status", "text")]
    if not client_ready:
        cols.insert(1, ("client", "Client", "text"))
        cols.append(("budget", "Budget", "money"))
    cols += [("spend", "Spend", "money"), ("revenue", "Revenue", "money"),
             ("roas", "ROAS", "num"), ("conversions", "Conversions", "num"), ("ctr", "CTR %", "num")]
    return {
        "title": title,
        "summary": [
            {"label": "Campaigns", "value": len(rows)},
            {"label": "Total spend", "value": spend, "money": True},
            {"label": "Attributed revenue", "value": revenue, "money": True},
            {"label": "Blended ROAS", "value": round(revenue / spend, 2) if spend else 0},
            {"label": "Conversions", "value": sum(r["conversions"] for r in rows)},
        ],
        "charts": [
            {"type": "bar", "title": "Spend vs revenue by platform", "fmt": "money", "data": list(by_platform.values()), "keys": ["spend", "revenue"]},
            {"type": "bar", "title": "ROAS by campaign",
             "data": sorted([{"name": r["name"], "value": r["roas"]} for r in rows], key=lambda x: -x["value"])[:8]},
        ],
        "sections": [{"title": "Campaigns", "columns": cols, "rows": rows}],
    }


async def tpl_location_comparison(date_from, date_to, branch_ids=None, user=None):
    from routes_locations import compare_branches, project_location, tx_location
    rows = await compare_branches(user=user)
    if branch_ids:
        rows = [r for r in rows if r["id"] in branch_ids]
    cb = {c["id"]: c.get("branch_id") for c in await db.clients.find({}, {"_id": 0, "id": 1, "branch_id": 1}).to_list(20000)}
    projects = await db.projects.find({}, {"_id": 0, "id": 1, "client_id": 1, "kind": 1, "branch_id": 1}).to_list(20000)
    ploc = {p["id"]: project_location(p, cb) for p in projects}
    period_rev = {}
    async for x in db.transactions.find({"type": "income", "date": {"$gte": date_from, "$lte": date_to}}, {"_id": 0, "client_id": 1, "project_id": 1, "branch_id": 1, "amount": 1}):
        bid = tx_location(x, ploc, cb)                            # the same rule as the all-time figure beside it
        period_rev[bid] = period_rev.get(bid, 0) + x["amount"]
    for r in rows:
        r["period_revenue"] = round(period_rev.get(r["id"], 0), 2)
    return {
        "title": "Location Comparison Report",
        "summary": [
            {"label": "Branches", "value": len(rows)},
            {"label": "Revenue in period", "value": round(sum(r["period_revenue"] for r in rows), 2), "money": True},
            {"label": "Active clients", "value": sum(r["clients_active"] for r in rows)},
            {"label": "Active projects", "value": sum(r["projects_active"] for r in rows)},
            {"label": "Headcount", "value": sum(r["headcount"] for r in rows)},
        ],
        "charts": [
            {"type": "bar", "title": "Revenue in period by branch", "fmt": "money",
             "data": [{"name": r["name"], "value": r["period_revenue"]} for r in rows]},
            {"type": "bar", "title": "Clients & headcount by branch",
             "data": [{"name": r["name"], "clients": r["clients_total"], "headcount": r["headcount"]} for r in rows],
             "keys": ["clients", "headcount"]},
        ],
        "sections": [{"title": "Branches", "columns": [
            ("name", "Branch", "text"), ("city", "City", "text"), ("status", "Status", "text"),
            ("period_revenue", "Revenue (period)", "money"), ("revenue", "Revenue (all-time)", "money"),
            ("clients_active", "Active clients", "num"), ("projects_active", "Active projects", "num"),
            ("pipeline_value", "Pipeline", "money"), ("headcount", "Headcount", "num"),
            ("assets", "Assets", "num"), ("asset_value", "Asset value", "money")], "rows": rows}],
    }


BUILDERS = {
    "monthly-financial": tpl_monthly_financial,
    "client-status": tpl_client_status,
    "sales-pipeline": tpl_sales_pipeline,
    "employee-activity": tpl_employee_activity,
    "ads-performance": tpl_ads_performance,
    "location-comparison": tpl_location_comparison,
}

# v2.8: agency reports (attendance, utilisation, profitability, delivery, renewals, cash flow, lead sources, AI costs)
from reports_v28 import V28_TEMPLATES, V28_BUILDERS  # noqa: E402
TEMPLATES.update(V28_TEMPLATES)
BUILDERS.update(V28_BUILDERS)
# v3.1: Digital Growth
from routes_growth import GROWTH_TEMPLATES, GROWTH_BUILDERS  # noqa: E402
TEMPLATES.update(GROWTH_TEMPLATES)
BUILDERS.update(GROWTH_BUILDERS)
# v4.3: unit economics — customer acquisition cost, MRR & ARR
from reports_unit import UNIT_TEMPLATES, UNIT_BUILDERS, NEEDS_USER  # noqa: E402
TEMPLATES.update(UNIT_TEMPLATES)
BUILDERS.update(UNIT_BUILDERS)
# v4.6: domains, hosting & servers
from reports_infra import INFRA_TEMPLATES, INFRA_BUILDERS  # noqa: E402
TEMPLATES.update(INFRA_TEMPLATES)
BUILDERS.update(INFRA_BUILDERS)
NEEDS_USER = NEEDS_USER | set(INFRA_TEMPLATES) | {"location-comparison"}
NEW_TEMPLATES = set(UNIT_TEMPLATES) | set(INFRA_TEMPLATES)
TEMPLATE_GROUPS = {
    "Money": ["mrr-arr", "cac", "monthly-financial", "cash-flow", "client-profitability", "ai-costs", "renewals"],
    "Clients & delivery": ["client-status", "project-delivery", "hosting", "ads-performance", "digital-growth"],
    "Sales": ["sales-pipeline", "lead-sources"],
    "People": ["attendance", "timesheet-utilisation", "employee-activity"],
    "Locations": ["location-comparison"],
}
_GROUP_OF = {k: g for g, keys in TEMPLATE_GROUPS.items() for k in keys}
_ORDER = [k for keys in TEMPLATE_GROUPS.values() for k in keys]


def _opens(tpl: dict, user: dict) -> bool:
    """Its job roles, and people who were given its module; closed to anyone the module was taken from. "perm" must be held by everyone."""
    module = tpl.get("perm") or tpl.get("key")
    return may(user, tpl["roles"], *([module] if module else [])) and (not tpl.get("perm") or has_permission(user, tpl["perm"]))


def _check_template(key: str, user: dict):
    tpl = TEMPLATES.get(key)
    if not tpl:
        raise HTTPException(status_code=404, detail="Unknown report template")
    if not _opens(tpl, user):
        raise HTTPException(status_code=403, detail="This report needs access to its module")
    return tpl


@router.get("/reports/templates")
async def list_templates(user: dict = Depends(require_roles(*REPORT_ROLES))):
    keys = sorted(TEMPLATES, key=lambda k: _ORDER.index(k) if k in _ORDER else 99)
    return [{"key": k, "name": TEMPLATES[k]["name"], "description": TEMPLATES[k]["description"], "group": _GROUP_OF.get(k, "Other"),
             "new": k in NEW_TEMPLATES}
            for k in keys if _opens(TEMPLATES[k], user)]


@router.get("/reports/branch-options")
async def report_branch_options(user: dict = Depends(require_roles(*REPORT_ROLES))):
    """Branches the current user may filter reports by (server-side scoped)."""
    allowed = branch_scope(user)
    q = {"id": {"$in": allowed}} if allowed is not None else {}
    return await db.branches.find(q, {"_id": 0, "id": 1, "name": 1, "city": 1}).sort("name", 1).to_list(50)


@router.get("/reports/template/{key}")
async def generate_template(key: str, date_from: Optional[str] = None, date_to: Optional[str] = None,
                            client_id: Optional[str] = None, variant: Optional[str] = None,
                            branches: Optional[str] = None,
                            user: dict = Depends(require_roles(*REPORT_ROLES))):
    _check_template(key, user)
    df, dt = date_from or _default_range()[0], date_to or _default_range()[1]
    branch_ids = await _resolve_branches(user, branches)
    kwargs = {"branch_ids": branch_ids}
    if key == "ads-performance":
        kwargs.update({"client_id": client_id, "variant": variant})
    if key in NEEDS_USER:
        kwargs["user"] = user
    data = await BUILDERS[key](df, dt, **kwargs)
    bn = await _branch_names(branch_ids)
    data["branch_filter"] = bn
    data["period"] = data.pop("period_override", None) or f"{df} → {dt}"
    data["period"] += f" · Branches: {bn}" if bn else ""
    data["sections"] = [{"title": s["title"],
                         "columns": [{"key": c[0], "label": c[1], "fmt": c[2]} for c in s["columns"]],
                         "rows": s["rows"]} for s in data["sections"]]
    return data


@router.get("/reports/template/{key}/export")
async def export_template(key: str, format: str = "pdf", date_from: Optional[str] = None, date_to: Optional[str] = None,
                          client_id: Optional[str] = None, variant: Optional[str] = None,
                          branches: Optional[str] = None,
                          user: dict = Depends(require_roles(*REPORT_ROLES))):
    tpl = _check_template(key, user)
    if format not in ("pdf", "xlsx"):
        raise HTTPException(status_code=400, detail="format must be pdf or xlsx")
    df, dt = date_from or _default_range()[0], date_to or _default_range()[1]
    branch_ids = await _resolve_branches(user, branches)
    kwargs = {"branch_ids": branch_ids}
    if key == "ads-performance":
        kwargs.update({"client_id": client_id, "variant": variant})
    if key in NEEDS_USER:
        kwargs["user"] = user
    data = await BUILDERS[key](df, dt, **kwargs)
    bn = await _branch_names(branch_ids)
    subtitle = f"Period: {data.pop('period_override', None) or f'{df} → {dt}'}" + (f" · Branches: {bn}" if bn else "")
    notes = data.get("notes") or []
    if format == "pdf":
        blob = build_pdf(data["title"], subtitle, data["sections"], summary=data["summary"], generated_by=user.get("name", ""),
                         charts=data.get("charts"), notes=notes)
    else:
        sections = data["sections"] + ([{"title": "How these numbers are worked out", "columns": [("note", "Note", "text")],
                                         "rows": [{"note": n} for n in notes]}] if notes else [])
        blob = build_xlsx(data["title"], sections, summary=data["summary"], generated_by=user.get("name", ""))
    await log_activity(user, "report_exported", "report", key, f"{data['title']} ({format.upper()})")
    return file_response(blob, key, format)


# ---------------- Custom report builder ----------------
CUSTOM_MODULES = {
    "clients": {
        "name": "Clients", "roles": ("admin", "finance", "sales", "pm"), "key": "clients", "date_field": "created_at",
        "columns": [("name", "Client"), ("contact_name", "Main contact"), ("contact_phone", "Phone"), ("industry", "Industry"),
                    ("status", "Status"), ("billing", "Billing"), ("mrr", "MRR"), ("arr", "ARR"), ("region", "Region"), ("city", "City")],
        "money_cols": ["mrr", "arr"],
        "filters": [{"key": "status", "label": "Status", "options": ["active", "inactive", "churned"]},
                    {"key": "industry", "label": "Industry", "options": ["real-estate", "healthcare", "e-commerce", "restaurant", "fintech", "saas", "other"]},
                    {"key": "service_type", "label": "Service", "options": ["web_dev", "marketing", "ai", "retainer", "one_off"]}],
    },
    "projects": {
        "name": "Projects", "roles": ("admin", "finance", "sales", "pm"), "key": "projects", "date_field": "start_date",
        "columns": [("name", "Project"), ("client_name", "Client"), ("status", "Status"), ("billing", "Billing"), ("budget", "One-time value"),
                    ("recurring_amount", "Recurring amount"), ("mrr", "MRR"), ("start_date", "Start"), ("end_date", "End"), ("location", "Location")],
        "money_cols": ["budget", "recurring_amount", "mrr"],
        "filters": [{"key": "status", "label": "Status", "options": ["kickoff", "in_progress", "review", "completed", "on_hold"]},
                    {"key": "billing_type", "label": "Billing", "options": ["one_time", "recurring"]}],
    },
    "plans": {
        "name": "Maintenance plans", "roles": ("admin", "finance"), "key": "billing", "date_field": "start_date",
        "columns": [("name", "Plan"), ("client_name", "Client"), ("state", "Status"), ("amount", "Each time"), ("cycle", "Every"), ("mrr", "MRR"), ("start_date", "Running since"),
                    ("next_bill", "Next bill"), ("end_date", "Last day"), ("branch_name", "Location")],
        "money_cols": ["amount", "mrr"],
        "filters": [{"key": "status", "label": "Status", "options": ["active", "paused", "ended"]}],
    },
    "ledger": {
        "name": "Finance Ledger", "roles": ("admin", "finance"), "key": "finance.ledger", "date_field": "date",
        "columns": [("date", "Date"), ("type", "Type"), ("category", "Category"), ("description", "Description"),
                    ("client_name", "Client"), ("project_name", "Project"), ("amount", "Amount"), ("payment_method", "Method")],
        "money_cols": ["amount"],
        "filters": [{"key": "type", "label": "Type", "options": ["income", "expense"]},
                    {"key": "category", "label": "Category", "options": ["project_income", "retainer", "campaign_revenue", "other", "operational", "marketing", "tools", "salaries", "misc", "ai"]}],
    },
    "expenses": {
        "name": "Expenses", "roles": ("admin", "finance"), "key": "finance.expenses", "date_field": "date",
        "columns": [("date", "Date"), ("category", "Category"), ("description", "Description"),
                    ("submitted_by_name", "Submitted by"), ("status", "Status"), ("amount", "Amount")],
        "money_cols": ["amount"],
        "filters": [{"key": "status", "label": "Status", "options": ["submitted", "approved", "paid", "rejected"]},
                    {"key": "category", "label": "Category", "options": ["operational", "marketing", "tools", "salaries", "misc", "ai"]}],
    },
    "leads": {
        "name": "Leads", "roles": ("admin", "sales"), "key": "sales.pipeline", "date_field": "created_at",
        "columns": [("name", "Lead"), ("company", "Company"), ("stage", "Stage"), ("source", "Source"),
                    ("estimated_value", "Est. value"), ("owner_name", "Owner"), ("region", "Region"), ("city", "City")],
        "money_cols": ["estimated_value"],
        "filters": [{"key": "stage", "label": "Stage", "options": ["new", "contacted", "qualified", "proposal", "won", "lost"]},
                    {"key": "source", "label": "Source", "options": ["referral", "website", "whatsapp", "ads", "linkedin", "cold_outreach", "event", "other"]}],
    },
    "quotes": {
        "name": "Quotes", "roles": ("admin", "sales"), "key": "sales.quotes", "date_field": "created_at",
        "columns": [("number", "Number"), ("title", "Title"), ("for_name", "For"), ("status", "Status"),
                    ("validity_date", "Valid until"), ("subtotal", "Subtotal"), ("gst_amount", "GST"), ("total", "Total")],
        "money_cols": ["subtotal", "gst_amount", "total"],
        "filters": [{"key": "status", "label": "Status", "options": ["draft", "sent", "accepted", "rejected", "expired"]}],
    },
}

COLLECTIONS = {"clients": "clients", "projects": "projects", "ledger": "transactions", "expenses": "expenses",
               "leads": "leads", "quotes": "quotes", "plans": "plans"}


class CustomReportRequest(BaseModel):
    module: str
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    filters: Dict[str, str] = {}
    columns: List[str] = []
    branches: List[str] = []
    format: Optional[str] = "pdf"


async def _run_custom(body: CustomReportRequest, user: dict):
    mod = CUSTOM_MODULES.get(body.module)
    if not mod:
        raise HTTPException(status_code=404, detail="Unknown module")
    if not may(user, mod["roles"], mod["key"]):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")
    q = {}
    valid_filter_keys = {f["key"] for f in mod["filters"]}
    for k, v in (body.filters or {}).items():
        if k in valid_filter_keys and v and v != "all":
            q[k] = v
    if body.module == "projects" and q.get("billing_type"):
        from revenue import billing_query
        q.update(billing_query(q.pop("billing_type")))
    df_field = mod["date_field"]
    if body.date_from or body.date_to:
        q[df_field] = ist_span(body.date_from, body.date_to) if df_field == "created_at" else \
            {**({"$gte": body.date_from} if body.date_from else {}), **({"$lte": body.date_to} if body.date_to else {})}
    # Location filter (server-side scoped to the user's allowed branches)
    branch_ids = await _resolve_branches(user, ",".join(body.branches or []))
    coll = COLLECTIONS[body.module]
    rows = await db[coll].find(q, {"_id": 0, "credentials": 0} if body.module == "clients" else {"_id": 0}).sort(df_field, -1).to_list(200000)
    rows = (await of_locations(branch_ids)).only(coll, rows)

    # Enrichment
    if body.module in ("projects", "ledger"):
        cmap, pmap = await name_maps()
        for r in rows:
            if r.get("client_id"):
                r["client_name"] = cmap.get(r["client_id"], "")
            if r.get("project_id"):
                r["project_name"] = pmap.get(r["project_id"], "")
    if body.module == "projects":
        from revenue import billing_summary
        for r in rows:
            r.update(billing_summary(r))
            r["billing"] = r["billing_label"]
    if body.module == "plans":
        from routes_plans import sheet_rows
        rows = await sheet_rows(rows)
    if body.module == "clients":
        from revenue import client_mrr
        from plans import plan_projects
        from routes_clients import main_contact
        ps: dict = {}
        for pr in await db.projects.find({"client_id": {"$in": [r["id"] for r in rows]}, "kind": {"$ne": "internal"}}, {"_id": 0, "milestones": 0, "deliverables": 0}).to_list(20000) + await plan_projects([r["id"] for r in rows]):
            ps.setdefault(pr["client_id"], []).append(pr)
        for r in rows:
            mc = main_contact(r)
            r["contact_name"], r["contact_phone"] = mc.get("name", ""), mc.get("phone", "")
            r["mrr"] = client_mrr(ps.get(r["id"], []))
            r["arr"] = round(r["mrr"] * 12, 2)
            r["billing"] = "Recurring" if r["mrr"] > 0 else "One-time"
    if body.module == "expenses":
        umap = await _umap()
        for r in rows:
            r["submitted_by_name"] = umap.get(r.get("submitted_by"), "")
    if body.module == "leads":
        umap = await _umap()
        for r in rows:
            r["owner_name"] = umap.get(r.get("owner_id"), "")
    if body.module == "quotes":
        from routes_sales import enrich_quotes
        await enrich_quotes(rows)
        for r in rows:
            r["for_name"] = r.get("lead_name") or r.get("client_name") or ""

    all_cols = {k: label for k, label in mod["columns"]}
    selected = [k for k in (body.columns or []) if k in all_cols] or [k for k, _ in mod["columns"]]
    columns = [(k, all_cols[k], "money" if k in mod["money_cols"] else "text") for k in selected]
    return mod, columns, rows


@router.get("/reports/custom/meta")
async def custom_meta(user: dict = Depends(require_roles(*REPORT_ROLES))):
    return [{"key": k, "name": m["name"], "date_field": m["date_field"],
             "columns": [{"key": c[0], "label": c[1]} for c in m["columns"]],
             "filters": m["filters"]}
            for k, m in CUSTOM_MODULES.items() if may(user, m["roles"], m["key"])]


@router.post("/reports/custom/preview")
async def custom_preview(body: CustomReportRequest, user: dict = Depends(require_roles(*REPORT_ROLES))):
    mod, columns, rows = await _run_custom(body, user)
    return {"module": body.module, "total": len(rows),
            "columns": [{"key": c[0], "label": c[1], "fmt": c[2]} for c in columns],
            "rows": rows[:20]}


@router.post("/reports/custom/export")
async def custom_export(body: CustomReportRequest, user: dict = Depends(require_roles(*REPORT_ROLES))):
    if body.format not in ("pdf", "xlsx"):
        raise HTTPException(status_code=400, detail="format must be pdf or xlsx")
    mod, columns, rows = await _run_custom(body, user)
    title = f"Custom Report — {mod['name']}"
    parts = []
    if body.date_from or body.date_to:
        parts.append(f"{body.date_from or '...'} → {body.date_to or '...'}")
    parts.extend(f"{k}: {v}" for k, v in (body.filters or {}).items() if v and v != "all")
    if body.branches:
        bn = await _branch_names(body.branches)
        if bn:
            parts.append(f"Branches: {bn}")
    subtitle = f"{len(rows)} records" + (f" · {' · '.join(parts)}" if parts else "")
    sections = [{"title": None, "columns": columns, "rows": rows}]
    if body.format == "pdf":
        blob = build_pdf(title, subtitle, sections, generated_by=user.get("name", ""))
    else:
        blob = build_xlsx(title, sections, generated_by=user.get("name", ""))
    await log_activity(user, "report_exported", "report", body.module, f"{title} ({body.format.upper()}, {len(rows)} rows)")
    return file_response(blob, f"custom-{body.module}", body.format)
