import hashlib
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel
from database import db
from models import LoginRequest
from auth import verify_password, hash_password, create_access_token, get_current_user, log_activity, login_guard, login_failed, login_ok

router = APIRouter()


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request):
    email = body.email.strip().lower()
    login_guard(request, email)
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(body.password, user["password_hash"]):
        login_failed(request, email)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    login_ok(request, email)
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Account deactivated. Contact your administrator.")
    from routes_security import login_gate, mfa_record
    gate = await login_gate(user, body.device_token)
    if gate:   # v4.1 two-step login: the code comes next (or setting it up, for roles that must use it)
        return gate
    token = create_access_token(user["id"], user["email"], user["role"])
    safe_user = {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"]}
    await log_activity(safe_user, "login")
    refresh = await _new_session(user["id"], request, mfa=bool((await mfa_record(user["id"])).get("enabled")))
    return {"access_token": token, "token_type": "bearer", "user": safe_user, "refresh_token": refresh}


# ---- v4.0 stay signed in: a phone or laptop keeps its login for 30 days of use, until logout or a password change ----
SESSION_DAYS = 30


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


async def _new_session(user_id: str, request: Request, mfa: bool = False) -> str:
    """mfa: this device passed two-step login (sessions without it stop working once two-step applies to the person)."""
    t = "dsr_" + secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    await db.login_sessions.insert_one({
        "id": str(uuid.uuid4()), "user_id": user_id, "token_hash": _hash(t), "created_at": now.isoformat(),
        "last_used_at": now.isoformat(), "expires_at": (now + timedelta(days=SESSION_DAYS)).isoformat(),
        "device": (request.headers.get("user-agent") or "")[:160], "revoked": False, "mfa": mfa})
    return t


async def revoke_sessions(user_id: str):
    """Sign this person out everywhere (password changed or reset, login deactivated)."""
    await db.login_sessions.update_many({"user_id": user_id, "revoked": False}, {"$set": {"revoked": True}})


class RefreshBody(BaseModel):
    refresh_token: str


@router.post("/auth/refresh")
async def refresh(body: RefreshBody):
    """Swap a stay-signed-in token for a fresh 12-hour access token. Each use extends it by 30 days."""
    now = datetime.now(timezone.utc)
    s = await db.login_sessions.find_one({"token_hash": _hash(body.refresh_token or ""), "revoked": False}, {"_id": 0})
    if not s or s["expires_at"] <= now.isoformat():
        raise HTTPException(status_code=401, detail="Please sign in again")
    user = await db.users.find_one({"id": s["user_id"]}, {"_id": 0, "password_hash": 0})
    if not user or not user.get("is_active", True) or user.get("deleted"):
        await db.login_sessions.update_one({"id": s["id"]}, {"$set": {"revoked": True}})
        raise HTTPException(status_code=401, detail="Please sign in again")
    from routes_security import needs_mfa
    if not s.get("mfa") and await needs_mfa(user):   # two-step now applies to this person: sign in again with the code
        await db.login_sessions.update_one({"id": s["id"]}, {"$set": {"revoked": True}})
        raise HTTPException(status_code=401, detail="Please sign in again")
    await db.login_sessions.update_one({"id": s["id"]}, {"$set": {
        "last_used_at": now.isoformat(), "expires_at": (now + timedelta(days=SESSION_DAYS)).isoformat()}})
    return {"access_token": create_access_token(user["id"], user["email"], user["role"]), "token_type": "bearer"}


@router.get("/auth/me")
async def me(user: dict = Depends(get_current_user)):
    return {k: v for k, v in user.items() if k != "hr"}   # personal HR record: HR → My profile


class LogoutBody(BaseModel):
    refresh_token: Optional[str] = None


@router.post("/auth/logout")
async def logout(body: LogoutBody = LogoutBody(), user: dict = Depends(get_current_user)):
    if body.refresh_token:
        await db.login_sessions.update_one({"token_hash": _hash(body.refresh_token), "user_id": user["id"]}, {"$set": {"revoked": True}})
    await log_activity(user, "logout")
    return {"ok": True}


class ChangePasswordBody(BaseModel):
    current_password: str
    new_password: str


@router.post("/auth/change-password")
async def change_password(body: ChangePasswordBody, request: Request, user: dict = Depends(get_current_user)):
    doc = await db.users.find_one({"id": user["id"]})
    if not doc or not doc.get("password_hash") or not verify_password(body.current_password, doc["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters")
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": hash_password(body.new_password)}})
    await revoke_sessions(user["id"])   # other phones and laptops sign in again with the new password
    await log_activity(user, "password_changed", "user", user["id"], user["name"])
    from routes_security import mfa_record
    mfa = bool((await mfa_record(user["id"])).get("enabled"))
    return {"ok": True, "refresh_token": await _new_session(user["id"], request, mfa=mfa)}   # this device stays signed in
