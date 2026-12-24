"""Access Control: per-user permission overrides + branch restrictions.
Module gated by 'access_control' permission (middleware). Edit rules:
- super_admin can edit anyone except other super_admins (super_admin cannot be restricted).
- admin can edit only non-admin, non-super_admin users.
"""
from typing import Dict, List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Depends
from database import db
from auth import get_current_user, log_activity
from permissions import (
    PERMISSION_GROUPS, ALL_KEYS, ROLE_DEFAULTS, VALID_ROLES, EDITABLE_ROLES,
    branch_scope, effective_permissions, save_role_default, has_permission, usual_permissions,
)
from locations_util import branch_names
from routes_users import covers_no_more
from scope import visible

router = APIRouter()


class OverridesBody(BaseModel):
    overrides: Dict[str, bool] = {}


class BranchesBody(BaseModel):
    assigned_branches: List[str] = []
    assignments: Optional[List[dict]] = None  # [{branch_id, branch_role: manager|staff}]


class RoleDefaultsBody(BaseModel):
    permissions: List[str] = []


@router.get("/access/role-defaults")
async def get_role_defaults(user: dict = Depends(get_current_user)):
    """Current role default permission sets (DB-backed). Gated by access_control middleware."""
    return {
        "groups": PERMISSION_GROUPS,
        "editable_roles": EDITABLE_ROLES,
        "roles": {r: sorted(v) for r, v in ROLE_DEFAULTS.items()},
    }


@router.put("/access/role-defaults/{role}")
async def put_role_defaults(role: str, body: RoleDefaultsBody, user: dict = Depends(get_current_user)):
    if user["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can edit role defaults")
    if role not in VALID_ROLES or role == "super_admin":
        raise HTTPException(status_code=400, detail="Invalid or non-editable role")
    perms = {k for k in body.permissions if k in ALL_KEYS}
    await save_role_default(role, perms)
    await log_activity(user, "role_defaults_updated", "role", role, f"{role}: {len(perms)} permissions")
    return {"role": role, "permissions": sorted(perms)}


def _can_edit(actor: dict, target: dict):
    if target["role"] == "super_admin":
        raise HTTPException(status_code=403, detail="super_admin accounts cannot be restricted")
    if actor["role"] == "super_admin":
        return
    if actor["role"] == "admin":
        if target["role"] in ("admin", "super_admin"):
            raise HTTPException(status_code=403, detail="Only a super admin can manage admin permissions")
        covers_no_more(actor, target)
        return
    raise HTTPException(status_code=403, detail="Insufficient permissions for this action")


@router.get("/me/permissions")
async def my_permissions(user: dict = Depends(get_current_user)):
    return {
        "role": user["role"],
        "permissions": effective_permissions(user),
        "assigned_branches": user.get("assigned_branches") or [],
        "groups": PERMISSION_GROUPS,
    }


@router.get("/access/registry")
async def registry(user: dict = Depends(get_current_user)):
    return {
        "groups": PERMISSION_GROUPS,
        "role_defaults": {r: sorted(keys) for r, keys in ROLE_DEFAULTS.items()},
        "roles": sorted(VALID_ROLES),
    }


@router.get("/access/users")
async def access_users(user: dict = Depends(get_current_user)):
    users = (await visible(user)).only("users", await db.users.find({"deleted": {"$ne": True}}, {"_id": 0, "password_hash": 0, "hr": 0}).sort("name", 1).to_list(20000))
    for u in users:
        u["effective_permissions"], u["usual_permissions"] = effective_permissions(u), sorted(usual_permissions(u))
        u["permission_overrides"] = u.get("permission_overrides") or {}
        u["assigned_branches"] = u.get("assigned_branches") or []
        u["branch_assignments"] = u.get("branch_assignments") or []
    return users


@router.put("/access/users/{user_id}/permissions")
async def set_overrides(user_id: str, body: OverridesBody, user: dict = Depends(get_current_user)):
    target = await db.users.find_one({"id": user_id})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    _can_edit(user, target)
    invalid = [k for k in body.overrides if k not in ALL_KEYS]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Unknown permission keys: {', '.join(invalid)}")
    if user["role"] != "super_admin":
        beyond = [k for k, v in body.overrides.items() if v and not has_permission(user, k)]
        if beyond:
            raise HTTPException(status_code=403, detail=f"You can't grant access you don't have yourself: {', '.join(sorted(beyond))}")
    await db.users.update_one({"id": user_id}, {"$set": {"permission_overrides": body.overrides}})
    changed = ", ".join(f"{'+' if v else '-'}{k}" for k, v in body.overrides.items()) or "cleared"
    await log_activity(user, "permissions_updated", "user", user_id, f"{target['name']}: {changed}")
    updated = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0, "hr": 0})
    updated["effective_permissions"], updated["usual_permissions"] = effective_permissions(updated), sorted(usual_permissions(updated))
    return updated


@router.post("/access/users/{user_id}/permissions/reset")
async def reset_overrides(user_id: str, user: dict = Depends(get_current_user)):
    target = await db.users.find_one({"id": user_id})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    _can_edit(user, target)
    await db.users.update_one({"id": user_id}, {"$unset": {"permission_overrides": ""}})
    await log_activity(user, "permissions_reset", "user", user_id, target["name"])
    updated = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0, "hr": 0})
    updated["effective_permissions"], updated["usual_permissions"] = effective_permissions(updated), sorted(usual_permissions(updated))
    updated["permission_overrides"] = {}
    return updated


@router.put("/access/users/{user_id}/branches")
async def set_branches(user_id: str, body: BranchesBody, user: dict = Depends(get_current_user)):
    target = await db.users.find_one({"id": user_id})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    _can_edit(user, target)
    mine, wanted = branch_scope(user), [a.get("branch_id") for a in body.assignments] if body.assignments is not None else body.assigned_branches
    if mine is not None and (not wanted or set(wanted) - set(mine)):         # none = every location
        raise HTTPException(status_code=403, detail="You can only give your own locations")
    if body.assignments is not None:
        ids = [a.get("branch_id") for a in body.assignments]
        if any(not i for i in ids) or any(a.get("branch_role") not in ("manager", "staff") for a in body.assignments):
            raise HTTPException(status_code=400, detail="Each assignment needs a branch_id and branch_role of manager or staff")
        if ids:
            valid = await db.branches.count_documents({"id": {"$in": ids}})
            if valid != len(set(ids)):
                raise HTTPException(status_code=400, detail="One of those locations isn't there any more. Reload the page.")
        assignments = [{"branch_id": a["branch_id"], "branch_role": a["branch_role"]} for a in body.assignments]
        await db.users.update_one({"id": user_id}, {"$set": {"branch_assignments": assignments, "assigned_branches": ids}})
        names = await branch_names()
        label = ", ".join(f"{names.get(a['branch_id'], 'a location')} ({a['branch_role']})" for a in assignments) or "every location"
        await log_activity(user, "branch_access_updated", "user", user_id, f"{target['name']} → {label}")
        return {"ok": True, "branch_assignments": assignments}
    if body.assigned_branches:
        valid = await db.branches.count_documents({"id": {"$in": body.assigned_branches}})
        if valid != len(set(body.assigned_branches)):
            raise HTTPException(status_code=400, detail="One of those locations isn't there any more. Reload the page.")
    await db.users.update_one({"id": user_id}, {"$set": {
        "assigned_branches": body.assigned_branches,
        "branch_assignments": [{"branch_id": b, "branch_role": "staff"} for b in body.assigned_branches]}})
    names = await branch_names()
    label = ", ".join(names.get(b, "a location") for b in body.assigned_branches) or "every location"
    await log_activity(user, "branch_access_updated", "user", user_id, f"{target['name']} → {label}")
    return {"ok": True, "assigned_branches": body.assigned_branches}
