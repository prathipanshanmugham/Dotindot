"""What someone limited to some locations may see and change (Access control → the person → Locations).

Everything asks one question: which location does this record belong to? Its own, else its project's, its client's, its lead's or its person's.
  • guard()    every request that names a record (/api/assets/{id} …) or points at one in what it saves (client_id, project_id …) is checked
               here, so a new page can't forget it. auth.get_current_user calls it, for people and for connected AIs.
  • outside()  the same check on a record already in hand (deletes).
  • visible()  lists, totals and downloads ask it which records to count; of_locations() is the same for the locations picked in a report.
A record without a location is company-wide: it stays with people who cover every location, except what everyone shares (SHARED).
Whoever covers every location passes all of this without anything being looked up.
"""
import json
from typing import Dict, Iterable, List, Optional

from fastapi import HTTPException, Request

from database import db
from permissions import branch_scope

# Kinds of record that belong to a location. Anything else (partners, influencers, courses…) is the same for every location.
PLACED = {"branches", "clients", "portal_users", "portal_chats", "client_leads", "projects", "leads", "lead_activities", "quotes", "targets", "transactions", "expenses", "campaigns",
          "assets", "ad_campaigns", "social_posts", "plans", "project_extras", "welcome_forms", "wa_chats", "lead_pages", "job_posts", "job_applications", "users", "daily_reports", "timesheets", "leave_requests",
          "training_assignments", "hr_onboarding", "hr_offboarding", "hr_kt", "hr_skill_plans"}
SHARED = {"tickets", "password_entries", "password_view_requests", "org_nodes"}        # these can too; without one, everyone with the module has them
# Someone's own record stays theirs wherever it belongs: the field(s) naming the person ("a.b" looks inside a).
MINE = {"leads": ("owner_id",), "targets": ("user_id",), "assets": ("assigned_to",), "social_posts": ("assigned_to",), "expenses": ("submitted_by",), "projects": ("team_member_ids",),
        "tickets": ("assignee_id", "raised_by.id"), "password_entries": ("owner_id",), "password_view_requests": ("requester_id",), "users": ("id",),
        "daily_reports": ("user_id",), "timesheets": ("user_id",), "leave_requests": ("user_id",), "training_assignments": ("user_id",),
        "hr_onboarding": ("user_id", "tasks.assignee_id"), "hr_offboarding": ("user_id", "tasks.assignee_id"), "hr_kt": ("from_id", "to_ids"),
        "hr_skill_plans": ("user_id",), "wa_chats": ("taken_by",)}
# These follow a person's location: a person's own records always (they move with them), the others when they have none of their own.
PERSONAL = {"daily_reports", "timesheets", "leave_requests", "training_assignments", "hr_onboarding", "hr_offboarding", "hr_kt", "hr_skill_plans"}
OF_A_PERSON = {"targets": "user_id", "expenses": "submitted_by", "tickets": "raised_by.id", "daily_reports": "user_id", "timesheets": "user_id", "leave_requests": "user_id",
               "training_assignments": "user_id", "hr_onboarding": "user_id", "hr_offboarding": "user_id", "hr_kt": "from_id", "hr_skill_plans": "user_id"}
FOLLOWS = (("project_id", "projects"), ("client_id", "clients"), ("lead_id", "leads"), ("job_id", "job_posts"))

# address (as the route is written) → the parameter that names the record, and its collection
RECORDS = {
    "/api/clients/{client_id}": ("client_id", "clients"),
    "/api/projects/{project_id}": ("project_id", "projects"),
    "/api/finance/project-profit/{project_id}": ("project_id", "projects"),
    "/api/finance/transactions/{tx_id}": ("tx_id", "transactions"),
    "/api/finance/expenses/{expense_id}": ("expense_id", "expenses"),
    "/api/finance/campaigns/{campaign_id}": ("campaign_id", "campaigns"),
    "/api/sales/leads/{lead_id}": ("lead_id", "leads"),
    "/api/sales/quotes/{quote_id}": ("quote_id", "quotes"),
    "/api/sales/targets/{target_id}": ("target_id", "targets"),
    "/api/exports/quote/{quote_id}": ("quote_id", "quotes"),
    "/api/assets/{asset_id}": ("asset_id", "assets"),
    "/api/ads/campaigns/{cid}": ("cid", "ad_campaigns"),
    "/api/social/posts/{post_id}": ("post_id", "social_posts"),
    "/api/password-requests/{rid}": ("rid", "password_view_requests"),
    "/api/support/tickets/{tid}": ("tid", "tickets"),
    "/api/client-leads/{lid}": ("lid", "client_leads"),
    "/api/plans/{pid}": ("pid", "plans"),
    "/api/welcome-forms/{fid}": ("fid", "welcome_forms"),
    "/api/whatsapp/chats/{cid}": ("cid", "wa_chats"),
    "/api/whatsapp/people/{client_id}": ("client_id", "clients"),
    "/api/client-assistant/clients/{client_id}": ("client_id", "clients"),
    "/api/client-assistant/chats/{cid}": ("cid", "portal_chats"),
    "/api/hr/people/{uid}": ("uid", "users"),
    "/api/hr/skills/{uid}": ("uid", "users"),
    "/api/hr/process/{kind}/{pid}": ("pid", {"onboarding": "hr_onboarding", "offboarding": "hr_offboarding"}),       # which one: {kind}
    "/api/hr/offboarding/{pid}": ("pid", "hr_offboarding"),
    "/api/hr/kt/{kid}": ("kid", "hr_kt"),
    "/api/hr/skill-plans/{pid}": ("pid", "hr_skill_plans"),
    "/api/leave/quota/{uid}": ("uid", "users"),
    "/api/users/{user_id}": ("user_id", "users"),
    "/api/access/users/{user_id}": ("user_id", "users"),
    "/api/employees/{user_id}/profile": ("user_id", "users"),
    "/api/training/assignments/{assignment_id}": ("assignment_id", "training_assignments"),
    "/api/daily/records/{rid}": ("rid", "daily_reports"),
    "/api/timesheets/{sid}": ("sid", "timesheets"),
    "/api/locations/branches/{branch_id}": ("branch_id", "branches"),
    "/api/org/nodes/{node_id}": ("node_id", "org_nodes"),
}
LINKS = {"branch_id": "branches", "client_id": "clients", "project_id": "projects", "lead_id": "leads"}         # what a saved record can point at
PERSON_LINKS = {"/api/daily/mark": "user_id", "/api/training/assignments": "user_id", "/api/hr/onboarding": "user_id", "/api/hr/offboarding": "user_id",
                "/api/hr/skill-plans": "user_id", "/api/hr/kt": "from_id"}                                       # and whose record it is, where that counts
NAMES = {"branches": "location", "clients": "client", "projects": "project", "leads": "lead", "users": "person"}


def home_of(user: dict) -> Optional[str]:
    """Where a person works: their home location, else the first one they were given."""
    return user.get("branch_id") or next((a.get("branch_id") for a in user.get("branch_assignments") or [] if a.get("branch_id")), None)


def _values(d: dict, field: Optional[str]) -> list:
    """What a field holds, as a list; "tasks.assignee_id" looks inside each task."""
    first, _, inside = (field or "").partition(".")
    value = d.get(first)
    value = value if isinstance(value, list) else [value]
    return [x.get(inside) for x in value if isinstance(x, dict)] if inside else value


def _whose(coll: str, d: dict) -> Optional[str]:
    """The person a record follows when it has no location of its own."""
    return next(iter(_values(d, OF_A_PERSON[coll])), None) if coll in OF_A_PERSON else None


def _is_mine(coll: str, d: dict, uid: str) -> bool:
    return bool(uid) and any(uid in _values(d, f) for f in MINE.get(coll, ()))


async def _find(coll: str, rid) -> Optional[dict]:
    if not rid or not isinstance(rid, str):
        return None
    return await db[coll].find_one({"id": rid}, {"_id": 0, "messages": 0, "metrics_history": 0, "credentials": 0, "password_hash": 0})


async def place_of(coll: str, d: dict) -> Optional[str]:
    """The location a record belongs to; None = company-wide."""
    if coll == "branches":
        return d["id"]
    if coll == "users":
        return home_of(d)
    if d.get("branch_id") and coll not in PERSONAL:
        return d["branch_id"]
    if coll == "projects" and d.get("kind") == "internal":
        return None
    for field, other in FOLLOWS:
        linked = await _find(other, d.get(field))
        place = await place_of(other, linked) if linked else None
        if place:
            return place
    who = await _find("users", _whose(coll, d))
    return home_of(who) if who else None


async def outside(coll: str, d: Optional[dict], user: dict) -> bool:
    """True when this record belongs to a location the person doesn't cover."""
    scope = branch_scope(user)
    if scope is None or not d or coll not in PLACED | SHARED or _is_mine(coll, d, user["id"]):
        return False
    place = await place_of(coll, d)
    return coll in PLACED if place is None else place not in scope


async def keep_in_sight(coll: str, doc: dict, user: dict) -> dict:
    """A record without a location is the whole company's. When its maker is limited to some, it goes to theirs, or it would vanish from their list."""
    if await outside(coll, doc, user):
        from locations_util import default_branch
        doc["branch_id"] = await default_branch(user)
    return doc


async def guard(user: dict, request: Request):
    """Refuses a limited person's request that names, or would point at, a record of another location. (Nothing there: the page itself says so.)"""
    if branch_scope(user) is None:
        return
    route, record = getattr(request.scope.get("route"), "path", ""), None
    for address, (param, coll) in RECORDS.items():
        if route == address or route.startswith(address + "/"):
            coll = coll.get(request.path_params.get("kind"), "") if isinstance(coll, dict) else coll
            record = await _find(coll, request.path_params.get(param)) if coll else None
            if coll and await outside(coll, record, user):
                raise HTTPException(status_code=403, detail="This belongs to a location outside your access")
            break
    if route.startswith("/api/infra/items/{iid}"):             # Domains & hosting decides who sees an item itself (infra_core.can_see)
        record = await _find("infra_items", request.path_params.get("iid"))
    if request.method in ("POST", "PUT", "PATCH") and "json" in request.headers.get("content-type", "application/json"):
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            return                                       # the route answers with what is wrong
        if not isinstance(body, dict):
            return
        for field, coll in {**LINKS, **({PERSON_LINKS[route]: "users"} if route in PERSON_LINKS else {})}.items():
            if isinstance(body.get(field), str) and body[field] != (record or {}).get(field) and await outside(coll, await _find(coll, body[field]), user):   # what it had may stay
                raise HTTPException(status_code=403, detail="That location is outside your access" if coll == "branches" else
                                    f"That {NAMES[coll]} belongs to a location outside your access")


class Visible:
    """Which records a person may see, for lists and totals. Ask visible(user) for one."""

    def __init__(self, user: dict, scope: Optional[Iterable[str]] = None, places: Optional[Dict[str, Dict[str, Optional[str]]]] = None):
        self.uid, self.scope, self.places = user.get("id"), None if scope is None else set(scope), places or {}

    @property
    def everything(self) -> bool:
        return self.scope is None

    def place(self, coll: str, d: dict) -> Optional[str]:
        if d.get("branch_id") and coll not in PERSONAL:
            return d["branch_id"]
        for field, other in FOLLOWS:
            place = self.places.get(other, {}).get(d.get(field))
            if place:
                return place
        return self.places["users"].get(_whose(coll, d))

    def has(self, coll: str, d: dict) -> bool:
        if self.everything or _is_mine(coll, d, self.uid):
            return True
        place = self.place(coll, d)
        return coll not in PLACED if place is None else place in self.scope

    def only(self, coll: str, rows: List[dict]) -> List[dict]:
        return rows if self.everything else [r for r in rows if self.has(coll, r)]

    def client(self, cid) -> bool:
        return self.everything or self.places["clients"].get(cid) in self.scope

    def project(self, pid) -> bool:
        return self.everything or self.places["projects"].get(pid) in self.scope

    def person(self, uid) -> bool:
        """People of these locations, and the person themselves."""
        return self.everything or uid == self.uid or self.places["users"].get(uid) in self.scope


async def visible(user: dict) -> Visible:
    return await of_locations(branch_scope(user), user)


async def of_locations(scope: Optional[Iterable[str]], user: Optional[dict] = None) -> Visible:
    """None = every location."""
    user = user or {}
    if scope is None:
        return Visible(user)
    from locations_util import location_maps
    clients, projects = await location_maps()
    leads = {x["id"]: x.get("branch_id") for x in await db.leads.find({}, {"_id": 0, "id": 1, "branch_id": 1}).to_list(50000)}
    people = {u["id"]: home_of(u) for u in await db.users.find({}, {"_id": 0, "id": 1, "branch_id": 1, "branch_assignments": 1}).to_list(20000)}
    return Visible(user, scope, {"clients": clients, "projects": projects, "leads": leads, "users": people})
