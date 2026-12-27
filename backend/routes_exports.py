"""Server-side PDF/Excel exports for every list view. RBAC mirrors the underlying data routes."""
from datetime import date
from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import Response
from database import db
from permissions import may
from clock import ist_day, ist_minute, ist_today
from auth import get_current_user, log_activity
from export_engine import build_xlsx, build_pdf
from routes_finance import monthly_equiv, name_maps, _profit_row
from routes_sales import targets_with_actuals, enrich_quotes
from routes_partnerships import _enrich as enrich_partnership
from routes_logs import _build_query as logs_query, mine_only
from scope import visible
from plain import words

router = APIRouter()

STAFF = ("admin", "finance", "sales", "pm")
FIN = ("super_admin", "admin", "finance")
SALES_READ = ("admin", "sales", "pm", "finance")
ALL = ("admin", "finance", "sales", "pm", "employee")


def _today():
    return ist_today()


async def _umap():
    users = await db.users.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)
    return {u["id"]: u["name"] for u in users}


# ---------- dataset fetchers: return (title, columns, rows, summary|None) ----------
async def fetch_clients(p, user):
    from routes_clients import list_clients
    ret = p.get("retainer")
    rows = await list_clients(industry=p.get("industry") or None, service_type=p.get("service_type") or None, size=p.get("size") or None,
                              status=p.get("status") or None, retainer=(str(ret).lower() == "true") if ret not in (None, "") else None,
                              region=p.get("region") or None, search=p.get("search") or None, branch=p.get("branch") or None,
                              billing=p.get("billing") or None, user=user)
    for r in rows:
        r["billing"] = "Recurring" if r.get("recurring") else "One-time"
    cols = [("name", "Client", "text"), ("contact_name", "Main contact", "text"), ("contact_phone", "Phone", "text"),
            ("contact_email", "Email", "text"), ("industry", "Industry", "text"), ("status", "Status", "text"), ("billing", "Billing", "text"),
            ("mrr", "MRR", "money"), ("arr", "ARR", "money"), ("one_time_value", "One-time project value", "money"),
            ("active_projects", "Active projects", "num"), ("branch_name", "Location", "text"), ("city", "City", "text"), ("state", "State", "text")]
    return "Clients", cols, rows, [{"label": "Clients in export", "value": len(rows)},
                                   {"label": "Active", "value": sum(1 for r in rows if r.get("status") == "active")},
                                   {"label": "MRR", "value": round(sum((r.get("mrr") or 0) for r in rows), 2), "money": True}]


async def fetch_projects(p, user):
    q = {}
    if user["role"] == "employee":
        q["team_member_ids"] = user["id"]
    if p.get("status"):
        q["status"] = {"$in": ["kickoff", "in_progress", "review"]} if p["status"] == "open" else p["status"]
    if p.get("client_id"):
        q["client_id"] = p["client_id"]
    if p.get("team_member"):
        q["team_member_ids"] = p["team_member"]
    if p.get("kind") in ("client", "internal"):
        q["kind"] = "internal" if p["kind"] == "internal" else {"$ne": "internal"}
    from routes_projects import project_scope, _with_location
    from revenue import billing_query, billing_summary, SERVICES, CYCLE_LABEL
    ands = [x for x in (q, billing_query(p.get("billing_type")), await project_scope(user)) if x]
    rows = await _with_location(await db.projects.find({"$and": ands} if ands else {}, {"_id": 0}).sort("name", 1).to_list(20000))
    if p.get("branch") and p["branch"] != "all":
        rows = [r for r in rows if (r.get("branch_id") or "none") == p["branch"]]
    cmap, _ = await name_maps()
    for r in rows:
        r["client_name"] = "Internal" if r.get("kind") == "internal" else cmap.get(r.get("client_id"), "")
        r.update(billing_summary(r))
        r["billing"] = "Recurring" if r["billing_type"] == "recurring" else "One-time"
        r["cycle"] = CYCLE_LABEL.get(r.get("billing_cycle") or "", "") if r["billing_type"] == "recurring" else ""
        r["service_label"] = SERVICES.get(r.get("service") or "", "")
        r["recurring_amount"] = r.get("recurring_amount") if r["billing_type"] == "recurring" else None
    if p.get("search"):
        s = p["search"].strip().lower()
        rows = [r for r in rows if s in r["name"].lower() or s in r["client_name"].lower()]
    cols = [("name", "Project", "text"), ("client_name", "Client", "text"), ("service_label", "Service", "text"), ("status", "Status", "text"),
            ("billing", "Billing", "text"), ("budget", "One-time value", "money"), ("recurring_amount", "Recurring amount", "money"),
            ("cycle", "Every", "text"), ("mrr", "MRR", "money"), ("start_date", "Start", "text"), ("end_date", "End", "text"),
            ("branch_name", "Location", "text")]
    return "Projects", cols, rows, [{"label": "Projects", "value": len(rows)},
                                    {"label": "One-time value", "value": sum((r.get("budget") or 0) for r in rows if r["billing_type"] != "recurring"), "money": True},
                                    {"label": "MRR", "value": round(sum((r.get("mrr") or 0) for r in rows), 2), "money": True}]


async def fetch_plans(p, user):
    from routes_plans import sheet_rows
    rows = await sheet_rows((await visible(user)).only("plans", await db.plans.find({}, {"_id": 0, "history": 0}).to_list(20000)))
    if p.get("state"):
        rows = [r for r in rows if r["state"] in ({"active": ("Running", "Starts later"), "paused": ("Paused",), "ended": ("Ended",)}.get(p["state"]) or ())]
    if p.get("search"):
        s = p["search"].strip().lower()
        rows = [r for r in rows if s in r["name"].lower() or s in r["client_name"].lower()]
    rows.sort(key=lambda r: (r["state"] == "Ended", r["next_bill"] or "9", r["client_name"]))
    cols = [("client_name", "Client", "text"), ("name", "Plan", "text"), ("service_label", "Service", "text"), ("state", "Status", "text"), ("amount", "Each time", "money"), ("cycle", "Every", "text"),
            ("mrr", "MRR", "money"), ("start_date", "Running since", "text"), ("next_bill", "Next bill", "text"), ("end_date", "Last day", "text"), ("way", "Bills", "text"), ("branch_name", "Location", "text")]
    return "Maintenance plans", cols, rows, [{"label": "Plans", "value": len(rows)}, {"label": "MRR", "value": round(sum(r["mrr"] for r in rows), 2), "money": True}]


async def fetch_ledger(p, user):
    from routes_finance import list_transactions
    d = await list_transactions(start=p.get("start"), end=p.get("end"), type=p.get("type"), category=p.get("category"), client_id=p.get("client_id"),
                                project_id=p.get("project_id"), branch=p.get("branch"), user=user)
    rows, income, expense = d["transactions"], d["totals"]["income"], d["totals"]["expense"]
    cols = [("date", "Date", "text"), ("type", "Type", "text"), ("category", "Category", "text"),
            ("description", "Description", "text"), ("client_name", "Client", "text"),
            ("project_name", "Project", "text"), ("location_name", "Location", "text"), ("amount", "Amount", "money")]
    summary = [{"label": "Income", "value": income, "money": True}, {"label": "Expenses", "value": expense, "money": True},
               {"label": "Net", "value": income - expense, "money": True}, {"label": "Transactions", "value": len(rows)}]
    return "General Ledger", cols, rows, summary


async def fetch_expenses(p, user):
    from routes_finance import list_expenses
    rows = await list_expenses(status=p.get("status"), user=user)
    cols = [("date", "Date", "text"), ("category", "Category", "text"), ("description", "Description", "text"),
            ("submitted_by_name", "Submitted by", "text"), ("status", "Status", "text"), ("amount", "Amount", "money")]
    return "Expenses", cols, rows, [{"label": "Expenses", "value": len(rows)},
                                    {"label": "Total value", "value": sum((r.get("amount") or 0) for r in rows), "money": True}]


async def fetch_subscriptions(p, user):
    rows = await db.subscriptions.find({}, {"_id": 0}).sort("next_renewal_date", 1).to_list(20000)
    burn = 0
    for s in rows:
        s["monthly_equivalent"] = monthly_equiv(s["cost"], s["billing_cycle"])
        if s["status"] == "active":
            burn += s["monthly_equivalent"]
    cols = [("name", "Tool", "text"), ("vendor", "Vendor", "text"), ("billing_cycle", "Cycle", "text"),
            ("cost", "Cost", "money"), ("monthly_equivalent", "Monthly eq.", "money"),
            ("next_renewal_date", "Next renewal", "text"), ("owner", "Owner", "text"), ("status", "Status", "text")]
    return "Subscriptions", cols, rows, [{"label": "Subscriptions", "value": len(rows)},
                                         {"label": "Monthly burn", "value": round(burn, 2), "money": True}]


async def fetch_budgets(p, user):
    period = p.get("period") or _today().isoformat()[:7]
    from routes_finance import period_range
    budgets = await db.budgets.find({"period": period}, {"_id": 0}).to_list(100)
    start, end = period_range(period)
    tx = await db.transactions.find({"type": "expense", "date": {"$gte": start, "$lte": end}}, {"_id": 0, "category": 1, "amount": 1}).to_list(200000)
    actuals = {}
    for x in tx:
        actuals[x["category"]] = actuals.get(x["category"], 0) + x["amount"]
    rows = []
    for b in budgets:
        actual = round(actuals.get(b["category"], 0), 2)
        rows.append({**b, "actual": actual, "pct": round(actual / b["amount"] * 100, 1) if b["amount"] else 0,
                     "over": actual > b["amount"]})
    cols = [("period", "Period", "text"), ("category", "Category", "text"), ("amount", "Budget", "money"),
            ("actual", "Actual", "money"), ("pct", "% used", "num"), ("over", "Over budget", "text")]
    return f"Budgets — {period}", cols, rows, [{"label": "Budgeted", "value": sum(b["amount"] for b in budgets), "money": True},
                                               {"label": "Actual spend", "value": sum(r["actual"] for r in rows), "money": True}]


async def fetch_ai_spend(p, user):
    rows = await db.transactions.find(
        {"type": "expense", "$or": [{"category": "ai"}, {"ai_tool": {"$nin": [None, ""]}}]}, {"_id": 0}
    ).sort("date", -1).to_list(200000)
    rows = (await visible(user)).only("transactions", rows)
    cmap, pmap = await name_maps()
    for r in rows:
        r["client_name"] = cmap.get(r.get("client_id"), "")
        r["project_name"] = pmap.get(r.get("project_id"), "")
        r["ai_tool"] = r.get("ai_tool") or "Other AI"
    cols = [("date", "Date", "text"), ("ai_tool", "Tool", "text"), ("description", "Description", "text"),
            ("client_name", "Client", "text"), ("project_name", "Project", "text"), ("amount", "Amount", "money")]
    return "AI Spend", cols, rows, [{"label": "AI transactions", "value": len(rows)},
                                    {"label": "Total AI spend", "value": sum(r["amount"] for r in rows), "money": True}]


async def fetch_marketing(p, user):
    campaigns = (await visible(user)).only("campaigns", await db.campaigns.find({}, {"_id": 0}).to_list(20000))
    income = await db.transactions.find({"type": "income", "campaign_id": {"$nin": [None, ""]}}, {"_id": 0}).to_list(200000)
    cmap, _ = await name_maps()
    rev = {}
    for x in income:
        rev[x["campaign_id"]] = rev.get(x["campaign_id"], 0) + x["amount"]
    for c in campaigns:
        c["attributed_revenue"] = round(rev.get(c["id"], 0), 2)
        c["roi"] = round(c["attributed_revenue"] / c["spend"], 2) if c.get("spend") else 0
        c["client_name"] = cmap.get(c.get("client_id"), "") if c.get("client_id") else ""
    campaigns.sort(key=lambda c: -(c.get("spend") or 0))
    cols = [("name", "Campaign", "text"), ("channel", "Channel", "text"), ("period", "Period", "text"),
            ("client_name", "Client", "text"), ("spend", "Spend", "money"),
            ("attributed_revenue", "Attributed revenue", "money"), ("roi", "ROI (x)", "num")]
    ts = sum((c.get("spend") or 0) for c in campaigns)
    tr = sum(c["attributed_revenue"] for c in campaigns)
    return "Marketing Financials", cols, campaigns, [
        {"label": "Total spend", "value": ts, "money": True}, {"label": "Attributed revenue", "value": tr, "money": True},
        {"label": "Overall ROI", "value": f"{round(tr / ts, 2) if ts else 0}x"}]


async def fetch_project_profit(p, user):
    pq = {"team_member_ids": user["id"]} if user["role"] == "pm" else {}
    sees = await visible(user)
    projects = [x for x in await db.projects.find(pq, {"_id": 0}).to_list(20000) if sees.project(x["id"])]
    tx = await db.transactions.find({"project_id": {"$nin": [None, ""]}}, {"_id": 0}).to_list(200000)
    by_p = {}
    for x in tx:
        by_p.setdefault(x["project_id"], []).append(x)
    cmap, _ = await name_maps()
    rows = [_profit_row(pr, by_p) for pr in projects]
    for r in rows:
        r["client_name"] = "Internal" if r.get("kind") == "internal" else cmap.get(r.get("client_id"), "")
    rows.sort(key=lambda r: -r["net"])
    cols = [("project_name", "Project", "text"), ("client_name", "Client", "text"), ("status", "Status", "text"),
            ("budget", "Budget", "money"), ("revenue", "Revenue", "money"), ("linked_expenses", "Expenses", "money"),
            ("cost_allocation", "Allocation", "money"), ("net", "Net", "money"), ("margin_pct", "Margin %", "num")]
    return "Project Profit", cols, rows, [{"label": "Total revenue", "value": sum(r["revenue"] for r in rows), "money": True},
                                          {"label": "Total net", "value": sum(r["net"] for r in rows), "money": True}]


async def fetch_employee_revenue(p, user):
    projects = await db.projects.find({}, {"_id": 0, "id": 1, "team_member_ids": 1}).to_list(20000)
    team_map = {pr["id"]: (pr.get("team_member_ids") or []) for pr in projects}
    sees = await visible(user)
    income = [x for x in await db.transactions.find({"type": "income", "project_id": {"$nin": [None, ""]}}, {"_id": 0}).to_list(200000) if sees.project(x["project_id"])]
    users = await db.users.find({}, {"_id": 0, "id": 1, "name": 1, "role": 1}).to_list(20000)
    umap = {u["id"]: u for u in users}
    totals = {}
    for x in income:
        members = team_map.get(x["project_id"], [])
        if not members:
            continue
        for uid in members:
            totals[uid] = totals.get(uid, 0) + x["amount"] / len(members)
    rows = [{"name": umap.get(uid, {}).get("name", "Former member"), "role": umap.get(uid, {}).get("role", ""),
             "revenue": round(v, 2)} for uid, v in sorted(totals.items(), key=lambda i: -i[1])]
    cols = [("name", "Team member", "text"), ("role", "Role", "text"), ("revenue", "Attributed revenue", "money")]
    return "Employee Revenue", cols, rows, [{"label": "Attributed total", "value": sum(r["revenue"] for r in rows), "money": True}]


async def fetch_leads(p, user):
    q = {}
    if p.get("stage"):
        q["stage"] = p["stage"]
    if p.get("source"):
        q["source"] = p["source"]
    if p.get("owner"):
        q["owner_id"] = p["owner"]
    from permissions import branch_scope
    from locations_util import branch_names
    scope = branch_scope(user)   # leads outside the person's locations never leave in an export
    if p.get("branch") and p["branch"] != "all" and (scope is None or p["branch"] in scope):
        q["branch_id"] = p["branch"]
    elif scope is not None:
        q["branch_id"] = {"$in": scope}
    rows = await db.leads.find(q, {"_id": 0}).sort("created_at", -1).to_list(20000)
    umap = await _umap()
    bnames = await branch_names()
    for l in rows:
        l["owner_name"] = umap.get(l.get("owner_id"), "")
        l["branch_name"] = bnames.get(l.get("branch_id"), "")
        l["created"] = ist_day(l.get("created_at"))
    cols = [("name", "Lead", "text"), ("company", "Company", "text"), ("stage", "Stage", "text"),
            ("source", "Source", "text"), ("estimated_value", "Est. value", "money"),
            ("owner_name", "Owner", "text"), ("branch_name", "Location", "text"), ("city", "City", "text"), ("follow_up_date", "Follow-up", "text"),
            ("created", "Created", "text")]
    return "Sales Pipeline", cols, rows, [{"label": "Leads", "value": len(rows)},
                                          {"label": "Pipeline value", "value": sum((l.get("estimated_value") or 0) for l in rows), "money": True},
                                          {"label": "Won", "value": sum(1 for l in rows if l["stage"] == "won")}]


async def fetch_quotes(p, user):
    from routes_sales import list_quotes
    rows = await list_quotes(status=p.get("status"), lead_id=p.get("lead_id"), client_id=p.get("client_id"), user=user)
    for r in rows:
        r["for_name"] = r.get("lead_name") or r.get("client_name") or ""
        r["created"] = ist_day(r.get("created_at"))
    cols = [("number", "Number", "text"), ("title", "Title", "text"), ("for_name", "For", "text"),
            ("status", "Status", "text"), ("validity_date", "Valid until", "text"),
            ("subtotal", "Subtotal", "money"), ("gst_amount", "GST", "money"), ("total", "Total", "money")]
    return "Quotes", cols, rows, [{"label": "Quotes", "value": len(rows)},
                                  {"label": "Total value", "value": sum((r.get("total") or 0) for r in rows), "money": True},
                                  {"label": "Accepted", "value": sum(1 for r in rows if r["status"] == "accepted")}]


async def fetch_targets(p, user):
    q = {"period": p["period"]} if p.get("period") else {}
    rows = await targets_with_actuals(q, await visible(user))
    for r in rows:
        r["on_track_label"] = "On track" if r.get("on_track") else "Behind"
    cols = [("user_name", "Owner", "text"), ("scope", "Scope", "text"), ("period", "Period", "text"),
            ("amount", "Target", "money"), ("actual", "Actual", "money"), ("pct", "% achieved", "num"),
            ("on_track_label", "Status", "text")]
    return "Targets vs Actuals", cols, rows, [{"label": "Targets", "value": len(rows)},
                                              {"label": "On track", "value": sum(1 for r in rows if r.get("on_track"))}]


async def fetch_employees(p, user):
    from routes_employees import directory
    rows = await directory(role=p.get("role"), city=p.get("city"), search=p.get("search"), user=user)
    cols = [("name", "Name", "text"), ("email", "Email", "text"), ("role", "Role", "text"),
            ("designation", "Designation", "text"), ("department", "Department", "text"),
            ("city", "City", "text"), ("phone", "Phone", "text"), ("join_date", "Joined", "text"),
            ("skills", "Skills", "text")]
    return "Team Directory", cols, rows, [{"label": "Team members", "value": len(rows)}]


async def fetch_partnerships(p, user):
    rows = [enrich_partnership(r) for r in await db.partnerships.find({}, {"_id": 0}).sort("name", 1).to_list(20000)]
    cols = [("name", "Partner", "text"), ("partner_type", "Type", "text"), ("category", "Category", "text"),
            ("cost", "Cost", "money"), ("billing_cycle", "Cycle", "text"), ("renewal_date", "Renews", "text"),
            ("days_to_renewal", "Days left", "num"), ("status", "Status", "text"), ("unused_value", "Unused benefits", "money")]
    return "Partnerships", cols, rows, [
        {"label": "Partnerships", "value": len(rows)},
        {"label": "Renewing ≤60d", "value": sum(1 for r in rows if r.get("renewing_soon"))},
        {"label": "Unused benefit value", "value": sum(r["unused_value"] for r in rows if r.get("status") == "active"), "money": True}]


async def fetch_ai_agents(p, user):
    from routes_agents import list_agents
    rows = await list_agents(status=p.get("status"), platform=p.get("platform"), assignee=p.get("assignee"),
                             search=p.get("search"), user=user)
    for r in rows:
        r["assigned_to"] = "Everyone" if r.get("open_to_all") else ", ".join(a["name"] for a in (r.get("assignees") or []))
        r["runs_30d"] = r["stats"]["runs_30d"]
        r["hours_saved_30d"] = r["stats"]["hours_saved_30d"]
        r["last_used"] = r["stats"]["last_used_at"] or "Never"
    cols = [("name", "Agent", "text"), ("platform", "Platform", "text"), ("agent_type", "Type", "text"),
            ("status", "Status", "text"), ("owner_name", "Owner", "text"), ("assigned_to", "Assigned to", "text"),
            ("monthly_cost", "Monthly cost", "money"), ("runs_30d", "Runs (30d)", "num"),
            ("hours_saved_30d", "Hours saved (30d)", "num"), ("cost_per_hour_saved", "Cost / hour saved", "money"),
            ("last_used", "Last used", "text")]
    return "AI Agents", cols, rows, [
        {"label": "Agents", "value": len(rows)},
        {"label": "Monthly cost", "value": sum((r.get("monthly_cost") or 0) for r in rows if r.get("status") == "active"), "money": True},
        {"label": "Hours saved (30d)", "value": round(sum(r["hours_saved_30d"] for r in rows), 1)},
        {"label": "Idle agents", "value": sum(1 for r in rows if r.get("idle"))}]


async def fetch_org_structure(p, user):
    from routes_org import _people_index
    nodes = await db.org_nodes.find({}, {"_id": 0}).sort("order", 1).to_list(3000)
    people = await _people_index()
    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(100)}
    by_id = {n["id"]: n for n in nodes}
    loc = p.get("branch")
    title = "Organisation Structure"
    if loc:
        # keep boxes tagged to this location or holding someone based there, plus everything above them
        keep = set()
        for n in nodes:
            if n.get("branch_id") == loc or any(people.get(x, {}).get("branch_id") == loc for x in n.get("person_ids") or []):
                cur = n
                while cur and cur["id"] not in keep:
                    keep.add(cur["id"])
                    cur = by_id.get(cur.get("parent_id"))
        nodes = [n for n in nodes if n["id"] in keep]
        title = f"Organisation Structure — {bnames.get(loc, 'Location')}"
    children = {}
    for n in nodes:
        children.setdefault(n.get("parent_id") if n.get("parent_id") in by_id else None, []).append(n)
    rows = []

    def who(n):
        ids = [x for x in n.get("person_ids") or [] if x in people]
        if loc and n.get("parent_id"):
            ids = [x for x in ids if people[x].get("branch_id") == loc]
        return ", ".join(people[x]["name"] + ("" if loc else f" ({bnames.get(people[x].get('branch_id'), '—')})") for x in ids) or "—"

    def walk(parent_id, depth):
        for n in children.get(parent_id, []):
            parent = by_id.get(n.get("parent_id"))
            rows.append({"title": ("    " * depth) + n["title"], "kind": n.get("kind"),
                         "location": bnames.get(n.get("branch_id"), "All locations"),
                         "people": who(n),
                         "reports_to": parent["title"] if parent else "—",
                         "responsibilities": "; ".join(n.get("responsibilities") or []),
                         "kpis": "; ".join(n.get("kpis") or [])})
            walk(n["id"], depth + 1)
    walk(None, 0)
    cols = [("title", "Role / department", "text"), ("kind", "Type", "text"), ("location", "Location", "text"), ("people", "People", "text"),
            ("reports_to", "Reports to", "text"), ("responsibilities", "Responsibilities", "text"), ("kpis", "KPIs", "text")]
    placed = {x for n in nodes for x in (n.get("person_ids") or [])}
    if loc:
        placed = {x for x in placed if people.get(x, {}).get("branch_id") == loc}
    return title, cols, rows, [
        {"label": "Roles & departments", "value": len(rows)},
        {"label": "People placed", "value": len(placed)}]


async def fetch_api_credits(p, user):
    from permissions import has_permission
    from routes_api_credits import list_txns, list_accounts
    if not has_permission(user, "finance.api_credits"):
        raise HTTPException(status_code=403, detail="You don't have permission for this module")
    rows = await list_txns(account_id=p.get("account_id"), kind=p.get("kind"), client_id=p.get("client_id"),
                           project_id=p.get("project_id"), start=p.get("start"), end=p.get("end"), by=p.get("by"), limit=2000, user=user)
    for r in rows:
        r["amount_txt"] = f"{r['amount']:g} {r.get('currency', '')}"
        r["units_txt"] = f"{r['units']:g} {r.get('unit_label') or ''}".strip() if r.get("units") is not None else ""
    accts = await list_accounts(user=user)
    cols = [("date", "Date", "text"), ("account_name", "Account", "text"), ("kind", "Type", "text"), ("amount_txt", "Amount", "text"),
            ("amount_inr", "Amount (INR)", "money"), ("units_txt", "Units", "text"), ("client_name", "Client", "text"),
            ("project_name", "Project", "text"), ("agent_name", "AI agent", "text"), ("note", "Note", "text")]
    return "API Credits", cols, rows, [
        {"label": "Accounts", "value": len(accts)},
        {"label": "Prepaid balance", "value": round(sum(a["balance_inr"] or 0 for a in accts if a.get("status") == "active")), "money": True},
        {"label": "Used this month", "value": round(sum(a["used_mtd_inr"] for a in accts)), "money": True},
        {"label": "Low balance", "value": sum(1 for a in accts if a["low_balance"])}]


async def fetch_ai_clients(p, user):
    """What each client used in a month, one column for every LLM account. In rupees and paise: a chatbot's day can cost less than a rupee."""
    from routes_api_credits import clients
    d = await clients(month=p.get("month"), user=user)
    cols = [("name", "Client", "text"), *[(a["id"], a["name"], "paise") for a in d["accounts"][:6]], ("inr", "Total", "paise"), ("last_inr", "Month before", "paise"), ("limit", "Monthly limit", "paise")]
    rows = [{**x["by_account"], "name": x["name"], "inr": x["inr"], "last_inr": x["last_inr"], "limit": x.get("limit")} for x in d["clients"]]
    rows += [{**d[k]["by_account"], "name": label, "inr": d[k]["inr"], "last_inr": d[k]["last_inr"]} for k, label in (("own", "Our own use"), ("none", "Not given to a client yet")) if d[k]["inr"] or d[k]["last_inr"]]
    return "AI use by client", cols, rows, [
        {"label": "Month", "value": date.fromisoformat(d["month"] + "-01").strftime("%B %Y")}, {"label": "Used by clients", "value": d["clients_inr"], "money": True},
        {"label": "Our own use", "value": d["own"]["inr"], "money": True}, {"label": "Not given to a client yet", "value": d["none"]["inr"], "money": True}, {"label": "Total", "value": d["total_inr"], "money": True}]


async def fetch_holidays(p, user):
    from routes_holidays import list_holidays
    rows = await list_holidays(year=int(p["year"]) if p.get("year") else None, branch=p.get("branch"), user=user)
    for r in rows:
        r["where"] = ", ".join(r["locations"])
        r["day_off_label"] = "Yes" if r["day_off"] else "Optional"
    cols = [("date", "Date", "text"), ("weekday", "Day", "text"), ("name", "Holiday", "text"), ("type_label", "Type", "text"),
            ("where", "Locations", "text"), ("day_off_label", "Day off", "text"), ("notes", "Notes", "text")]
    year = p.get("year") or str(_today().year)
    return f"Holiday Calendar {year}", cols, rows, [{"label": "Holidays", "value": len(rows)},
                                                    {"label": "Days off", "value": sum(1 for r in rows if r["day_off"])}]


async def fetch_timesheets(p, user):
    from routes_timesheets import team_sheets
    d = await team_sheets(week=p.get("week"), status=p.get("status"), branch=p.get("branch"), user=user)
    rows = [{"name": r["user"]["name"], "branch": r["branch"], "status": words(r["status"]), "days_present": r["days_present"],
             "days_leave": r["days_leave"], "work_hours": r["work_hours"], "billable_hours": r["billable_hours"],
             "billable_pct": f"{round(100 * r['billable_hours'] / r['work_hours'])}%" if r["work_hours"] else "—",
             "submitted": ist_minute(r["submitted_at"]) or "—"} for r in d["rows"]]
    cols = [("name", "Person", "text"), ("branch", "Location", "text"), ("status", "Status", "text"), ("days_present", "Days present", "num"),
            ("days_leave", "Leave", "num"), ("work_hours", "Hours", "num"), ("billable_hours", "Billable hours", "num"),
            ("billable_pct", "Billable %", "text"), ("submitted", "Submitted", "text")]
    c = d["counts"]
    return f"Timesheets — week of {d['week_start']}", cols, rows, [
        {"label": "Approved", "value": (c.get("approved") or 0)}, {"label": "Waiting", "value": (c.get("submitted") or 0)},
        {"label": "Not submitted", "value": (c.get("not_started") or 0) + (c.get("draft") or 0) + (c.get("rejected") or 0)},
        {"label": "Hours logged", "value": round(sum(r["work_hours"] for r in d["rows"]), 1)}]


async def fetch_attendance(p, user):
    from routes_daily import attendance_month
    d = await attendance_month(month=p.get("month"), branch=p.get("branch"), user=user)
    rows = []
    for r in d["rows"]:
        t = r["totals"]
        rows.append({"name": r["user"]["name"], "branch": r["branch"], "present": t["present"], "late": t["late"], "wfh": t["wfh"],
                     "leave": t["leave"], "absent": t["absent"], "rate": f"{t['rate']}%" if t["rate"] is not None else "—",
                     "avg_check_in": t["avg_check_in"] or "—", "hours": t["hours"], "reports": t["reports"]})
    cols = [("name", "Person", "text"), ("branch", "Location", "text"), ("present", "Days present", "num"), ("late", "Late", "num"),
            ("wfh", "WFH", "num"), ("leave", "Leave", "num"), ("absent", "Absent", "num"), ("rate", "Attendance", "text"),
            ("avg_check_in", "Avg check-in", "text"), ("hours", "Hours", "num"), ("reports", "Reports filed", "num")]
    return f"Attendance — {d['month']}", cols, rows, [
        {"label": "People", "value": len(rows)}, {"label": "Working days so far", "value": d["working_days"]}] + [
        {"label": b["name"], "value": f"{b['rate']}%"} for b in d["by_branch"][:4]]


async def fetch_logs(p, user):
    q = await mine_only(logs_query(p.get("user_id"), p.get("action"), p.get("entity_type"), p.get("date_from"), p.get("date_to")), user)
    rows = await db.activity_logs.find(q, {"_id": 0}).sort("timestamp", -1).to_list(20000)
    for r in rows:
        r["when"] = ist_minute(r.get("timestamp"))
    cols = [("when", "When", "text"), ("user_name", "User", "text"), ("role", "Role", "text"),
            ("action", "Action", "text"), ("entity_type", "Entity", "text"), ("entity_name", "Record", "text")]
    return "Activity Logs", cols, rows, [{"label": "Log entries in export", "value": len(rows)}]


async def fetch_assets(p, user):
    from routes_assets import list_assets
    rows = await list_assets(asset_type=p.get("asset_type"), status=p.get("status"), branch_id=p.get("branch_id"), assigned_to=p.get("assigned_to"),
                             search=p.get("search"), user=user)
    for r in rows:
        r["assigned"] = r.get("assigned_to_name") or r.get("assigned_location") or "—"
    cols = [("code", "Code", "text"), ("name", "Asset", "text"), ("asset_type", "Type", "text"),
            ("serial_no", "Serial", "text"), ("status", "Status", "text"), ("branch_name", "Location", "text"), ("assigned", "Assigned to", "text"),
            ("purchase_value", "Value", "money"), ("purchase_date", "Purchased", "text"),
            ("next_maintenance_date", "Next maintenance", "text")]
    return "Assets Register", cols, rows, [
        {"label": "Assets", "value": len(rows)},
        {"label": "Total value", "value": sum((r.get("purchase_value") or 0) for r in rows), "money": True},
        {"label": "In use", "value": sum(1 for r in rows if r.get("status") == "in_use")}]


async def fetch_ad_campaigns(p, user):
    from routes_ads import list_campaigns
    rows = await list_campaigns(platform=p.get("platform"), client_id=p.get("client_id"), status=p.get("status"), user=user)
    out = []
    for c in rows:
        m = c["metrics"]
        out.append({"name": c["name"], "client_name": c["client_name"], "platform": c["platform"],
                    "status": c["status"], "budget": (c.get("budget") or 0), "spend": m["spend"],
                    "revenue": m["revenue"], "roas": m["roas"], "conversions": m["conversions"], "ctr": m["ctr"]})
    spend = sum(r["spend"] for r in out)
    revenue = sum(r["revenue"] for r in out)
    cols = [("name", "Campaign", "text"), ("client_name", "Client", "text"), ("platform", "Platform", "text"),
            ("status", "Status", "text"), ("budget", "Budget", "money"), ("spend", "Spend", "money"),
            ("revenue", "Revenue", "money"), ("roas", "ROAS", "num"), ("conversions", "Conversions", "num"), ("ctr", "CTR %", "num")]
    return "Ad Campaigns", cols, out, [
        {"label": "Campaigns", "value": len(out)}, {"label": "Spend", "value": spend, "money": True},
        {"label": "Revenue", "value": revenue, "money": True},
        {"label": "Blended ROAS", "value": round(revenue / spend, 2) if spend else 0}]


async def fetch_social_posts(p, user):
    from routes_social import list_posts
    rows = await list_posts(month=p.get("month"), client_id=p.get("client_id"), platform=p.get("platform"), status=p.get("status"), user=user)
    for r in rows:
        r["when"] = (r.get("scheduled_at") or "").replace("T", " ")[:16]
    cols = [("when", "Scheduled", "text"), ("client_name", "Client", "text"), ("platform", "Platform", "text"),
            ("content_type", "Type", "text"), ("caption", "Caption", "text"), ("status", "Status", "text"),
            ("assigned_to_name", "Assigned to", "text")]
    return "Social Media Calendar", cols, rows, [
        {"label": "Posts", "value": len(rows)},
        {"label": "Posted", "value": sum(1 for r in rows if r.get("status") == "posted")},
        {"label": "Awaiting approval", "value": sum(1 for r in rows if r.get("status") in ("planned", "in_review"))}]


async def fetch_influencers(p, user):
    from routes_influencers import list_influencers
    rows = await list_influencers(niche=p.get("niche"), booking_status=p.get("booking_status"), platform=p.get("platform"), search=p.get("search"), user=user)
    for r in rows:
        r["total_followers"] = sum((pl.get("followers") or 0) for pl in (r.get("platforms") or []))
        r["platform_list"] = ", ".join(pl["platform"] for pl in (r.get("platforms") or []))
        r["reel_rate"] = (r.get("rate_card") or {}).get("reel", 0)
        r["collab_count"] = len((r.get("collaborations") or []))
        r["collab_value"] = sum((c.get("amount") or 0) for c in (r.get("collaborations") or []))
    cols = [("name", "Influencer", "text"), ("handle", "Handle", "text"), ("niche", "Niche", "text"),
            ("platform_list", "Platforms", "text"), ("total_followers", "Followers", "num"),
            ("reel_rate", "Reel rate", "money"), ("booking_status", "Status", "text"),
            ("collab_count", "Collabs", "num"), ("collab_value", "Collab value", "money")]
    return "Influencer Directory", cols, rows, [
        {"label": "Influencers", "value": len(rows)},
        {"label": "Booked", "value": sum(1 for r in rows if r.get("booking_status") == "booked")},
        {"label": "Total collab value", "value": sum(r["collab_value"] for r in rows), "money": True}]


DATASETS = {
    "clients": {"roles": STAFF, "key": "clients", "fetch": fetch_clients},
    "projects": {"roles": ALL, "key": "projects", "fetch": fetch_projects},
    "plans": {"roles": STAFF, "key": "billing", "fetch": fetch_plans},
    "ledger": {"roles": FIN, "key": "finance.ledger", "fetch": fetch_ledger},
    "expenses": {"roles": ALL, "fetch": fetch_expenses},
    "subscriptions": {"roles": FIN, "key": "finance.subscriptions", "fetch": fetch_subscriptions},
    "budgets": {"roles": FIN, "key": "finance.budgets", "fetch": fetch_budgets},
    "ai-spend": {"roles": FIN, "key": "finance.ai_spend", "fetch": fetch_ai_spend},
    "marketing": {"roles": FIN, "key": "finance.marketing", "fetch": fetch_marketing},
    "project-profit": {"roles": ("admin", "finance", "pm"), "key": "finance.project_profit", "fetch": fetch_project_profit},
    "employee-revenue": {"roles": FIN, "key": "finance.employee_revenue", "fetch": fetch_employee_revenue},
    "leads": {"roles": SALES_READ, "key": "sales.pipeline", "fetch": fetch_leads},
    "quotes": {"roles": SALES_READ, "key": "sales.quotes", "fetch": fetch_quotes},
    "targets": {"roles": SALES_READ, "key": "sales.targets", "fetch": fetch_targets},
    "employees": {"roles": ALL, "key": "employees", "fetch": fetch_employees},
    "partnerships": {"roles": STAFF, "key": "partnerships", "fetch": fetch_partnerships},
    "logs": {"roles": ("admin",), "key": "logs", "fetch": fetch_logs},
    "assets": {"roles": FIN, "key": "assets", "fetch": fetch_assets},
    "ad-campaigns": {"roles": ("admin", "finance", "sales", "ads_manager"), "key": "ads", "fetch": fetch_ad_campaigns},
    "social-posts": {"roles": ("admin", "social_manager"), "key": "social", "fetch": fetch_social_posts},
    "influencers": {"roles": ("admin", "sales", "social_manager"), "key": "influencers", "fetch": fetch_influencers},
    "ai-agents": {"roles": ALL + ("ads_manager", "social_manager"), "key": "ai_agents", "fetch": fetch_ai_agents},
    "org-structure": {"roles": ALL + ("ads_manager", "social_manager"), "key": "org_structure", "fetch": fetch_org_structure},
    "api-credits": {"roles": ALL + ("ads_manager", "social_manager"), "key": "finance.api_credits", "fetch": fetch_api_credits},
    "ai-clients": {"roles": ALL + ("ads_manager", "social_manager"), "key": "finance.api_credits", "fetch": fetch_ai_clients},
    "attendance": {"roles": ALL + ("ads_manager", "social_manager"), "key": "daily_reports", "fetch": fetch_attendance},
    "holidays": {"roles": ALL + ("ads_manager", "social_manager"), "fetch": fetch_holidays},
    "timesheets": {"roles": ALL + ("ads_manager", "social_manager"), "key": "daily_reports", "fetch": fetch_timesheets},
}

MEDIA = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def file_response(data: bytes, base: str, fmt: str):
    filename = f"dotindot-{base}-{_today().isoformat()}.{fmt}"
    return Response(content=data, media_type=MEDIA[fmt],
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/exports/quote/{quote_id}")
async def export_quote_pdf(quote_id: str, user: dict = Depends(get_current_user)):
    if not may(user, SALES_READ, "sales.quotes"):
        raise HTTPException(status_code=403, detail="You don't have permission to download this")
    q = await db.quotes.find_one({"id": quote_id}, {"_id": 0})
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    await enrich_quotes([q])
    for_name = q.get("lead_name") or q.get("client_name") or "—"
    rows = [{"description": it["description"], "qty": it["qty"], "unit_price": it["unit_price"], "total": it["total"]}
            for it in (q.get("items") or [])]
    cols = [("description", "Description", "text"), ("qty", "Qty", "num"),
            ("unit_price", "Unit price", "money"), ("total", "Line total", "money")]
    summary = [{"label": "Subtotal", "value": (q.get("subtotal") or 0), "money": True},
               {"label": "GST (18%)" if q.get("gst_enabled") else "GST", "value": (q.get("gst_amount") or 0), "money": True},
               {"label": "Total", "value": (q.get("total") or 0), "money": True},
               {"label": "Status", "value": words(q.get("status"))}]
    subtitle = f"Quotation {q['number']} · Prepared for {for_name} · Valid until {q.get('validity_date') or 'further notice'}"
    sections = [{"title": q.get("title"), "columns": cols, "rows": rows}]
    if q.get("notes"):
        sections.append({"title": "Notes & terms", "columns": [("note", "", "text")], "rows": [{"note": q["notes"]}]})
    data = build_pdf(f"Quotation {q['number']}", subtitle, sections, summary=summary, generated_by=user.get("name", ""))
    await log_activity(user, "report_exported", "export", quote_id, f"Quote PDF {q['number']}")
    return file_response(data, f"quote-{q['number']}", "pdf")


FILTERS = {"branch": ("Location", "branches"), "branch_id": ("Location", "branches"), "client_id": ("Client", "clients"), "project_id": ("Project", "projects"),
           "account_id": ("Account", "api_accounts"), "user_id": ("Person", "users"), "owner": ("Owner", "users"), "assignee": ("Assigned to", "users"),
           "assigned_to": ("Assigned to", "users"), "team_member": ("Team member", "users"), "start": ("From", None), "date_from": ("From", None),
           "end": ("To", None), "date_to": ("To", None)}


async def _filters_in_words(params: dict) -> str:
    """"Location: Dotindot Erode, Status: Open" for the line under the title."""
    out = []
    for k, v in params.items():
        label, coll = FILTERS.get(k, (k.replace("_", " ").capitalize(), None))
        found = await db[coll].find_one({"id": v}, {"_id": 0, "name": 1}) if coll else None
        out.append(f"{label}: {found['name'] if found else 'None' if v == 'none' else str(v).replace('_', ' ')}")
    return ", ".join(out)


@router.get("/exports/{dataset}")
async def export_dataset(dataset: str, request: Request, format: str = "xlsx", user: dict = Depends(get_current_user)):
    spec = DATASETS.get(dataset)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown export dataset")
    if not may(user, spec["roles"], *([spec["key"]] if spec.get("key") else [])):
        raise HTTPException(status_code=403, detail="You don't have permission to download this")
    if format not in MEDIA:
        raise HTTPException(status_code=400, detail="format must be pdf or xlsx")
    params = {k: v for k, v in request.query_params.items() if k != "format" and v not in ("", "all", None)}
    title, cols, rows, summary = await spec["fetch"](params, user)
    filter_note = await _filters_in_words(params)
    subtitle = f"{len(rows)} records" + (f" · Filters: {filter_note}" if filter_note else " · All records")
    sections = [{"title": None, "columns": cols, "rows": rows}]
    if format == "pdf":
        data = build_pdf(title, subtitle, sections, summary=summary, generated_by=user.get("name", ""))
    else:
        data = build_xlsx(title, sections, summary=summary, generated_by=user.get("name", ""))
    await log_activity(user, "report_exported", "export", dataset, f"{title} ({format.upper()}, {len(rows)} rows)")
    return file_response(data, dataset, format)
