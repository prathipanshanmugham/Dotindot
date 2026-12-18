"""v4.1 Two-step login — a 6-digit code from an authenticator app after the password.

  • Required for the roles a super admin picks (default: super admins and Admin / CEOs); anyone else can switch it on
    for themselves in Settings. Someone who must use it and hasn't set it up does so right at sign-in (scan the QR,
    type the code, keep the 10 backup codes).
  • "Don't ask again on this device for 30 days": a random device token; only its SHA-256 is stored.
  • Codes can't be reused (the last accepted time step is kept); 5 wrong codes end the attempt.
  • Secrets live in db.user_mfa (encrypted), never on the user record; backup codes are stored hashed and work once.
  • Lost phone: a super admin resets it from User Management, or on the server: `python reset_2fa.py email@domain`.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import totp
from auth import get_current_user, log_activity, encrypt_secret, decrypt_secret, verify_password, create_access_token
from database import db
from qrsvg import qr_svg

router = APIRouter()

DEFAULT_REQUIRED = ["super_admin", "admin"]
TRUST_DAYS = 30
CHALLENGE_MINUTES = {"verify": 5, "setup": 15}
MAX_TRIES = 5


def _now():
    return datetime.now(timezone.utc)


def _h(t: str) -> str:
    return hashlib.sha256((t or "").encode()).hexdigest()


async def security_settings() -> dict:
    d = await db.settings.find_one({"id": "security"}, {"_id": 0}) or {}
    return {"require_2fa_roles": d.get("require_2fa_roles", DEFAULT_REQUIRED)}


async def mfa_record(user_id: str) -> dict:
    return await db.user_mfa.find_one({"user_id": user_id}, {"_id": 0}) or {}


async def required_for(user: dict) -> bool:
    return user.get("role") in (await security_settings())["require_2fa_roles"]


async def needs_mfa(user: dict) -> bool:
    """Sessions of this person must have passed two-step (it's on for them, or their role must use it)."""
    return bool((await mfa_record(user["id"])).get("enabled")) or await required_for(user)


async def _trusted(user_id: str, device_token: Optional[str]) -> bool:
    if not device_token:
        return False
    t = await db.mfa_trusted.find_one({"hash": _h(device_token), "user_id": user_id}, {"_id": 0})
    return bool(t and t["expires_at"] > _now().isoformat())


async def _challenge(user: dict, kind: str, extra: dict = None) -> str:
    tok = secrets.token_urlsafe(24)
    await db.mfa_challenges.insert_one({"id": _h(tok), "user_id": user["id"], "kind": kind, "tries": 0, "created_at": _now().isoformat(),
                                        "expires_at": (_now() + timedelta(minutes=CHALLENGE_MINUTES[kind])).isoformat(), **(extra or {})})
    return tok


def _setup_pack(secret: str, email: str) -> dict:
    uri = totp.otpauth_uri(secret, email)
    return {"otpauth": uri, "qr_svg": qr_svg(uri), "secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))}


async def login_gate(user: dict, device_token: Optional[str]) -> Optional[dict]:
    """After a correct password: None (go ahead), or what the sign-in screen must ask for next."""
    rec = await mfa_record(user["id"])
    if rec.get("enabled"):
        if await _trusted(user["id"], device_token):
            return None
        return {"two_factor": "verify", "challenge": await _challenge(user, "verify"), "name": user["name"].split(" ")[0]}
    if await required_for(user):
        secret = totp.new_secret()
        tok = await _challenge(user, "setup", {"secret_enc": encrypt_secret(secret)})
        return {"two_factor": "setup", "challenge": tok, "name": user["name"].split(" ")[0], **_setup_pack(secret, user["email"])}
    return None


async def _issue_backup_codes(user_id: str) -> List[str]:
    codes = totp.new_backup_codes()
    await db.user_mfa.update_one({"user_id": user_id}, {"$set": {"backup": [totp.hash_code(c) for c in codes]}})
    return codes


async def _check_code(user_id: str, code: str) -> str:
    """'totp' / 'backup' when the code is right (and uses it up), else ''."""
    rec = await mfa_record(user_id)
    if not rec.get("enabled"):
        return ""
    step = totp.verify(decrypt_secret(rec["secret_enc"]), code, rec.get("last_step"))
    if step is not None:
        r = await db.user_mfa.update_one({"user_id": user_id, "$or": [{"last_step": None}, {"last_step": {"$lt": step}}]}, {"$set": {"last_step": step}})
        return "totp" if r.modified_count else ""
    hc = totp.hash_code(code or "")
    if len("".join(ch for ch in (code or "") if ch.isalnum())) == 8:
        r = await db.user_mfa.update_one({"user_id": user_id, "backup": hc}, {"$pull": {"backup": hc}})
        if r.modified_count:
            return "backup"
    return ""


async def _trust_device(user_id: str, request: Request) -> str:
    tok = "dtd_" + secrets.token_urlsafe(32)
    await db.mfa_trusted.insert_one({"hash": _h(tok), "user_id": user_id, "device": (request.headers.get("user-agent") or "")[:160],
                                     "created_at": _now().isoformat(), "expires_at": (_now() + timedelta(days=TRUST_DAYS)).isoformat()})
    return tok


# ───────────────────────────── sign-in step 2 ─────────────────────────────
class TwoStepIn(BaseModel):
    challenge: str
    code: str
    trust_device: bool = False


@router.post("/auth/login/2fa")
async def login_second_step(body: TwoStepIn, request: Request):
    from routes_auth import _new_session
    now = _now().isoformat()
    ch = await db.mfa_challenges.find_one_and_update({"id": _h(body.challenge), "expires_at": {"$gt": now}, "tries": {"$lt": MAX_TRIES}},
                                                     {"$inc": {"tries": 1}})
    if not ch:
        raise HTTPException(status_code=401, detail="This sign-in has expired. Enter your email and password again.")
    user = await db.users.find_one({"id": ch["user_id"]}, {"_id": 0, "password_hash": 0})
    if not user or not user.get("is_active", True):
        raise HTTPException(status_code=401, detail="Please sign in again")
    out = {}
    if ch["kind"] == "verify":
        how = await _check_code(user["id"], body.code)
        if not how:
            left = MAX_TRIES - ch["tries"] - 1
            raise HTTPException(status_code=400, detail="That code isn't right." + (f" {left} tries left." if left > 0 else " Sign in again."))
        if how == "backup":
            out["backup_left"] = len((await mfa_record(user["id"])).get("backup") or [])
    else:   # setting it up right at sign-in
        secret = decrypt_secret(ch["secret_enc"])
        step = totp.verify(secret, body.code)
        if step is None:
            left = MAX_TRIES - ch["tries"] - 1
            raise HTTPException(status_code=400, detail="That code isn't right — check the phone's time is automatic." + (f" {left} tries left." if left > 0 else ""))
        await db.user_mfa.update_one({"user_id": user["id"]}, {"$set": {"user_id": user["id"], "secret_enc": ch["secret_enc"], "enabled": True,
                                                                        "enabled_at": now, "last_step": step}}, upsert=True)
        await db.users.update_one({"id": user["id"]}, {"$set": {"mfa_enabled": True}})
        out["backup_codes"] = await _issue_backup_codes(user["id"])
        await log_activity(user, "two_step_enabled", "user", user["id"], user["name"])
    await db.mfa_challenges.delete_one({"id": ch["id"]})
    safe = {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"]}
    await log_activity(safe, "login", "user", user["id"], "two-step")
    out.update({"access_token": create_access_token(user["id"], user["email"], user["role"]), "token_type": "bearer", "user": safe,
                "refresh_token": await _new_session(user["id"], request, mfa=True)})
    if body.trust_device:
        out["device_token"] = await _trust_device(user["id"], request)
    return out


# ───────────────────────────── your own two-step settings ─────────────────────────────
class CodeIn(BaseModel):
    code: str


class OffIn(BaseModel):
    password: str
    code: str


class SettingsIn(BaseModel):
    require_2fa_roles: List[str]


@router.get("/auth/2fa")
async def my_two_step(user: dict = Depends(get_current_user)):
    rec = await mfa_record(user["id"])
    devices = await db.mfa_trusted.count_documents({"user_id": user["id"], "expires_at": {"$gt": _now().isoformat()}})
    return {"enabled": bool(rec.get("enabled")), "required": await required_for(user), "enabled_at": rec.get("enabled_at"),
            "backup_left": len(rec.get("backup") or []), "trusted_devices": devices}


@router.post("/auth/2fa/setup")
async def start_setup(user: dict = Depends(get_current_user)):
    rec = await mfa_record(user["id"])
    if rec.get("enabled"):
        raise HTTPException(status_code=400, detail="Two-step login is already on")
    secret = totp.new_secret()
    await db.user_mfa.update_one({"user_id": user["id"]}, {"$set": {"user_id": user["id"], "pending_enc": encrypt_secret(secret),
                                                                    "pending_at": _now().isoformat(), "enabled": False}}, upsert=True)
    return _setup_pack(secret, user["email"])


@router.post("/auth/2fa/enable")
async def finish_setup(body: CodeIn, request: Request, user: dict = Depends(get_current_user)):
    from routes_auth import _new_session, revoke_sessions
    rec = await mfa_record(user["id"])
    if rec.get("enabled"):
        raise HTTPException(status_code=400, detail="Two-step login is already on")
    if not rec.get("pending_enc") or rec.get("pending_at", "") < (_now() - timedelta(minutes=30)).isoformat():
        raise HTTPException(status_code=400, detail="Start again: tap Set up two-step login")
    step = totp.verify(decrypt_secret(rec["pending_enc"]), body.code)
    if step is None:
        raise HTTPException(status_code=400, detail="That code isn't right — check the phone's time is set automatically")
    await db.user_mfa.update_one({"user_id": user["id"]}, {"$set": {"secret_enc": rec["pending_enc"], "enabled": True, "enabled_at": _now().isoformat(),
                                                                    "last_step": step}, "$unset": {"pending_enc": "", "pending_at": ""}})
    await db.users.update_one({"id": user["id"]}, {"$set": {"mfa_enabled": True}})
    codes = await _issue_backup_codes(user["id"])
    await revoke_sessions(user["id"])          # other devices sign in again, with the code
    await log_activity(user, "two_step_enabled", "user", user["id"], user["name"])
    return {"ok": True, "backup_codes": codes, "refresh_token": await _new_session(user["id"], request, mfa=True)}


@router.post("/auth/2fa/backup-codes")
async def new_backup_codes(body: CodeIn, user: dict = Depends(get_current_user)):
    if not await _check_code(user["id"], body.code):
        raise HTTPException(status_code=400, detail="That code isn't right")
    codes = await _issue_backup_codes(user["id"])
    await log_activity(user, "two_step_backup_codes", "user", user["id"], user["name"])
    return {"backup_codes": codes}


@router.post("/auth/2fa/disable")
async def turn_off(body: OffIn, user: dict = Depends(get_current_user)):
    if await required_for(user):
        raise HTTPException(status_code=400, detail="Your role must use two-step login, so it can't be switched off")
    me = await db.users.find_one({"id": user["id"]})
    if not me or not verify_password(body.password, me.get("password_hash") or ""):
        raise HTTPException(status_code=400, detail="Your password is incorrect")
    if not await _check_code(user["id"], body.code):
        raise HTTPException(status_code=400, detail="That code isn't right")
    await db.user_mfa.delete_one({"user_id": user["id"]})
    await db.mfa_trusted.delete_many({"user_id": user["id"]})
    await db.users.update_one({"id": user["id"]}, {"$set": {"mfa_enabled": False}})
    await log_activity(user, "two_step_disabled", "user", user["id"], user["name"])
    return {"ok": True}


@router.post("/auth/2fa/forget-devices")
async def forget_devices(user: dict = Depends(get_current_user)):
    r = await db.mfa_trusted.delete_many({"user_id": user["id"]})
    return {"ok": True, "removed": r.deleted_count}


@router.post("/users/{uid}/2fa/reset")
async def reset_for(uid: str, user: dict = Depends(get_current_user)):
    """Lost phone: a super admin clears someone's two-step login. They set it up again at their next sign-in."""
    from routes_auth import revoke_sessions
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can reset two-step login")
    target = await db.users.find_one({"id": uid}, {"_id": 0, "id": 1, "name": 1})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    await db.user_mfa.delete_one({"user_id": uid})
    await db.mfa_trusted.delete_many({"user_id": uid})
    await db.users.update_one({"id": uid}, {"$set": {"mfa_enabled": False}})
    await revoke_sessions(uid)
    await log_activity(user, "two_step_reset", "user", uid, target["name"])
    return {"ok": True}


@router.get("/security/settings")
async def get_security(user: dict = Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can see this")
    s = await security_settings()
    s["people"] = {}
    for role in ("super_admin", "admin", "finance", "hr", "sales", "pm", "employee", "ads_manager", "social_manager"):
        ids = [u["id"] async for u in db.users.find({"role": role, "is_active": {"$ne": False}}, {"_id": 0, "id": 1})]
        on = await db.user_mfa.count_documents({"user_id": {"$in": ids}, "enabled": True}) if ids else 0
        s["people"][role] = {"total": len(ids), "on": on}
    return s


@router.put("/security/settings")
async def save_security(body: SettingsIn, user: dict = Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(status_code=403, detail="Only a super admin can change this")
    from permissions import VALID_ROLES
    roles = sorted({r for r in body.require_2fa_roles if r in VALID_ROLES})
    await db.settings.update_one({"id": "security"}, {"$set": {"id": "security", "require_2fa_roles": roles, "updated_at": _now().isoformat(),
                                                               "updated_by": user["name"]}}, upsert=True)
    await log_activity(user, "security_settings", "settings", "security", "two-step required for: " + (", ".join(roles) or "nobody"))
    return await security_settings()
