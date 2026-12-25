import re
from datetime import timedelta, date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from database import db
from clock import ist_today
from locations_util import project_location, tx_location
from permissions import ceo_scope, require_permission
from routes_sales import OPEN_STAGES

router = APIRouter()

ACTIVE_PROJECT_STATUSES = ("kickoff", "in_progress", "review")


def _today() -> date:
    return ist_today()


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    return date(y, m % 12 + 1, 1)


def month_end(d: date) -> date:
    return add_months(d, 1) - timedelta(days=1)


def ceo_ranges(period: str):
    t = _today()
    if period == "quarter":
        qs = (t.month - 1) // 3 * 3 + 1
        start = date(t.year, qs, 1)
        prev_end = start - timedelta(days=1)
        pqs = (prev_end.month - 1) // 3 * 3 + 1
        prev_start = date(prev_end.year, pqs, 1)
    elif period == "ytd":
        start = date(t.year, 1, 1)
        prev_start, prev_end = date(t.year - 1, 1, 1), date(t.year - 1, 12, 31)
    elif period == "last_6_months":
        start = add_months(t.replace(day=1), -5)
        prev_start = add_months(start, -6)
        prev_end = start - timedelta(days=1)
    else:  # this_month
        start = t.replace(day=1)
        prev_end = start - timedelta(days=1)
        prev_start = prev_end.replace(day=1)
    prev_end = min(prev_end, prev_start + (t - start))        # the 10th of this month is compared with the 10th of the last, not with all of it
    return start.isoformat(), t.isoformat(), prev_start.isoformat(), prev_end.isoformat()


def pct_change(cur, prev):
    if prev in (0, None):
        return None
    return round((cur - prev) / abs(prev) * 100, 1)


def sums_in(tx, start, end):
    income = expense = 0
    for x in tx:
        d = x.get("date") or ""
        if start <= d <= end:
            if x["type"] == "income":
                income += x["amount"]
            else:
                expense += x["amount"]
    return round(income, 2), round(expense, 2)


def ceo_locations(user: dict, branch: Optional[str]):
    """Which locations a CEO view covers: None = the whole company; else a list. A location CEO only ever gets theirs."""
    scope = ceo_scope(user)
    if branch and branch != "all":
        if scope is not None and branch not in scope:
            raise HTTPException(status_code=403, detail="That location isn't one of yours")
        return [branch]
    return scope


@router.get("/ceo/dashboard")
async def ceo_dashboard(period: str = Query("this_month"), branch: str = Query(None), user: dict = Depends(require_permission("ceo_dashboard"))):
    return await ceo_data(period, branch, user)


async def ceo_data(period: str, branch: Optional[str], user: dict) -> dict:
    if period not in ("this_month", "quarter", "ytd", "last_6_months"):
        raise HTTPException(status_code=400, detail="Period is this_month, quarter, ytd or last_6_months")
    locs = ceo_locations(user, branch)
    start, end, prev_start, prev_end = ceo_ranges(period)
    t = _today()
    trend_months = [add_months(t.replace(day=1), -i) for i in range(5, -1, -1)]

    tx = await db.transactions.find({"date": {"$gte": min(prev_start, trend_months[0].isoformat())}}, {"_id": 0}).to_list(200000)
    clients = await db.clients.find({}, {"_id": 0, "credentials": 0}).to_list(20000)
    leads = await db.leads.find({}, {"_id": 0}).to_list(20000)
    users = await db.users.find({"is_active": True, "deleted": {"$ne": True}}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "branch_assignments": 1, "role": 1}).to_list(20000)
    projects = await db.projects.find({}, {"_id": 0, "id": 1, "status": 1, "team_member_ids": 1, "client_id": 1, "kind": 1, "branch_id": 1,
                                           "billing_type": 1, "recurring_amount": 1, "billing_cycle": 1, "start_date": 1, "end_date": 1}).to_list(20000)

    if locs is not None:
        lset = set(locs)
        _cb = {c["id"]: c.get("branch_id") for c in clients}
        _pl = {p["id"]: project_location(p, _cb) for p in projects}
        clients = [c for c in clients if c.get("branch_id") in lset]
        tx = [x for x in tx if tx_location(x, _pl, _cb) in lset]
        leads = [l for l in leads if l.get("branch_id") in lset]
        projects = [p for p in projects if _pl.get(p["id"]) in lset]
        from routes_daily import _home_branch
        users = [u for u in users if _home_branch(u) in lset]

    income, expense = sums_in(tx, start, end)
    prev_income, prev_expense = sums_in(tx, prev_start, prev_end)

    # 1. MRR / ARR: 6-month trend and how it changed in the period — the same maths as Finance → MRR & ARR and the MRR & ARR report
    from unit_economics import acquisition_data, acquisition_totals, acquisition_trend, mrr_period, recurring_projects
    lset = None if locs is None else set(locs)
    rclients, rprojects = await recurring_projects(lset)
    mp = mrr_period(rclients, rprojects, date.fromisoformat(start), date.fromisoformat(end), trend_months=6)
    mrr_trend = [{"month": x["month"], "value": x["mrr"]} for x in mp["trend"][-6:]]
    mrr = mp["mrr"]

    # 2. CAC = marketing ledger spend in period ÷ new customers won in period (repeat business left out) — as in the CAC report
    acq = await acquisition_data(min(prev_start, trend_months[0].isoformat()), end, lset, with_pay=False)
    cur_a, prev_a = acquisition_totals(acq, start, end), acquisition_totals(acq, prev_start, prev_end)
    spend, new_won, cac, prev_cac = cur_a["spend"], cur_a["customers"], cur_a["cac"], prev_a["cac"]
    cac_trend = [{"month": x["month"], "value": x["cac"], "spend": x["spend"], "customers": x["customers"]}
                 for x in acquisition_trend(acq, [(m.year, m.month) for m in trend_months])]

    # 3. Revenue per employee
    headcount = len(users)
    rpe = round(income / headcount, 2) if headcount else 0
    prev_rpe = round(prev_income / headcount, 2) if headcount else 0

    # 4. Retention / churn (from current status counts)
    churned = sum(1 for c in clients if c.get("status") == "churned")
    churn_rate = round(churned / len(clients) * 100, 1) if clients else 0

    # 5. Margin + trend
    margin = round((income - expense) / income * 100, 1) if income else None
    prev_margin = round((prev_income - prev_expense) / prev_income * 100, 1) if prev_income else None
    margin_trend = []
    for m in trend_months:
        ms, me = m.isoformat(), min(month_end(m), t).isoformat()
        mi, mx = sums_in(tx, ms, me)
        margin_trend.append({"month": ms[:7], "income": mi, "expense": mx,
                             "margin_pct": round((mi - mx) / mi * 100, 1) if mi else None})   # no income → no margin (a gap, not 0%)

    # 6. Pipeline
    open_leads = [l for l in leads if l["stage"] in OPEN_STAGES]
    by_stage = []
    for s in OPEN_STAGES:
        rows = [l for l in open_leads if l["stage"] == s]
        by_stage.append({"stage": s, "count": len(rows), "value": round(sum((l.get("estimated_value") or 0) for l in rows), 2)})

    # 7. Headcount & utilization
    active_projects = [p for p in projects if p["status"] in ACTIVE_PROJECT_STATUSES]
    utilized_ids = {uid for p in active_projects for uid in (p.get("team_member_ids") or [])}
    utilized = sum(1 for u in users if u["id"] in utilized_ids)
    utilization = round(utilized / headcount * 100, 1) if headcount else 0

    # 8. Global expansion: revenue by region in period
    cregion = {c["id"]: (c.get("region") or "Unassigned") for c in clients}
    region_rev, region_clients = {}, {}
    for c in clients:
        region_clients[cregion[c["id"]]] = region_clients.get(cregion[c["id"]], 0) + 1
    for x in tx:
        if x["type"] == "income" and x.get("client_id") and start <= (x.get("date") or "") <= end:
            r = cregion.get(x["client_id"], "Unassigned")
            region_rev[r] = region_rev.get(r, 0) + x["amount"]
    by_region = [{"region": r, "revenue": round(v, 2), "clients": region_clients.get(r, 0)}
                 for r, v in sorted(region_rev.items(), key=lambda i: -i[1])]

    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(200)}

    # 9. Team cost: what payslips for the period's months cost (employer cost), for people based at these locations
    slips = await db.payslips.find({"month": {"$gte": start[:7], "$lte": end[:7]}}, {"_id": 0, "user_id": 1, "employer_cost": 1}).to_list(20000)
    if locs is not None:
        from routes_daily import _home_branch
        homes = {u["id"]: _home_branch(u) for u in await db.users.find({}, {"_id": 0, "id": 1, "branch_id": 1, "branch_assignments": 1}).to_list(20000)}
        slips = [x for x in slips if homes.get(x["user_id"]) in set(locs)]
    team_cost = round(sum(float(x.get("employer_cost") or 0) for x in slips), 2)
    return {
        "period": period,
        "scope": {"locations": None if locs is None else [{"id": b, "name": bnames.get(b, "")} for b in locs],
                  "label": "All locations" if locs is None else ", ".join(bnames.get(b, "") for b in locs) or "No locations",
                  "company_wide_costs_excluded": locs is not None},
        "range": {"start": start, "end": end},
        "prev_range": {"start": prev_start, "end": prev_end},
        "mrr": {
            "value": mrr, "arr": round(mrr * 12, 2), "trend": mrr_trend,
            "start": mp["start_mrr"], "net_new": mp["net_new"], "growth_pct": mp["growth_pct"], "nrr_pct": mp["nrr_pct"],
            "new": mp["new"], "expansion": mp["expansion"], "contraction": mp["contraction"], "churn": mp["churn"], "bridge": mp["bridge"],
            "formula": "Recurring projects and maintenance plans live today, each turned into a monthly amount (a quarterly fee ÷ 3, a yearly fee ÷ 12). What is on hold or paused is left out. ARR = MRR × 12.",
        },
        "cac": {
            "value": cac, "prev": prev_cac, "change_pct": pct_change(cac, prev_cac) if cac is not None and prev_cac else None,
            "marketing_spend": spend, "new_clients_won": new_won, "repeat_deals": cur_a["repeat_deals"], "trend": cac_trend,
            "formula": "Marketing expenses (ledger, category Marketing) in the period ÷ new customers won in the period (repeat business from existing clients isn't counted).",
        },
        "revenue_per_employee": {
            "value": rpe, "prev": prev_rpe, "change_pct": pct_change(rpe, prev_rpe), "headcount": headcount,
            "formula": "Total income in period ÷ active headcount.",
        },
        "retention": {
            "churn_rate_pct": churn_rate, "retained_pct": round(100 - churn_rate, 1),
            "churned": churned, "total_clients": len(clients),
            "label": "Computed from current client status counts (status-change history accrues over time).",
        },
        "margin": {
            "value_pct": margin, "prev_pct": prev_margin,
            "change": round(margin - prev_margin, 1) if margin is not None and prev_margin is not None else None,
            "income": income, "expense": expense, "prev_income": prev_income, "prev_expense": prev_expense,
            "income_change_pct": pct_change(income, prev_income), "trend": margin_trend,
        },
        "pipeline": {
            "total_value": round(sum((l.get("estimated_value") or 0) for l in open_leads), 2),
            "open_count": len(open_leads), "by_stage": by_stage,
        },
        "team": {"cost": team_cost, "payslips": len(slips),
                 "contribution": round(income - expense - team_cost, 2) if locs is not None else None,
                 "formula": "Team cost = employer cost on payslips for the period's months, for people based here. Contribution = income − "
                            "this location's expenses − its team cost (company-wide costs like rent and shared tools are not included)."},
        "utilization": {"headcount": headcount, "utilized": utilized, "rate_pct": utilization,
                        "formula": "Users assigned to ≥1 active project ÷ active headcount."},
        "regions": {"by_region": by_region, "top3": by_region[:3]},
    }


PERIOD_LABEL = {"this_month": "This month", "quarter": "This quarter", "ytd": "This year so far", "last_6_months": "Last 6 months"}


def _mon(ym: str) -> str:
    return date(int(ym[:4]), int(ym[5:7]), 1).strftime("%b %y")


def _delta(change, unit="%", invert=False, word="vs before"):
    """A change line for a headline tile: ▲/▼, the amount, and good (green) or bad (red)."""
    if change is None:
        return {"note": "Nothing to compare with", "tone": None}
    if change == 0:
        return {"note": f"No change {word}", "tone": None}
    up = change > 0
    good = up != invert
    return {"note": f"{'▲' if up else '▼'} {abs(change)}{unit} {word}", "tone": "good" if good else "bad"}


@router.get("/ceo/report.pdf")
async def ceo_report_pdf(period: str = Query("this_month"), branch: str = Query(None), user: dict = Depends(require_permission("ceo_dashboard"))):
    """The CEO report as a PDF: headline numbers and charts for one location (or all of a CEO's locations) and period."""
    from fastapi.responses import Response
    from export_engine import build_pdf, inr
    from routes_scores import location_scores
    from auth import log_activity
    d = await ceo_data(period, branch, user)
    scores = await location_scores(user)
    want = None if d["scope"]["locations"] is None else {x["id"] for x in d["scope"]["locations"]}
    m, t, mrr, cac = d["margin"], d["team"], d["mrr"], d["cac"]
    exp_change = pct_change(m["expense"], m["prev_expense"])

    summary = [
        {"label": "Income", "value": m["income"], "money": True, **_delta(m["income_change_pct"])},
        {"label": "Expenses", "value": m["expense"], "money": True, **_delta(exp_change, invert=True)},
        {"label": "Profit margin", "value": f"{m['value_pct']}%" if m["value_pct"] is not None else "—", **_delta(m["change"], unit=" pts")},
        {"label": "MRR", "value": mrr["value"], "money": True, "note": f"ARR {inr(mrr['arr'])}"},
        {"label": "Open pipeline", "value": d["pipeline"]["total_value"], "money": True, "note": f"{d['pipeline']['open_count']} open leads"},
        {"label": "Cost to win a client", "value": cac["value"] if cac["value"] is not None else "—", "money": cac["value"] is not None,
         **(_delta(cac["change_pct"], invert=True) if cac["change_pct"] is not None else
            {"note": f"{cac['new_clients_won']} new customer{'s' if cac['new_clients_won'] != 1 else ''}", "tone": None})},
    ]
    if t["contribution"] is not None:
        summary.insert(3, {"label": "Contribution", "value": t["contribution"], "money": True, "note": f"After {inr(t['cost'])} team cost"})

    six = [{"name": _mon(x["month"]), **x} for x in m["trend"]]
    charts = [
        {"type": "bar", "title": "Income and expenses by month", "sub": "Last 6 months, from the ledger", "fmt": "money", "data": six,
         "keys": ["income", "expense"], "names": {"income": "Income", "expense": "Expenses"}},
        {"type": "line", "title": "Profit margin by month", "sub": "(Income − expenses) ÷ income", "fmt": "pct", "data": six,
         "keys": ["margin_pct"], "names": {"margin_pct": "Margin"}},
        {"type": "area", "title": "Recurring revenue (MRR)", "sub": "Last 6 months, from recurring projects and maintenance plans", "fmt": "money",
         "data": [{"name": _mon(x["month"]), "value": x["value"]} for x in mrr["trend"]]},
        {"type": "bridge", "title": "How MRR changed this period", "sub": "New and growing clients, minus shrinking and leaving ones", "fmt": "money",
         "data": mrr["bridge"]},
        {"type": "hbar", "title": "Sales pipeline by stage", "sub": f"{d['pipeline']['open_count']} open leads", "fmt": "money",
         "data": [{"name": x["stage"].replace("_", " ").capitalize(), "value": x["value"]} for x in d["pipeline"]["by_stage"]]},
        {"type": "line", "title": "Cost to win a client (CAC)", "sub": "Marketing spend ÷ new customers · a gap means none won that month", "fmt": "money",
         "data": [{"name": _mon(x["month"]), "value": x["value"]} for x in cac["trend"]]},
    ]
    scored = [l for l in scores["locations"] if (want is None or l["id"] in want)]
    band = {"strong": "Strong", "steady": "Steady", "attention": "Needs attention"}
    if scored:
        charts.append({"type": "hbar", "title": "Location score", "sub": "This month so far, out of 100", "fmt": "num",
                       "data": [{"name": f"{l['name']} · {band.get(l['band'], 'Not scored')}", "value": l["score"]} for l in scored if l["score"] is not None]
                       or [{"name": l["name"], "value": None} for l in scored]})
    ret, ut = d["retention"], d["utilization"]
    charts.append({"type": "meters", "title": "Clients and team", "sub": "As a share, out of 100%",
                   "data": [{"name": "Clients kept", "value": ret["retained_pct"], "note": f"{ret['churned']} of {ret['total_clients']} clients have left"},
                            {"name": "Team on active projects", "value": ut["rate_pct"], "note": f"{ut['utilized']} of {ut['headcount']} people"},
                            {"name": "Net revenue retention", "value": mrr["nrr_pct"], "color": "#2a78d6",
                             "note": "What clients paying at the start of the period pay now" if mrr["nrr_pct"] is not None else "No recurring clients at the start"}]})
    if scored:
        parts = [("sales", "Sales"), ("collections", "Collections"), ("delivery", "Delivery"), ("clients", "Clients"), ("attendance", "Attendance")]
        charts.append({"type": "heat", "title": "Location score breakdown", "sub": "Each part out of 100 · darker is better · — means not enough data", "wide": True,
                       "rows": [l["name"] for l in scored], "cols": [lab for _, lab in parts],
                       "values": [[({p["key"]: p for p in l["parts"]}.get(k) or {}).get("score") for k, _ in parts] for l in scored]})
    if d["regions"]["by_region"]:
        charts.append({"type": "hbar", "title": "Income by region", "sub": "Client income in the period", "fmt": "money", "wide": True,
                       "data": [{"name": r["region"], "value": r["revenue"]} for r in d["regions"]["by_region"][:8]]})
    notes = [mrr["formula"], cac["formula"],
             "Profit margin = (income − expenses) ÷ income, from the ledger. Changes compare with the period before.",
             f"Revenue per person this period: {inr(d['revenue_per_employee']['value'])} across {d['revenue_per_employee']['headcount']} people."]
    if d["scope"]["company_wide_costs_excluded"]:
        notes.append(t["formula"] + " Company-wide costs (rent, shared tools, payroll not tied to a location) are not in these figures.")
    subtitle = f"{d['scope']['label']} · {PERIOD_LABEL.get(period, period)} ({d['range']['start']} to {d['range']['end']}) · compared with {d['prev_range']['start']} to {d['prev_range']['end']}"
    pdf = build_pdf(f"CEO report — {d['scope']['label']}", subtitle, [], summary=summary, generated_by=user["name"], charts=charts, notes=notes)
    await log_activity(user, "ceo_report_downloaded", "report", None, f"{d['scope']['label']} · {period}")
    slug = re.sub(r"[^a-z0-9]+", "-", d["scope"]["label"].lower()).strip("-")[:40] or "all"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="ceo-report-{slug}-{d["range"]["end"]}.pdf"'})
