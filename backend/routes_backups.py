"""v4.8 Settings → Backups: the nightly copy of everything, sealed with a password only the super admin has, outside this server (backup.py).

Only for super admins, never for an AI connection: a backup holds every location's data, everyone's pay and all saved logins. The backup
password is used once, to make the lock, and never saved: the page, the log and the database only know that there is one.
"""
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import backup
import backup_file as bf
import s3_store
from auth import encrypt_secret, get_current_user, log_activity, verify_password
from database import db, ensure_index
from messaging import get_settings as message_settings, public_settings, valid_email

router = APIRouter()

_wrong: Dict[str, List[float]] = {}       # wrong passwords in the last quarter of an hour, per person


def _mine(user: dict) -> dict:
    if user.get("role") != "super_admin" or user.get("is_agent"):
        raise HTTPException(status_code=403, detail="Backups are for super admins")
    return user


def _patience(user: dict) -> None:
    now = time.time()
    _wrong[user["id"]] = [t for t in _wrong.get(user["id"], []) if now - t < 900]
    if len(_wrong[user["id"]]) >= 6:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in a quarter of an hour.")


def _run(r: Optional[dict]) -> Optional[dict]:
    """A backup as the page shows it."""
    if not r:
        return None
    keep = ("id", "at", "ended_at", "trigger", "by", "status", "step", "name", "size", "inside", "lost", "checked", "here", "out", "error", "key_id", "secs", "opened_at")
    return {k: r[k] for k in keep if k in r}


async def _page() -> dict:
    cfg = await backup.settings()
    stand = await backup.standing(cfg)
    runs = await db.backup_runs.find({}, {"_id": 0}).sort("at", -1).to_list(40)
    s = {k: v for k, v in cfg["store"].items() if k != "secret_enc"}
    s.update(secret_set=bool(cfg["store"]["secret_enc"]), name=s3_store.PROVIDERS.get(s["provider"], "Online storage"))
    lock = cfg["lock"]
    return {"level": stand["level"], "running": stand["running"], "last": _run(stand["last"]), "out": _run(stand["out"]), "out_at": stand["out_at"], "next_at": stand["next_at"],
            "password": {"set": bool(lock), "at": (lock or {}).get("at"), "by": (lock or {}).get("by"), "key_id": (lock or {}).get("key_id")},
            "email": {**cfg["email"], "works": public_settings(await message_settings())["email"]["ready"]}, "store": s, "runs": [_run(r) for r in runs],
            "keeps": {"here": backup.KEEP_HERE, "days": backup.KEEP_OUT_DAYS},
            "server": {"folder": str(Path(__file__).resolve().parent), "python": sys.executable}}         # for the lines that bring one back


@router.get("/backups")
async def page(user: dict = Depends(get_current_user)):
    _mine(user)
    return await _page()


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)
    login_password: str = Field(max_length=200)


@router.post("/backups/password")
async def choose_password(body: PasswordIn, user: dict = Depends(get_current_user)):
    """The password for backups from now on. Older files keep the one they were made with."""
    _mine(user)
    _patience(user)
    me = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 1})
    if not me or not verify_password(body.login_password, me.get("password_hash") or ""):
        _wrong[user["id"]].append(time.time())
        raise HTTPException(status_code=403, detail="Your login password is incorrect")
    new = bf.tidy(body.password)
    if len(new) < bf.LEAST or len(set(new)) < 5:
        raise HTTPException(status_code=400, detail=f"Use at least {bf.LEAST} characters, and not the same ones again and again")
    if verify_password(body.password, me.get("password_hash") or ""):
        raise HTTPException(status_code=400, detail="Use another password than the one you sign in with")
    from starlette.concurrency import run_in_threadpool
    lock = await run_in_threadpool(bf.new_lock, body.password)
    had = (await backup.settings())["lock"]
    await db.settings.update_one({"id": "backups"}, {"$set": {"id": "backups", "lock": {**lock, "at": backup._now().isoformat(), "by": user["name"]}}}, upsert=True)
    await log_activity(user, "backup_password_changed" if had else "backup_password_set", "settings", "backups", "Backups")
    return await _page()


class EmailTo(BaseModel):
    on: bool = False
    to: str = Field("", max_length=200)


class StoreTo(BaseModel):
    on: bool = False
    provider: str = "r2"
    endpoint: str = Field("", max_length=300)
    region: str = Field("", max_length=60)
    bucket: str = Field("", max_length=100)
    key_id: str = Field("", max_length=200)
    secret: Optional[str] = Field(None, max_length=300)      # only when it's new


class SettingsIn(BaseModel):
    email: Optional[EmailTo] = None
    store: Optional[StoreTo] = None


@router.put("/backups/settings")
async def save(body: SettingsIn, user: dict = Depends(get_current_user)):
    """Where the copies go. Online storage is tried out before it's saved."""
    _mine(user)
    cfg, sets, can = await backup.settings(), {}, None
    if body.email is not None:
        to = body.email.to.strip()
        if body.email.on and not valid_email(to):
            raise HTTPException(status_code=400, detail="Add the email address the backup goes to")
        if body.email.on and not public_settings(await message_settings())["email"]["ready"]:
            raise HTTPException(status_code=400, detail="dotindot can't send email yet. Set it up in Settings → Messages & payments first.")
        sets["email"] = {"on": body.email.on, "to": to}
    if body.store is not None:
        b, old = body.store, cfg["store"]
        if b.provider not in s3_store.PROVIDERS:
            raise HTTPException(status_code=400, detail="Choose where the storage is")
        new = {**old, "on": b.on, "provider": b.provider, "key_id": b.key_id.strip()}
        if b.secret is not None and b.secret.strip():
            new["secret_enc"], new["secret_hint"] = encrypt_secret(b.secret.strip()), "…" + b.secret.strip()[-4:]
        if b.on or b.endpoint or b.bucket:
            try:
                new.update(s3_store.tidy(b.provider, b.endpoint, b.region, b.bucket))
                if b.on:
                    if not (new["key_id"] and new["secret_enc"]):
                        raise s3_store.StoreError("Add the key ID and the secret key")
                    can = await s3_store.try_out(backup.store_cfg(new), new["prefix"])
            except s3_store.StoreError as e:
                raise HTTPException(status_code=400, detail=str(e))
        if can:
            new["can"] = can
        sets["store"] = new
    if sets:
        await db.settings.update_one({"id": "backups"}, {"$set": {"id": "backups", **sets, "updated_at": backup._now().isoformat(), "updated_by": user["name"]}}, upsert=True)
        now = await backup.settings()
        await log_activity(user, "backup_settings", "settings", "backups", "Backups: " + (" and ".join([*(["email"] if now["email"]["on"] else []), *(["online storage"] if now["store"]["on"] else [])]) or "off"))
    return await _page()


@router.post("/backups/run")
async def run_now(user: dict = Depends(get_current_user)):
    _mine(user)
    if not (await backup.settings())["lock"]:
        raise HTTPException(status_code=400, detail="Choose a backup password first")
    try:
        run = await backup.start("hand", user["name"])
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await log_activity(user, "backup_made", "settings", "backups", run["name"])
    return _run(run)


async def _one(rid: str) -> dict:
    r = await db.backup_runs.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Backup not found")
    return r


@router.get("/backups/{rid}/file")
async def download(rid: str, user: dict = Depends(get_current_user)):
    """The sealed file itself, to keep somewhere else too."""
    _mine(user)
    r = await _one(rid)
    path = backup.folder() / r["name"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="This file isn't on the server any more")
    await log_activity(user, "backup_downloaded", "settings", "backups", r["name"])
    return FileResponse(path, media_type="application/octet-stream", filename=r["name"], headers={"Cache-Control": "no-store"})


class LookIn(BaseModel):
    password: str = Field(max_length=200)
    where: str = "here"                 # here | store


@router.post("/backups/{rid}/check")
async def check(rid: str, body: LookIn, user: dict = Depends(get_current_user)):
    """Open a backup with the password and count what's inside. It changes nothing."""
    _mine(user)
    _patience(user)
    r = await _one(rid)
    try:
        back = await backup.look(r, body.password, body.where)
    except bf.WrongPassword:
        _wrong[user["id"]].append(time.time())
        raise HTTPException(status_code=400, detail="That isn't the password of this backup")
    except (bf.Damaged, RuntimeError, s3_store.StoreError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    await db.backup_runs.update_one({"id": rid}, {"$set": {"opened_at": backup._now().isoformat()}})
    await log_activity(user, "backup_opened", "settings", "backups", r["name"])
    return back


async def ensure_indexes() -> None:
    await ensure_index("backup_runs", "id", unique=True)
    await ensure_index("backup_runs", [("at", -1)])
    await ensure_index("backup_runs", "night")
