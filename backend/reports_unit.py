"""Reports → Money: "Customer acquisition cost (CAC)" and "MRR & ARR" (maths in unit_economics.py).

Each builder returns the usual report shape {title, summary, charts, sections} plus `notes` (how the numbers are worked
out). Charts use the shared chart spec (see pdf_charts.py): the app draws them on screen and the PDF export draws the
same charts.
"""
from datetime import date
from typing import Optional

from database import db
from export_engine import inr
from permissions import has_permission
from unit_economics import acquisition, mrr_period, recurring_projects

UNIT_TEMPLATES = {
    "cac": {"name": "Customer Acquisition Cost (CAC)",
            "description": "What it costs to win a new client: marketing spend (and sales team pay) ÷ new customers, month by month, by source and location, with payback.",
            "roles": ("admin", "finance", "sales"), "perm": "finance.marketing"},
    "mrr-arr": {"name": "MRR & ARR",
                "description": "Recurring revenue over the period: MRR and ARR, new, grew, shrank and lost, net revenue retention, by service, location and client.",
                "roles": ("admin", "finance"), "perm": "finance.revenue"},
}
NEEDS_USER = set(UNIT_TEMPLATES)

GAINED, LOST, TOTAL = "#2a78d6", "#e34948", "#94A3B8"   # validated diverging pair; totals in neutral slate


def _mon(ym: str) -> str:
    return date(int(ym[:4]), int(ym[5:7]), 1).strftime("%b %y")


def _rs(v) -> str:
    return "—" if v is None else inr(v)


def _locs(branch_ids):
    return set(branch_ids) if branch_ids else None


async def tpl_cac(date_from, date_to, branch_ids=None, user=None):
    with_pay = bool(user and has_permission(user, "payroll"))
    a = await acquisition(date_from, date_to, _locs(branch_ids), with_pay=with_pay)
    names = {u["id"]: u["name"] for u in await db.users.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(20000)}
    loc = a["locations"]
    pay_on = with_pay and ((a["sales_pay"] or 0) > 0 or any((t["sales_pay"] or 0) > 0 for t in a["trend"]))
    trend = [{"name": _mon(t["month"]), **t} for t in a["trend"]]

    summary = [
        {"label": "Marketing CAC", "value": a["cac"] if a["cac"] is not None else "—", "money": a["cac"] is not None,
         "note": f"Fully loaded {_rs(a['cac_full'])}" if pay_on and a["cac_full"] is not None else "Marketing spend ÷ new customers"},
        {"label": "New customers", "value": a["customers"],
         "note": f"+ {a['repeat_deals']} repeat deal{'s' if a['repeat_deals'] != 1 else ''} not counted" if a["repeat_deals"] else "Leads won, first-time clients"},
        {"label": "Acquisition spend", "value": a["cost"] if pay_on else a["spend"], "money": True,
         "note": f"Marketing {_rs(a['spend'])} + sales pay {_rs(a['sales_pay'])}" if pay_on else "Marketing expenses in the ledger"},
        {"label": "Payback", "value": f"{a['payback_months']} months" if a["payback_months"] is not None else "—",
         "note": f"From {_rs(a['new_mrr_avg'])} average new MRR" if a["new_mrr_avg"] else "New customers bring no recurring revenue yet"},
        {"label": "Deal value per ₹1 spent", "value": f"₹{a['value_per_rupee']}" if a["value_per_rupee"] is not None else "—",
         "note": f"{_rs(a['won_value'])} won from new customers"},
    ]
    charts = [
        {"type": "line", "title": "CAC by month", "sub": "Last 12 months · a gap means no new customers that month", "fmt": "money", "data": trend,
         "keys": ["cac", "cac_full"] if pay_on else ["cac"], "names": {"cac": "Marketing CAC", "cac_full": "Fully loaded CAC"}},
        {"type": "stacked" if pay_on else "bar", "title": "Acquisition spend by month", "sub": "Last 12 months", "fmt": "money", "data": trend,
         "keys": ["spend", "sales_pay"] if pay_on else ["spend"], "names": {"spend": "Marketing", "sales_pay": "Sales team pay"}},
        {"type": "bar", "title": "New customers by month", "sub": "Last 12 months · repeat business not counted", "fmt": "num", "data": trend,
         "keys": ["customers"], "names": {"customers": "New customers"}},
        {"type": "hbar", "title": "New customers by source", "sub": "In the period", "fmt": "num",
         "data": [{"name": s["label"], "value": s["customers"]} for s in a["by_source"]]},
    ]
    if len(a["by_channel"]) > 1:
        charts.append({"type": "hbar", "title": "Marketing spend by channel", "sub": "From the campaign each expense is tagged with", "fmt": "money",
                       "data": [{"name": c["label"], "value": c["spend"]} for c in a["by_channel"]]})
    located = [r for r in a["by_location"] if r["branch_id"] and r["cac"] is not None]
    if len(located) > 1:
        charts.append({"type": "hbar", "title": "Marketing CAC by location", "sub": "Spend booked at a location ÷ its new customers", "fmt": "money",
                       "data": [{"name": r["name"], "value": r["cac"]} for r in sorted(located, key=lambda r: r["cac"])]})

    month_cols = [("month", "Month", "text"), ("spend", "Marketing spend", "money")]
    if pay_on:
        month_cols.append(("sales_pay", "Sales team pay", "money"))
    month_cols += [("customers", "New customers", "num"), ("cac", "Marketing CAC", "money")]
    if pay_on:
        month_cols.append(("cac_full", "Fully loaded CAC", "money"))
    from unit_economics import SOURCE_LABEL
    sections = [
        {"title": "Month by month", "columns": month_cols, "rows": [{**t, "month": _mon(t["month"])} for t in reversed(a["trend"])]},
        {"title": "Deals won in the period", "columns": [("date", "Won on", "text"), ("name", "Customer", "text"), ("kind", "Counted as", "text"),
                                                          ("source", "Source", "text"), ("location", "Location", "text"), ("owner", "Owner", "text"),
                                                          ("value", "Deal value", "money")],
         "rows": [{"date": w["date"], "name": w["name"], "kind": "Repeat business" if w["repeat"] else "New customer",
                   "source": SOURCE_LABEL.get(w["source"], w["source"]), "location": loc.get(w["branch_id"], "—"),
                   "owner": names.get(w["owner_id"], "—"), "value": w["value"]} for w in a["wins"]]},
        {"title": "By location", "columns": [("name", "Location", "text"), ("spend", "Marketing spend", "money"), ("customers", "New customers", "num"),
                                             ("cac", "Marketing CAC", "money")], "rows": a["by_location"]},
        {"title": "Marketing spend in the period", "columns": [("date", "Date", "text"), ("description", "Expense", "text"), ("campaign", "Campaign", "text"),
                                                                ("location", "Location", "text"), ("amount", "Amount", "money")],
         "rows": [{**r, "location": loc.get(r["branch_id"], "Company-wide")} for r in a["spend_rows"]]},
    ]
    notes = ["Marketing CAC = marketing expenses in the ledger (category Marketing) ÷ new customers won in the period.",
             "New customers = leads marked Won in the period. A lead converted into a client that already existed is repeat business and isn't counted.",
             "Payback = CAC ÷ the average monthly recurring revenue new customers bring today; one-time work counts as ₹0 a month."]
    if pay_on:
        notes.insert(1, "Fully loaded CAC adds the employer cost on payslips of people in the Sales role.")
    elif with_pay:
        notes.insert(1, "No payslips for people in the Sales role in these months, so there is no fully loaded CAC.")
    else:
        notes.insert(1, "Sales team pay is added (fully loaded CAC) for people who can see Payroll.")
    if branch_ids:
        notes.append("With locations picked, company-wide marketing spend (not booked to a location) is left out.")
    return {"title": "Customer Acquisition Cost (CAC)", "summary": summary, "charts": charts, "sections": sections, "notes": notes}


async def tpl_mrr_arr(date_from, date_to, branch_ids=None, user=None):
    clients, projects = await recurring_projects(_locs(branch_ids))
    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    r = mrr_period(clients, projects, date.fromisoformat(date_from), date.fromisoformat(date_to), bnames=bnames)
    trend = [{"name": _mon(t["month"]), **t} for t in r["trend"]]
    sign = lambda v: f"+{_rs(v)}" if v > 0 else (f"−{_rs(-v)}" if v < 0 else _rs(0))  # noqa: E731
    summary = [
        {"label": "MRR", "value": r["mrr"], "money": True, "note": f"was {_rs(r['start_mrr'])} at the start"},
        {"label": "ARR", "value": r["arr"], "money": True, "note": "MRR × 12"},
        {"label": "Net new MRR", "value": sign(r["net_new"]),
         "note": f"{r['growth_pct']:+.1f}% in the period" if r["growth_pct"] is not None else "No recurring revenue at the start",
         "tone": "good" if r["net_new"] > 0 else "bad" if r["net_new"] < 0 else None},
        {"label": "Net revenue retention", "value": f"{r['nrr_pct']}%" if r["nrr_pct"] is not None else "—",
         "note": f"Gross {r['grr_pct']}% · {r['lost_clients']} of {r['start_clients']} clients left" if r["grr_pct"] is not None else "No clients paying at the start"},
        {"label": "Recurring clients", "value": r["clients"], "note": f"{_rs(r['arpa'])} average MRR each" if r["arpa"] else "None yet"},
    ]
    charts = [
        {"type": "area", "title": "MRR by month", "sub": "Measured at each month's end (today for this month)", "fmt": "money", "data": trend,
         "keys": ["mrr"], "names": {"mrr": "MRR"}, "wide": True},
        {"type": "stacked", "title": "MRR gained and lost by month", "sub": "Gained = new clients + growth · lost = shrinking + leaving", "fmt": "money",
         "data": trend, "keys": ["gained", "lost"], "names": {"gained": "Gained", "lost": "Lost"}, "colors": {"gained": GAINED, "lost": LOST}},
        {"type": "bridge", "title": "How MRR changed in the period", "sub": f"{_mon(r['start_month'])} end → {_mon(r['end_month'])}", "fmt": "money",
         "data": r["bridge"], "colors": {"total": TOTAL, "up": GAINED, "down": LOST}},
        {"type": "hbar", "title": "MRR by service", "sub": f"At {_mon(r['end_month'])}", "fmt": "money",
         "data": [{"name": s["label"], "value": s["mrr"]} for s in r["by_service"]]},
        {"type": "hbar", "title": "Top clients by MRR", "sub": f"At {_mon(r['end_month'])}", "fmt": "money",
         "data": [{"name": c["name"], "value": c["mrr"]} for c in r["by_client"][:10]]},
    ]
    if len(r["by_location"]) > 1:
        charts.append({"type": "hbar", "title": "MRR by location", "sub": f"At {_mon(r['end_month'])}", "fmt": "money",
                       "data": [{"name": b["name"], "value": b["mrr"]} for b in r["by_location"]]})
    sections = [
        {"title": "Month by month", "columns": [("month", "Month", "text"), ("mrr", "MRR", "money"), ("new", "New", "money"), ("expansion", "Grew", "money"),
                                                ("contraction", "Shrank", "money"), ("churn", "Lost", "money"), ("net", "Net change", "money"), ("clients", "Clients", "num")],
         "rows": [{**t, "month": _mon(t["month"])} for t in reversed(r["trend"])]},
        {"title": "MRR by client", "columns": [("name", "Client", "text"), ("mrr", "MRR", "money"), ("arr", "ARR", "money"), ("share", "Share %", "num"),
                                               ("since", "Recurring since", "text")], "rows": r["by_client"]},
        {"title": "MRR by service", "columns": [("label", "Service", "text"), ("mrr", "MRR", "money")], "rows": r["by_service"]},
        {"title": "MRR by location", "columns": [("name", "Location", "text"), ("mrr", "MRR", "money")], "rows": r["by_location"]},
        {"title": "Contracts ending in the next 90 days", "columns": [("end_date", "Ends", "text"), ("client", "Client", "text"), ("project", "Project", "text"),
                                                                     ("days_left", "Days left", "num"), ("mrr", "MRR at stake", "money")], "rows": r["renewals"]},
    ]
    notes = ["MRR = recurring projects live at each month's end, each turned into a monthly amount (a quarterly fee ÷ 3, a yearly fee ÷ 12). Projects on hold are left out. ARR = MRR × 12.",
             "New = clients who weren't paying the month before; grew / shrank = existing clients paying more / less; lost = clients who stopped.",
             "Net revenue retention = what the clients paying at the start pay at the end ÷ start MRR. Gross retention counts no growth."]
    if r["paused_mrr"]:
        notes.append(f"{_rs(r['paused_mrr'])} a month is on hold and not in MRR.")
    return {"title": "MRR & ARR", "summary": summary, "charts": charts, "sections": sections, "notes": notes,
            "period_override": f"{date_from} → {r['range']['end']}"}


UNIT_BUILDERS = {"cac": tpl_cac, "mrr-arr": tpl_mrr_arr}
