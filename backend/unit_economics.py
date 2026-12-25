"""Unit economics shared by the CEO report and the Reports → "Customer acquisition cost" and "MRR & ARR" templates.
No routes here: plain maths over the ledger, the sales pipeline, payslips and recurring projects.

Customer acquisition cost (CAC)
  marketing spend  marketing expenses in the ledger (category "marketing") dated in the period, at the chosen locations
                   (company-wide spend only counts when no location is picked)
  sales team pay   employer cost on payslips of people in the Sales role for the period's months — only for people who
                   can see payroll; everyone else gets marketing-only figures
  customers won    leads marked Won in the period; a lead converted into a client that already existed is repeat
                   business and is not a new customer
  CAC              marketing spend ÷ customers won;  fully loaded CAC = (marketing spend + sales team pay) ÷ customers won
  payback          CAC ÷ the average monthly recurring revenue those new customers bring today

MRR & ARR over a period (monthly snapshots, see revenue.py)
  start MRR        MRR at the end of the month before the period;  end MRR = MRR at the end of the period's last month
                   (today, for the current month)
  movement         new + grew − shrank − lost, client by client, month by month
  NRR              what the clients who were paying at the start pay at the end ÷ start MRR (growth from them included)
  GRR              the same, counting no growth: each start client's MRR capped at what it was
"""
from datetime import date, timedelta
from typing import Dict, List, Optional, Set, Tuple

from clock import ist_day
from database import db
from locations_util import location_maps, project_location
from plain import words
from plans import plan_projects
from revenue import (SERVICES, add_months, client_mrr, ist_today, live_on, monthly, movement, mrr_in_month, month_end, to_date, ym)

SOURCE_LABEL = {"referral": "Referral", "website": "Website", "whatsapp": "WhatsApp", "ads": "Ads", "linkedin": "LinkedIn", "cold_outreach": "Cold outreach",
                "event": "Events", "other": "Other"}
CHANNEL_LABEL = {"meta": "Meta ads", "google": "Google ads", "linkedin": "LinkedIn", "other": "Other campaigns", "": "Not tagged to a campaign"}
SALES_ROLES = ("sales",)


def r2(v) -> float:
    return round(float(v or 0), 2)


def months_between(first: date, last: date, cap: int = 36) -> List[Tuple[int, int]]:
    """Calendar months from first's month to last's month, oldest first (the most recent `cap` of them)."""
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out[-cap:]


def months_ending(last: date, n: int) -> List[Tuple[int, int]]:
    return months_between(add_months(date(last.year, last.month, 1), -(n - 1)), last, cap=n)


def won_stamp(lead: dict) -> Optional[str]:
    """When a lead was won (its latest move to Won, as stored), or None if it isn't Won now."""
    if lead.get("stage") != "won":
        return None
    for h in reversed(lead.get("stage_history") or []):
        if h.get("stage") == "won" and h.get("at"):
            return str(h["at"])
    return str(lead.get("won_at") or "") or None


def won_on(lead: dict) -> Optional[str]:
    """The day a lead was won (YYYY-MM-DD), or None if it isn't Won now."""
    t = won_stamp(lead)
    return ist_day(t) if t else None


# ---------------------------------------------------------------- customer acquisition cost
async def acquisition_data(first: str, last: str, locs: Optional[Set[str]] = None, with_pay: bool = True) -> dict:
    """Everything CAC needs between two dates (YYYY-MM-DD), already narrowed to the locations (None = whole company)."""
    cb, ploc = await location_maps()
    from locations_util import tx_location
    tx = await db.transactions.find({"type": "expense", "category": "marketing", "date": {"$gte": first, "$lte": last}},
                                    {"_id": 0, "id": 1, "date": 1, "amount": 1, "description": 1, "branch_id": 1, "project_id": 1, "client_id": 1,
                                     "campaign_id": 1}).to_list(200000)
    for x in tx:
        x["_loc"] = tx_location(x, ploc, cb)
    if locs is not None:
        tx = [x for x in tx if x["_loc"] in locs]
    campaigns = {c["id"]: c for c in await db.campaigns.find({}, {"_id": 0, "id": 1, "name": 1, "channel": 1}).to_list(20000)}

    leads = await db.leads.find({"stage": "won"}, {"_id": 0, "id": 1, "name": 1, "company": 1, "source": 1, "estimated_value": 1, "branch_id": 1,
                                                    "owner_id": 1, "stage": 1, "stage_history": 1, "won_at": 1, "converted_client_id": 1}).to_list(20000)
    clients = {c["id"]: c for c in await db.clients.find({}, {"_id": 0, "id": 1, "name": 1, "created_at": 1}).to_list(20000)}
    wins = []
    for l in leads:
        stamp = won_stamp(l)
        d = ist_day(stamp) if stamp else None
        if not d or not (first <= d <= last):
            continue
        if locs is not None and l.get("branch_id") not in locs:
            continue
        cid = l.get("converted_client_id")
        cid = cid if cid and cid != "__converting__" else None
        c = clients.get(cid) if cid else None
        made = str((c or {}).get("created_at") or "")
        # repeat business: converted into a client that was already on the books when the lead was won
        wins.append({"lead_id": l["id"], "date": d, "name": (c or {}).get("name") or l.get("company") or l.get("name") or "",
                     "lead": l.get("name") or "", "client_id": cid, "source": l.get("source") or "other", "branch_id": l.get("branch_id"),
                     "owner_id": l.get("owner_id"), "value": r2(l.get("estimated_value")), "repeat": bool(made and made[:19] < stamp[:19])})

    pay: Dict[str, float] = {}
    if with_pay:
        sales_people = await db.users.find({"role": {"$in": list(SALES_ROLES)}}, {"_id": 0, "id": 1, "branch_id": 1, "branch_assignments": 1}).to_list(20000)
        if locs is not None:
            from routes_daily import _home_branch
            sales_people = [u for u in sales_people if _home_branch(u) in locs]
        ids = [u["id"] for u in sales_people]
        if ids:
            for s in await db.payslips.find({"user_id": {"$in": ids}, "month": {"$gte": first[:7], "$lte": last[:7]}},
                                            {"_id": 0, "month": 1, "employer_cost": 1}).to_list(20000):
                pay[s["month"]] = pay.get(s["month"], 0.0) + float(s.get("employer_cost") or 0)
    return {"tx": tx, "wins": wins, "pay": pay, "with_pay": with_pay, "campaigns": campaigns}


def acquisition_totals(data: dict, start: str, end: str) -> dict:
    """CAC for one period out of acquisition_data (which must cover it)."""
    spend = r2(sum(x["amount"] for x in data["tx"] if start <= (x.get("date") or "") <= end))
    pay = r2(sum(v for k, v in data["pay"].items() if start[:7] <= k <= end[:7])) if data["with_pay"] else None
    wins = [w for w in data["wins"] if start <= w["date"] <= end]
    new = [w for w in wins if not w["repeat"]]
    n = len(new)
    cost = spend + (pay or 0)
    return {"spend": spend, "sales_pay": pay, "cost": r2(cost), "customers": n, "repeat_deals": len(wins) - n,
            "cac": float(round(spend / n)) if n else None, "cac_full": float(round(cost / n)) if n and pay is not None else None,
            "won_value": r2(sum(w["value"] for w in new)), "avg_deal": r2(sum(w["value"] for w in new) / n) if n else None,
            "value_per_rupee": round(sum(w["value"] for w in new) / cost, 2) if cost else None}


def acquisition_trend(data: dict, months: List[Tuple[int, int]]) -> List[dict]:
    out = []
    for y, m in months:
        first, last = date(y, m, 1).isoformat(), month_end(y, m).isoformat()
        t = acquisition_totals(data, first, last)
        out.append({"month": ym(y, m), "spend": t["spend"], "sales_pay": t["sales_pay"], "customers": t["customers"], "cac": t["cac"], "cac_full": t["cac_full"]})
    return out


async def new_customer_mrr(wins: List[dict]) -> Dict[str, float]:
    """Today's MRR of each newly won client (0 for one-time work)."""
    ids = sorted({w["client_id"] for w in wins if w.get("client_id") and not w["repeat"]})
    if not ids:
        return {}
    by: Dict[str, List[dict]] = {}
    for p in await db.projects.find({"client_id": {"$in": ids}, "kind": {"$ne": "internal"}}, {"_id": 0, "milestones": 0, "deliverables": 0}).to_list(20000) + await plan_projects(ids):
        by.setdefault(p["client_id"], []).append(p)
    return {cid: client_mrr(by.get(cid, [])) for cid in ids}


async def acquisition(start: str, end: str, locs: Optional[Set[str]] = None, with_pay: bool = True, trend_months: int = 12) -> dict:
    """CAC for a period, with a month-by-month trend ending in the period's last month and the breakdowns the report shows."""
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    months = months_ending(e, trend_months)
    first = min(s, date(*months[0], 1)).isoformat()
    data = await acquisition_data(first, end, locs, with_pay)
    tot = acquisition_totals(data, start, end)
    wins = [w for w in data["wins"] if start <= w["date"] <= end]
    new = [w for w in wins if not w["repeat"]]

    mrr = await new_customer_mrr(new)
    counted = [w for w in new if w.get("client_id")]
    avg_mrr = r2(sum(mrr.get(w["client_id"], 0) for w in counted) / len(new)) if new else None
    payback = round(tot["cac"] / avg_mrr, 1) if tot["cac"] and avg_mrr else None
    payback_full = round(tot["cac_full"] / avg_mrr, 1) if tot["cac_full"] and avg_mrr else None

    by_source: Dict[str, dict] = {}
    for w in new:
        b = by_source.setdefault(w["source"], {"source": w["source"], "label": SOURCE_LABEL.get(w["source"], words(w["source"])),
                                               "customers": 0, "value": 0.0})
        b["customers"] += 1
        b["value"] += w["value"]
    by_channel: Dict[str, float] = {}
    for x in data["tx"]:
        if start <= (x.get("date") or "") <= end:
            ch = (data["campaigns"].get(x.get("campaign_id")) or {}).get("channel", "") if x.get("campaign_id") else ""
            by_channel[ch] = by_channel.get(ch, 0.0) + x["amount"]
    by_loc: Dict[Optional[str], dict] = {}
    for x in data["tx"]:
        if start <= (x.get("date") or "") <= end:
            by_loc.setdefault(x["_loc"], {"spend": 0.0, "customers": 0})["spend"] += x["amount"]
    for w in new:
        by_loc.setdefault(w["branch_id"], {"spend": 0.0, "customers": 0})["customers"] += 1
    bnames = {b["id"]: b["name"] for b in await db.branches.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    return {
        **tot, "range": {"start": start, "end": end}, "pay_included": with_pay,
        "new_mrr_avg": avg_mrr, "payback_months": payback, "payback_months_full": payback_full,
        "trend": acquisition_trend(data, months),
        "by_source": sorted(({**b, "value": r2(b["value"])} for b in by_source.values()), key=lambda b: (-b["customers"], -b["value"])),
        "by_channel": [{"channel": k, "label": CHANNEL_LABEL.get(k, words(k)), "spend": r2(v)} for k, v in sorted(by_channel.items(), key=lambda kv: -kv[1])],
        "by_location": sorted(({"branch_id": k, "name": bnames.get(k, "Company-wide") if k else "Company-wide (not tied to a location)",
                                "spend": r2(v["spend"]), "customers": v["customers"],
                                "cac": float(round(v["spend"] / v["customers"])) if v["customers"] and k and v["spend"] > 0 else None} for k, v in by_loc.items()),
                              key=lambda r: (r["branch_id"] is None, -r["spend"])),
        "wins": sorted(wins, key=lambda w: w["date"], reverse=True),
        "spend_rows": sorted(({"date": x["date"], "description": x.get("description") or "", "amount": r2(x["amount"]), "branch_id": x["_loc"],
                               "campaign": (data["campaigns"].get(x.get("campaign_id")) or {}).get("name", "")}
                              for x in data["tx"] if start <= (x.get("date") or "") <= end), key=lambda r: r["date"], reverse=True),
        "locations": bnames,
    }


# ---------------------------------------------------------------- MRR & ARR over a period
async def recurring_projects(locs: Optional[Set[str]] = None) -> Tuple[Dict[str, dict], List[dict]]:
    """Client projects and maintenance plans (with `_loc`) and their clients, narrowed to the locations (None = whole company)."""
    clients = {c["id"]: c for c in await db.clients.find({}, {"_id": 0, "id": 1, "name": 1, "branch_id": 1, "status": 1}).to_list(20000)}
    cb = {cid: c.get("branch_id") for cid, c in clients.items()}
    projects = []
    for p in await db.projects.find({"kind": {"$ne": "internal"}, "client_id": {"$in": list(clients)}}, {"_id": 0, "milestones": 0, "deliverables": 0}).to_list(20000) + await plan_projects(clients):
        p["_loc"] = project_location(p, cb)
        if locs is not None and p["_loc"] not in locs:
            continue
        projects.append(p)
    return clients, projects


def by_client_in(projects: List[dict], y: int, m: int, today: date) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for p in projects:
        v = mrr_in_month(p, y, m, today)
        if v:
            out[p["client_id"]] = out.get(p["client_id"], 0.0) + v
    return out


def mrr_period(clients: Dict[str, dict], projects: List[dict], start: date, end: date, today: Optional[date] = None,
               trend_months: int = 12, bnames: Optional[Dict[str, str]] = None) -> dict:
    today = today or ist_today()
    end = min(end, today)
    start = min(start, end)
    period = months_between(start, end)
    base_ym = add_months(date(*period[0], 1), -1)
    trend_span = months_ending(end, max(trend_months, len(period)))
    span = months_between(add_months(date(*trend_span[0], 1), -1), end, cap=len(trend_span) + 1)

    snaps: Dict[Tuple[int, int], Dict[str, float]] = {ym_: by_client_in(projects, ym_[0], ym_[1], today) for ym_ in span}
    if (base_ym.year, base_ym.month) not in snaps:
        snaps[(base_ym.year, base_ym.month)] = by_client_in(projects, base_ym.year, base_ym.month, today)

    trend = []
    for i in range(1, len(span)):
        prev, cur = snaps[span[i - 1]], snaps[span[i]]
        mv = movement(prev, cur)
        trend.append({"month": ym(*span[i]), "mrr": r2(sum(cur.values())), "clients": len(cur), **mv,
                      "gained": r2(mv["new"] + mv["expansion"]), "lost": -r2(mv["contraction"] + mv["churn"]) or 0.0})

    base = snaps[(base_ym.year, base_ym.month)]
    last = snaps[period[-1]]
    moves = {"new": 0.0, "expansion": 0.0, "contraction": 0.0, "churn": 0.0}
    prev = base
    for ym_ in period:
        mv = movement(prev, snaps[ym_])
        for k in moves:
            moves[k] += mv[k]
        prev = snaps[ym_]
    moves = {k: r2(v) for k, v in moves.items()}
    start_mrr, end_mrr = r2(sum(base.values())), r2(sum(last.values()))
    cohort = [cid for cid, v in base.items() if v > 0]
    kept = sum(last.get(cid, 0.0) for cid in cohort)
    kept_capped = sum(min(last.get(cid, 0.0), base[cid]) for cid in cohort)
    lost_logos = sum(1 for cid in cohort if last.get(cid, 0.0) <= 0)

    snap_day = today if (end.year, end.month) == (today.year, today.month) else month_end(end.year, end.month)
    live = [p for p in projects if mrr_in_month(p, end.year, end.month, today)]
    by_service: Dict[str, float] = {}
    by_loc: Dict[Optional[str], float] = {}
    for p in live:
        v = mrr_in_month(p, end.year, end.month, today)
        by_service[p.get("service") or "other"] = by_service.get(p.get("service") or "other", 0.0) + v
        by_loc[p.get("_loc")] = by_loc.get(p.get("_loc"), 0.0) + v
    bnames = bnames or {}
    since = {}
    for p in live:
        s = p.get("since") or p.get("start_date")
        if s and (p["client_id"] not in since or s < since[p["client_id"]]):
            since[p["client_id"]] = s
    renewals = []
    horizon = snap_day + timedelta(days=90)
    for p in live:
        e = to_date(p.get("end_date"))
        if e and snap_day <= e <= horizon and not p.get("continues"):
            renewals.append({"client": (clients.get(p["client_id"]) or {}).get("name", ""), "project": p.get("name", ""), "end_date": e.isoformat(),
                             "days_left": (e - snap_day).days, "mrr": monthly(p)})
    paused = r2(sum(monthly(p) for p in projects if p.get("status") == "on_hold" and live_on(p, snap_day)))
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat()}, "as_of": snap_day.isoformat(),
        "start_month": ym(base_ym.year, base_ym.month), "end_month": ym(end.year, end.month),
        "start_mrr": start_mrr, "mrr": end_mrr, "arr": r2(end_mrr * 12), "start_arr": r2(start_mrr * 12),
        "net_new": r2(end_mrr - start_mrr), "growth_pct": round((end_mrr - start_mrr) / start_mrr * 100, 1) if start_mrr else None,
        **moves,
        "nrr_pct": round(kept / sum(base[c] for c in cohort) * 100, 1) if cohort else None,
        "grr_pct": round(kept_capped / sum(base[c] for c in cohort) * 100, 1) if cohort else None,
        "start_clients": len(cohort), "clients": len(last), "lost_clients": lost_logos,
        "logo_churn_pct": round(lost_logos / len(cohort) * 100, 1) if cohort else None,
        "arpa": r2(end_mrr / len(last)) if last else None, "paused_mrr": paused,
        "trend": trend,
        "bridge": [{"name": "Start", "value": start_mrr, "kind": "total"}, {"name": "New", "value": moves["new"], "kind": "up"},
                   {"name": "Grew", "value": moves["expansion"], "kind": "up"}, {"name": "Shrank", "value": -moves["contraction"] or 0.0, "kind": "down"},
                   {"name": "Lost", "value": -moves["churn"] or 0.0, "kind": "down"}, {"name": "End", "value": end_mrr, "kind": "total"}],
        "by_client": [{"client_id": cid, "name": (clients.get(cid) or {}).get("name", "Unknown"), "mrr": r2(v), "arr": r2(v * 12),
                       "share": round(v / end_mrr * 100, 1) if end_mrr else 0, "since": since.get(cid)}
                      for cid, v in sorted(last.items(), key=lambda kv: -kv[1])],
        "by_service": [{"service": k, "label": SERVICES.get(k, words(k)), "mrr": r2(v)} for k, v in sorted(by_service.items(), key=lambda kv: -kv[1])],
        "by_location": [{"branch_id": k, "name": bnames.get(k, "No location") if k else "No location", "mrr": r2(v)}
                        for k, v in sorted(by_loc.items(), key=lambda kv: -kv[1])],
        "renewals": sorted(renewals, key=lambda r: r["end_date"]),
    }
