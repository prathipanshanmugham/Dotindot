import logging
import re
from datetime import timedelta
from fastapi import APIRouter, Depends, Query
from database import db
from clock import ist_today
from auth import get_current_user, require_roles
from permissions import has_permission, may, branch_scope, scoped_client_ids
from revenue import to_date
from scope import visible
import login_plans

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/search")
async def global_search(q: str = Query(..., min_length=1), user: dict = Depends(get_current_user)):
    results = {"clients": [], "projects": []}
    branches = branch_scope(user)
    if has_permission(user, "clients"):
        rx = {"$regex": re.escape(q), "$options": "i"}
        cq = {"$or": [{"name": rx}, {"contacts.name": rx}, {"contacts.phone": rx}, {"contacts.email": rx}]}   # company, or someone there
        if branches is not None:
            cq["branch_id"] = {"$in": branches}
        rows = await db.clients.find(cq, {"_id": 0, "id": 1, "name": 1, "status": 1, "city": 1, "contacts": 1}).sort("name", 1).limit(6).to_list(6)
        for c in rows:
            first = next((x for x in c.pop("contacts", None) or [] if isinstance(x, dict) and x.get("name")), {})
            c["contact_name"] = first.get("name", "")
        results["clients"] = rows
    if not has_permission(user, "projects"):
        return results
    pq = {"name": {"$regex": re.escape(q), "$options": "i"}}
    if user["role"] == "employee":
        pq["team_member_ids"] = user["id"]
    from routes_projects import project_scope
    scope = await project_scope(user)
    projects = await db.projects.find(
        {"$and": [pq, scope]} if scope else pq, {"_id": 0, "id": 1, "name": 1, "status": 1, "client_id": 1, "kind": 1}
    ).limit(6).to_list(6)
    if projects:
        cids = list({p["client_id"] for p in projects if p.get("client_id")})
        crows = await db.clients.find({"id": {"$in": cids}}, {"_id": 0, "id": 1, "name": 1}).to_list(50)
        cmap = {c["id"]: c["name"] for c in crows}
        for p in projects:
            p["client_name"] = "Internal" if p.get("kind") == "internal" else cmap.get(p.get("client_id"), "")
    results["projects"] = projects
    return results


@router.get("/notifications")
async def notifications(user: dict = Depends(get_current_user)):
    """Role-filtered in-app notification feed, computed on demand."""
    role = "admin" if user["role"] == "super_admin" else user["role"]
    today = ist_today()
    t_iso = today.isoformat()
    items = []
    sees = await visible(user)

    if user["role"] == "super_admin" and not user.get("is_agent"):
        import backup
        if not backup.ready(await backup.settings()):
            items.append({"kind": "backup", "title": "There's no backup yet", "sub": "If this server is lost, everything in dotindot is. It takes 3 minutes to set up.",
                          "link": "/settings/backups", "date": t_iso})

    if may(user, ("admin", "finance", "pm", "sales"), "clients"):
        limit30 = (today + timedelta(days=30)).isoformat()
        mine = await scoped_client_ids(user)
        clients = await db.clients.find({} if mine is None else {"id": {"$in": mine}}, {"_id": 0, "id": 1, "name": 1, "contracts": 1}).to_list(20000)
        for c in clients:
            for ct in (c.get("contracts") or []):
                exp = ct.get("expiry_date")
                if exp and t_iso <= exp <= limit30:
                    items.append({"kind": "contract", "title": f"{c['name']} — {ct['title']}",
                                  "sub": f"Contract expires {exp}", "link": f"/clients/{c['id']}", "date": exp})

    money = ("admin", "finance")
    if may(user, money, "finance.subscriptions"):
        limit30 = (today + timedelta(days=30)).isoformat()
        subs = await db.subscriptions.find({"status": "active", "next_renewal_date": {"$gte": t_iso, "$lte": limit30}}, {"_id": 0}).to_list(20000)
        tracked = set(await db.infra_items.distinct("subscription_id", {"status": "active"})) if subs else set()   # Domains & hosting reminds about those
        for s in subs:
            if s["id"] in tracked:
                continue
            items.append({"kind": "subscription", "title": s["name"],
                          "sub": f"Renews {s['next_renewal_date']} · ₹{int(s['cost']):,}/{s['billing_cycle']}",
                          "link": "/finance/subscriptions", "date": s["next_renewal_date"]})
    if may(user, money, "partnerships"):
        limit60 = (today + timedelta(days=60)).isoformat()
        partners = await db.partnerships.find({"status": "active", "renewal_date": {"$gte": t_iso, "$lte": limit60}}, {"_id": 0}).to_list(20000)
        for p in partners:
            items.append({"kind": "partnership", "title": p["name"],
                          "sub": f"Partnership renews {p['renewal_date']}", "link": "/partnerships", "date": p["renewal_date"]})
    if may(user, money, "finance.expenses"):
        pending = len(sees.only("expenses", await db.expenses.find({"status": "submitted"}, {"_id": 0}).to_list(20000)))
        if pending:
            items.append({"kind": "expense", "title": f"{pending} expense{'s' if pending > 1 else ''} awaiting approval",
                          "sub": "Review in the expenses workflow", "link": "/finance/expenses", "date": t_iso})

    if may(user, ("admin", "sales"), "sales.pipeline"):
        leads = await db.leads.find(
            {"stage": {"$in": ["new", "contacted", "qualified", "proposal"]}, "follow_up_date": {"$ne": None, "$lt": t_iso},
             **({"$or": [{"branch_id": {"$in": branch_scope(user)}}, {"owner_id": user["id"]}]} if branch_scope(user) is not None else {})},
            {"_id": 0, "id": 1, "name": 1, "follow_up_date": 1}).to_list(20000)
        for l in leads:
            items.append({"kind": "followup", "title": f"Follow-up overdue: {l['name']}",
                          "sub": f"Was due {l['follow_up_date']}", "link": f"/sales/leads/{l['id']}", "date": l["follow_up_date"]})

    if has_permission(user, "hiring.manage"):
        from routes_jobs import new_application_count
        n = await new_application_count(user)
        if n:
            items.append({"kind": "hiring", "title": f"{n} new job application{'s' if n > 1 else ''}",
                          "sub": "Review them in HR → Hiring", "link": "/hr/jobs?tab=applications", "date": t_iso})

    if may(user, money, "assets"):
        limit30a = (today + timedelta(days=30)).isoformat()
        due_assets = await db.assets.find(
            {"next_maintenance_date": {"$ne": None, "$lte": limit30a}, "status": {"$ne": "retired"}},
            {"_id": 0, "id": 1, "name": 1, "code": 1, "next_maintenance_date": 1, "branch_id": 1, "assigned_to": 1}).to_list(20000)
        for a in sees.only("assets", due_assets):
            overdue = a["next_maintenance_date"] < t_iso
            items.append({"kind": "asset", "title": f"{'Maintenance overdue' if overdue else 'Maintenance due'}: {a['name']}",
                          "sub": f"{a.get('code', '')} · {'was due' if overdue else 'due'} {a['next_maintenance_date']}",
                          "link": "/assets", "date": a["next_maintenance_date"]})

    if may(user, ("admin",), "password_manager"):
        week_pw = (today + timedelta(days=7)).isoformat()
        pw_rows = await db.password_entries.find(
            {}, {"_id": 0, "id": 1, "name": 1, "last_password_changed": 1, "branch_id": 1, "owner_id": 1,
                 "change_interval_days": 1, **{k: 1 for k in login_plans.FIELDS}}).to_list(20000)
        for p in sees.only("password_entries", pw_rows):
            lc = to_date(p.get("last_password_changed"))
            iv = p.get("change_interval_days") or 90
            if lc:
                due = (lc + timedelta(days=iv)).isoformat()
                if due <= week_pw:
                    overdue_pw = due < t_iso
                    items.append({"kind": "password",
                                  "title": f"Password change {'overdue' if overdue_pw else 'due'}: {p['name']}",
                                  "sub": f"{'Was due' if overdue_pw else 'Due'} {due}",
                                  "link": "/passwords", "date": due})
            renews = login_plans.own_renewal(p, today) if login_plans.seen_by(user) else None           # plans are for admins only
            if renews and renews <= week_pw:
                items.append({"kind": "password", "title": f"Subscription renews soon: {p['name']}",
                              "sub": " · ".join(x for x in ((p.get("plan") or "").strip(), f"Renews {renews}") if x), "link": "/passwords", "date": renews})

    if may(user, ("admin", "social_manager"), "social"):
        week = (today + timedelta(days=7)).isoformat()
        posts = await db.social_posts.find(
            {"scheduled_at": {"$gte": t_iso, "$lte": week + "T23:59:59"}, "status": {"$in": ["planned", "in_review"]}},
            {"_id": 0, "id": 1, "platform": 1, "scheduled_at": 1, "status": 1, "client_id": 1, "branch_id": 1, "assigned_to": 1}).to_list(20000)
        posts = sees.only("social_posts", posts)
        cids = list({p["client_id"] for p in posts if p.get("client_id")})
        cmap = {c["id"]: c["name"] for c in await db.clients.find({"id": {"$in": cids}}, {"_id": 0, "id": 1, "name": 1}).to_list(100)}
        for p in posts:
            items.append({"kind": "social", "title": f"Post {'needs approval' if p['status'] == 'in_review' else 'not yet approved'}: {cmap.get(p.get('client_id'), 'Internal')}",
                          "sub": f"{p['platform']} · scheduled {p['scheduled_at'][:10]}",
                          "link": "/social", "date": p["scheduled_at"][:10]})

    if role == "employee":
        assignments = await db.training_assignments.find(
            {"user_id": user["id"], "status": {"$ne": "completed"}, "due_date": {"$ne": None, "$lt": t_iso}}, {"_id": 0}).to_list(50)
        course_ids = [a["course_id"] for a in assignments]
        courses = {c["id"]: c["title"] for c in await db.training_courses.find({"id": {"$in": course_ids}}, {"_id": 0}).to_list(50)}
        for a in assignments:
            items.append({"kind": "training", "title": f"Training overdue: {courses.get(a['course_id'], 'Course')}",
                          "sub": f"Was due {a['due_date']}", "link": f"/employees/{user['id']}", "date": a["due_date"]})

    if has_permission(user, "finance.api_credits"):
        from routes_api_credits import api_credit_alerts
        items.extend(await api_credit_alerts())
    from routes_daily import daily_alerts
    items.extend(await daily_alerts(user))
    from routes_timesheets import timesheet_alerts
    items.extend(await timesheet_alerts(user))
    # v3.0
    from routes_support import support_alerts
    from routes_hr import hr_alerts
    from routes_payroll import payroll_alerts
    from routes_loans import loan_alerts
    from routes_growth import growth_alerts
    from routes_billing import billing_alerts
    from routes_passwords import password_request_alerts
    from routes_leave import leave_alerts
    from messaging import inbox_alerts
    for fn in (support_alerts, hr_alerts, payroll_alerts, loan_alerts, growth_alerts, billing_alerts, password_request_alerts, leave_alerts, inbox_alerts):
        try:
            items.extend(await fn(user))
        except Exception:  # noqa: BLE001 — a broken feed must never take the bell down, but it must not stay hidden either
            logger.exception("Bell: %s failed", fn.__name__)

    # a site that is down first, then what just happened (somebody wrote, a new lead, a bill was paid), newest on top, then what is overdue, oldest on top
    items.sort(key=lambda x: x.pop("at", ""), reverse=True)
    items.sort(key=lambda x: (0, "") if x.get("urgent") else (1, "") if x.get("inbox_id") else (2, x["date"]))
    return {"items": items, "count": len(items)}


@router.get("/dashboard/stats")
async def dashboard_stats(user: dict = Depends(get_current_user)):
    is_employee = user["role"] == "employee"
    from routes_projects import project_scope
    scope, mine = await project_scope(user), await scoped_client_ids(user)       # only this person's locations
    pq = {"team_member_ids": user["id"]} if is_employee else {}
    projects = await db.projects.find({"$and": [pq, scope]} if scope else pq, {"_id": 0, "credentials": 0}).to_list(20000)

    projects_by_status = {}
    total_budget = 0
    for p in projects:
        projects_by_status[p["status"]] = projects_by_status.get(p["status"], 0) + 1
        total_budget += (p.get("budget") or 0)
    active_projects = sum(
        v for k, v in projects_by_status.items() if k in ("kickoff", "in_progress", "review")
    )

    stats = {
        "role": user["role"],
        "projects_total": len(projects),
        "projects_active": active_projects,
        "projects_by_status": [{"name": k, "value": v} for k, v in projects_by_status.items()],
        "total_budget": total_budget,
        "clients_total": 0,
        "clients_active": 0,
        "clients_by_status": [],
        "clients_by_industry": [],
        "expiring_contracts": [],
    }

    if has_permission(user, "clients"):
        clients = await db.clients.find({} if mine is None else {"id": {"$in": mine}}, {"_id": 0, "credentials": 0}).to_list(20000)
        by_status, by_industry = {}, {}
        for c in clients:
            by_status[c.get("status", "active")] = by_status.get(c.get("status", "active"), 0) + 1
            ind = c.get("industry") or "other"
            by_industry[ind] = by_industry.get(ind, 0) + 1
        stats["clients_total"] = len(clients)
        stats["clients_active"] = (by_status.get("active") or 0)
        stats["clients_by_status"] = [{"name": k, "value": v} for k, v in by_status.items()]
        stats["clients_by_industry"] = [{"name": k, "value": v} for k, v in by_industry.items()]

        today = ist_today()
        limit = (today + timedelta(days=30)).isoformat()
        expiring = []
        for c in clients:
            for ct in (c.get("contracts") or []):
                exp = ct.get("expiry_date")
                if exp and today.isoformat() <= exp <= limit:
                    expiring.append({
                        "client_id": c["id"], "client_name": c["name"],
                        "title": ct["title"], "expiry_date": exp, "value": (ct.get("value") or 0),
                    })
        expiring.sort(key=lambda x: x["expiry_date"])
        stats["expiring_contracts"] = expiring

    return stats



# ---------------- v3.6 pick-lists ----------------
# Starting values for fields that are mostly one of a few answers; whatever the team has already typed is added,
# so the dropdowns grow with use and an odd answer can still be typed in.
LOOKUP_DEFAULTS = {
    "departments": ["Leadership", "Operations", "Sales", "Marketing", "Social media", "Ads", "Content", "Design", "Video", "Development",
                    "SEO", "Accounts & finance", "HR", "Support"],
    "contact_roles": ["Owner", "Founder", "Managing director", "CEO", "Marketing head", "Manager", "Accounts", "Purchase", "IT"],
    "course_categories": ["Marketing", "Social media", "Ads", "SEO", "Design", "Video", "Development", "AI", "Sales", "Soft skills", "Compliance"],
    "partnership_categories": ["Advertising", "Cloud & hosting", "Software", "AI", "Payments", "Printing", "Media", "Agency", "Education"],
    "education": ["10th", "12th / HSC", "Diploma", "ITI", "Bachelor's degree", "Master's degree", "Doctorate"],
}


def _merge(defaults, found):
    seen, out = set(), []
    for v in list(defaults) + sorted(found, key=lambda x: str(x).lower()):
        v = str(v or "").strip()
        if v and v.lower() not in seen and len(v) <= 80:
            seen.add(v.lower())
            out.append(v)
    return out


@router.get("/lookups")
async def lookups(user: dict = Depends(get_current_user)):
    users = await db.users.find({"deleted": {"$ne": True}}, {"_id": 0, "department": 1, "designation": 1}).to_list(20000)
    depts = {u.get("department") for u in users} | set(await db.org_nodes.distinct("title", {"kind": "department"})) | set(await db.job_posts.distinct("department"))
    roles = set()
    async for c in db.clients.find({}, {"_id": 0, "contacts.role": 1}):
        roles |= {x.get("role") for x in c.get("contacts") or [] if x.get("role") and x.get("role") != "Main contact"}
    return {
        "departments": _merge(LOOKUP_DEFAULTS["departments"], {d for d in depts if d}),
        "designations": _merge([], {u.get("designation") for u in users if u.get("designation")}),
        "contact_roles": _merge(LOOKUP_DEFAULTS["contact_roles"], roles),
        "course_categories": _merge(LOOKUP_DEFAULTS["course_categories"], {x for x in await db.training_courses.distinct("category") if x}),
        "partnership_categories": _merge(LOOKUP_DEFAULTS["partnership_categories"], {x for x in await db.partnerships.distinct("category") if x}),
        "education": list(LOOKUP_DEFAULTS["education"]),   # never built from people's HR records
        "subscription_owners": _merge(LOOKUP_DEFAULTS["departments"], {x for x in await db.subscriptions.distinct("owner") if x}),
    }
