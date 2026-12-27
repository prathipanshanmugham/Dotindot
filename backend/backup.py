"""v4.8 The nightly backup: everything in dotindot, sealed into one file (backup_file.py) and copied to a place outside this server.

Every night at 01:30 India time (Settings → Backups, super admins only): the whole database, the uploaded files and the key that opens the
saved passwords. The file is opened and counted right after it's made, then it goes out by email, to online storage, or both. The last seven
stay on the server as well. When a copy doesn't get out, two more tries follow an hour apart, and then the super admins are told.
Bringing one back: restore_backup.py.
"""
import asyncio
import hashlib
import logging
import os
import re
import shutil
import tempfile
import uuid
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional

import backup_file as bf
import s3_store
from auth import decrypt_secret
from clock import IST
from database import db

logger = logging.getLogger(__name__)

NIGHT = time(1, 30)                       # India time
TRIES = 3
KEEP_HERE = 7                             # files on this server
KEEP_OUT_DAYS, KEEP_OUT_MONTHS = 35, 400  # in online storage: every night for five weeks, then the first of each month for a year
EMAIL_MOST = 18 << 20                     # what fits into an email of 25 MB, the most Gmail takes, once it's packed for sending
LEAVE_OUT = ("backup_runs",)
NAME = re.compile(r"dotindot-backup-(\d{4}-\d{2}-\d{2})-\d{4}\.dotbak$")
SHOWN = {"clients": "clients", "projects": "projects", "billing_docs": "bills", "leads": "leads", "users": "people"}

_busy = asyncio.Lock()
_tasks: set = set()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def night_of(moment: Optional[datetime] = None) -> str:
    """Which night's backup is due now: from 01:30 in India it's today's, before that yesterday's."""
    t = (moment or _now()).astimezone(IST)
    return (t.date() if t.time() >= NIGHT else t.date() - timedelta(days=1)).isoformat()


def next_time(moment: Optional[datetime] = None) -> str:
    t = (moment or _now()).astimezone(IST)
    d = t.date() + timedelta(days=0 if t.time() < NIGHT else 1)
    return datetime.combine(d, NIGHT, IST).isoformat()


def folder() -> Path:
    from routes_jobs import PRIVATE_DIR
    p = Path(os.environ.get("BACKUP_DIR") or PRIVATE_DIR / "backups")
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def roots() -> Dict[str, str]:
    """Folders with files people added. Everything else on the server comes from git."""
    from routes_jobs import PRIVATE_DIR
    from routes_website import MEDIA_DIR
    from storage import UPLOAD_DIR
    return {"uploads": str(UPLOAD_DIR), "private": str(PRIVATE_DIR), "website-media": str(MEDIA_DIR)}


# ───────────────────────────── settings ─────────────────────────────
async def settings() -> Dict[str, Any]:
    d = await db.settings.find_one({"id": "backups"}, {"_id": 0}) or {}
    return {"lock": d.get("lock"), "email": {"on": False, "to": "", **(d.get("email") or {})},
            "store": {"on": False, "provider": "r2", "endpoint": "", "region": "", "bucket": "", "prefix": "dotindot/", "key_id": "", "secret_enc": "", "secret_hint": "",
                      **(d.get("store") or {})}, "since": d.get("since")}


def ready(cfg: Dict[str, Any]) -> bool:
    return bool(cfg["lock"] and (cfg["email"]["on"] or cfg["store"]["on"]))


def store_cfg(s: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: s[k] for k in ("endpoint", "region", "bucket", "key_id")}, "secret": decrypt_secret(s["secret_enc"]) if s.get("secret_enc") else ""}


# ───────────────────────────── making one ─────────────────────────────
def _version() -> str:
    """The code this backup belongs to (the commit that's checked out)."""
    try:
        git = Path(__file__).resolve().parent.parent / ".git"
        head = (git / "HEAD").read_text().strip()
        if head.startswith("ref: "):
            ref = git / head[5:]
            head = ref.read_text().strip() if ref.exists() else next((x.split()[0] for x in (git / "packed-refs").read_text().splitlines() if x.endswith(head[5:])), "")
        return head[:12]
    except OSError:
        return ""


def _database():
    import pymongo
    mc = pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=15000)
    return mc, mc[os.environ["DB_NAME"]]


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while piece := f.read(1 << 20):
            h.update(piece)
    return h.hexdigest()


def _make(path: str, lock: Dict[str, Any], made_at: str, files: bool = True) -> Dict[str, Any]:
    """In a thread: write the file, then open it again and count. The file's own key is only known here, for this moment."""
    here = str(folder())
    used = max((p.stat().st_size for p in Path(here).glob("*.dotbak")), default=0)
    if shutil.disk_usage(here).free < used * 2 + (200 << 20):
        raise RuntimeError("The server's disk is almost full, so there's no room for a backup. Make some room, then try again.")
    mc, database = _database()
    part = f"{path}.part"
    try:
        made = bf.make(part, lock, database, made_at, {"app": "dotindot", "version": _version(), "database": os.environ["DB_NAME"], "files": files},
                       {"CRED_ENCRYPTION_KEY": os.environ["CRED_ENCRYPTION_KEY"]}, roots() if files else {}, skip=(here,), leave_out=LEAVE_OUT)
        with open(part, "rb") as f:
            back = bf.read(f, key=made.pop("key"))
        if back["docs"] != made["docs"]:
            raise bf.Damaged("Not everything that was saved is in the file")
        os.replace(part, path)
        return {**made, "size": os.path.getsize(path), "sha256": _sha256(path)}
    finally:
        mc.close()
        if os.path.exists(part):
            os.unlink(part)


def _tidy_here() -> List[str]:
    """Only the newest files stay on the server. Returns the names of those that are still there."""
    files = sorted((p for p in folder().glob("*.dotbak") if NAME.search(p.name)), key=lambda p: p.name, reverse=True)
    for p in files[KEEP_HERE:]:
        p.unlink(missing_ok=True)
    for p in folder().iterdir():                                         # left by a restart in the middle of making, sending or opening one
        if p.is_file() and not NAME.search(p.name) and _now().timestamp() - p.stat().st_mtime > 7200:
            p.unlink(missing_ok=True)
    return [p.name for p in files[:KEEP_HERE]]


def _why(e: BaseException) -> str:
    from plain import plain_error
    if isinstance(e, (s3_store.StoreError, bf.Damaged, RuntimeError)):
        return str(e)
    if type(e).__module__.startswith("pymongo"):
        return "The database didn't answer while the backup was being made"
    if isinstance(e, OSError):
        return f"The file couldn't be written on the server ({e.strerror or type(e).__name__})"
    return plain_error(e)


async def start(trigger: str = "hand", by: str = "") -> Dict[str, Any]:
    """Begin a backup and come back at once; it goes on in the background. RuntimeError when one is being made already."""
    if _busy.locked() or _tasks:
        raise RuntimeError("A backup is being made right now")
    if await db.backup_runs.find_one({"name": _name(_now()), "status": {"$in": ["ok", "partly"]}}):
        raise RuntimeError("A backup was made a moment ago")
    run = await _open_run(trigger, by)
    t = asyncio.create_task(_work(run))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return run


def _name(moment: datetime) -> str:
    return f"dotindot-backup-{moment.astimezone(IST).strftime('%Y-%m-%d-%H%M')}.dotbak"


async def _open_run(trigger: str, by: str) -> Dict[str, Any]:
    now = _now()
    run = {"id": str(uuid.uuid4()), "at": now.isoformat(), "night": night_of(now), "trigger": trigger, "by": by, "status": "running", "step": "making",
           "name": _name(now), "out": {}, "error": "", "here": False, "checked": False, "tries": 1}
    await db.backup_runs.insert_one(dict(run))
    return run


async def _work(run: Dict[str, Any]) -> Dict[str, Any]:
    async with _busy:
        began = _now()
        try:
            cfg = await settings()
            if not cfg["lock"]:
                raise RuntimeError("Choose a backup password first")
            path = str(folder() / run["name"])
            made = await asyncio.to_thread(_make, path, cfg["lock"], began.astimezone(IST).isoformat(timespec="seconds"))
            n = {**{v: made["docs"].get(k, 0) for k, v in SHOWN.items()}, "records": sum(made["docs"].values()),
                 "files": sum(f["count"] for f in made["files"].values()), "file_bytes": sum(f["bytes"] for f in made["files"].values())}
            run.update(size=made["size"], sha256=made["sha256"], inside=n, lost=len(made["lost"]), key_id=cfg["lock"]["key_id"], here=True, checked=True, step="sending")
            await db.backup_runs.update_one({"id": run["id"]}, {"$set": {k: v for k, v in run.items() if k != "id"}})
            still = await asyncio.to_thread(_tidy_here)
            await db.backup_runs.update_many({"here": True, "name": {"$nin": still}}, {"$set": {"here": False}})
            await _send_out(run, cfg)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — whatever it was, the page and the alert must be able to say it
            logger.exception("The backup failed")
            run.update(status="failed", error=_why(e))
        run.update(ended_at=_now().isoformat(), secs=round((_now() - began).total_seconds(), 1), step="")
        await db.backup_runs.update_one({"id": run["id"]}, {"$set": {k: v for k, v in run.items() if k != "id"}})
        return run


# ───────────────────────────── sending it out ─────────────────────────────
def mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1 << 20 else f"{max(1, round(n / 1024))} KB"


def _inside(n: Dict[str, int]) -> str:
    def one(k: str, name: str) -> str:
        return f"{n[k]:,} {name if n[k] != 1 else name[:-1]}"
    return f"{one('clients', 'clients')}, {one('projects', 'projects')}, {one('bills', 'bills')} and {one('files', 'files')}"


async def _send_out(run: Dict[str, Any], cfg: Dict[str, Any]) -> None:
    """To every place that's switched on and doesn't have it yet."""
    path = folder() / run["name"]
    want = [k for k in ("store", "email") if cfg[k]["on"]]
    for where in want:
        if (run["out"].get(where) or {}).get("ok"):
            continue
        try:
            note = await (_to_store if where == "store" else _to_email)(run, cfg, str(path))
            run["out"][where] = {"ok": True, "at": _now().isoformat(), **note}
        except Exception as e:  # noqa: BLE001 — the other place still gets its copy
            if not isinstance(e, (s3_store.StoreError, RuntimeError)):
                logger.exception("Sending the backup to %s failed", where)
            run["out"][where] = {"ok": False, "at": _now().isoformat(), "error": _why(e)}
        await db.backup_runs.update_one({"id": run["id"]}, {"$set": {"out": run["out"]}})
    bad = [run["out"][w]["error"] for w in want if not run["out"][w]["ok"]]
    run.update(status="ok" if want and not bad else "partly", error=" ".join(dict.fromkeys(bad)) if bad else "" if want else "It's only on this server so far")


async def _to_store(run: Dict[str, Any], cfg: Dict[str, Any], path: str) -> Dict[str, Any]:
    s = cfg["store"]
    c = store_cfg(s)
    await s3_store.put_file(c, s["prefix"] + run["name"], path, run["size"], run["sha256"])
    note: Dict[str, Any] = {"to": f"{s3_store.PROVIDERS.get(s['provider'], 'Online storage')}, {s['bucket']}"}
    try:
        for name in old_ones(await s3_store.names(c, s["prefix"])):
            await s3_store.delete(c, name)
    except s3_store.StoreError:            # a key that can only write: safer, and old copies simply stay
        note["kept"] = True
    return note


def old_ones(names: List[str], today: Optional[date] = None) -> List[str]:
    """Which copies in online storage have had their day: everything after five weeks, except the first one of each month, which stays a year."""
    today = today or _now().astimezone(IST).date()
    dated = sorted((m[1], n) for n in names if (m := NAME.search(n)))
    firsts: Dict[str, str] = {}
    for d, n in dated:
        firsts.setdefault(d[:7], n)
    out = []
    for d, n in dated:
        age = (today - date.fromisoformat(d)).days
        if age > KEEP_OUT_MONTHS or (age > KEEP_OUT_DAYS and firsts[d[:7]] != n):
            out.append(n)
    return out if len(dated) - len(out) >= KEEP_HERE else []             # never down to the last few, whatever the dates say


async def _to_email(run: Dict[str, Any], cfg: Dict[str, Any], path: str) -> Dict[str, Any]:
    from messaging import send_email
    to, light, use = cfg["email"]["to"], False, path
    try:
        if run["size"] > EMAIL_MOST:                                    # the data matters most: without the uploaded files it's far smaller
            light, use = True, path.replace(".dotbak", "-data.dotbak")
            small = await asyncio.to_thread(_make, use, cfg["lock"], datetime.fromisoformat(run["at"]).astimezone(IST).isoformat(timespec="seconds"), False)
            if small["size"] > EMAIL_MOST:
                raise RuntimeError(f"The backup is {mb(run['size'])}, too big for an email. Add online storage.")
        data = await asyncio.to_thread(Path(use).read_bytes)
        day = datetime.fromisoformat(run["at"]).astimezone(IST).strftime("%d %b %Y").lstrip("0")
        what = f"{_inside(run['inside'])}. It was opened and counted right after it was made."
        rest = f"The uploaded files are left out because they make it too big for an email ({mb(run['size'])}). They're only in online storage and on the server." if light else ""
        how = "Keep this email. Only your backup password opens the file, and dotindot doesn't have it. If the server is ever lost, this file and the password bring everything back."
        r = await send_email(to, f"dotindot backup, {day} ({mb(len(data))})", f"Backup of {day}",
                             "".join(f"<p>{escape(t)}</p>" for t in (f"Inside: {what}", rest, how) if t),
                             "\n\n".join(t for t in (f"Inside: {what}", rest, how) if t), kind="backup", ref_id=run["id"],
                             attachments=[(os.path.basename(use), data, "application/octet-stream")])
        if r["status"] != "sent":
            raise RuntimeError(r["error"] or "The email wasn't sent")
        return {"to": to, **({"light": True} if light else {})}
    finally:
        if light and os.path.exists(use):
            os.unlink(use)


# ───────────────────────────── every night ─────────────────────────────
async def nightly() -> Dict[str, Any]:
    """Called every hour from 01:30. Makes tonight's backup once, tries again what failed (three times in all), then tells the super admins."""
    cfg = await settings()
    if not ready(cfg) or _busy.locked():
        return {"skipped": "not set up" if not ready(cfg) else "busy"}
    night = night_of()
    runs = await db.backup_runs.find({"night": night}, {"_id": 0}).sort("at", -1).to_list(50)
    if any(r["status"] == "ok" for r in runs):
        return {"skipped": "done"}
    tries = sum(r.get("tries", 1) for r in runs if r["trigger"] == "night")
    if tries >= TRIES:
        return {"skipped": "tried"}
    try:
        await db.job_runs.insert_one({"id": f"backup:{night}:{tries + 1}", "at": _now().isoformat()})
    except Exception:  # noqa: BLE001 — already claimed
        return {"skipped": "claimed"}
    last = next((r for r in runs if r["trigger"] == "night" and r["status"] == "partly" and r.get("here")), None)
    if last and (folder() / last["name"]).exists():                     # it's made and checked: only sending it is left
        async with _busy:
            last["tries"] = last.get("tries", 1) + 1
            await _send_out(last, cfg)
            last["ended_at"] = _now().isoformat()
            await db.backup_runs.update_one({"id": last["id"]}, {"$set": {k: v for k, v in last.items() if k != "id"}})
        run = last
    else:
        run = await _work(await _open_run("night", ""))
    if run["status"] != "ok" and tries + 1 >= TRIES:
        await tell(run)
    await db.backup_runs.delete_many({"at": {"$lt": (_now() - timedelta(days=KEEP_OUT_MONTHS)).isoformat()}})
    return {"status": run["status"], "try": tries + 1}


async def tell(run: Dict[str, Any]) -> None:
    from messaging import notify
    ids = [u["id"] async for u in db.users.find({"role": "super_admin", "is_active": {"$ne": False}}, {"_id": 0, "id": 1})]
    title = "Last night's backup failed" if run["status"] == "failed" else "Last night's backup didn't get out of the server"
    await notify(ids, title, run["error"], "/settings/backups", kind="infra", icon="backup", topic="backup", urgent=True)


async def tidy_up() -> None:
    """At the start of the app: a backup that was being made when the server stopped didn't finish."""
    await db.backup_runs.update_many({"status": "running"}, {"$set": {"status": "failed", "step": "", "error": "The server restarted while it was being made", "ended_at": _now().isoformat()}})


# ───────────────────────────── how things stand ─────────────────────────────
async def standing(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """off: not set up. good: a copy got out in the last day or so. warn: the newest one didn't (yet). bad: none got out for two days."""
    cfg = cfg or await settings()
    running = _busy.locked() or bool(_tasks)                               # first: one that ends while the rest is read is looked at once more
    over = {"status": {"$ne": "running"}}                                  # one that is still going counts once it's over, also when one of its copies is out already
    last = await db.backup_runs.find_one(over, {"_id": 0}, sort=[("at", -1)])
    out = await db.backup_runs.find_one({**over, "$or": [{"out.email.ok": True}, {"out.store.ok": True}]}, {"_id": 0}, sort=[("at", -1)])
    last = last or out                                                     # the very first one may have finished between these two lines
    out_at = max((v["at"] for v in out["out"].values() if v.get("ok")), default=None) if out else None
    if not ready(cfg):
        level = "off"
    elif not out_at:
        level = "bad" if last else "warn"
    else:
        old = _now() - datetime.fromisoformat(out_at)
        level = "bad" if old > timedelta(hours=50) else "warn" if last["status"] != "ok" or old > timedelta(hours=27) else "good"
    return {"level": level, "last": last, "out": out, "out_at": out_at, "next_at": next_time() if ready(cfg) else None, "running": running}


# ───────────────────────────── opening one to look ─────────────────────────────
def _look(path: str, password: str) -> Dict[str, Any]:
    with open(path, "rb") as f:
        back = bf.read(f, password=password)
    return {"made_at": back["made_at"], "version": back["about"].get("version", ""), "has_key": bool(back["secret"].get("CRED_ENCRYPTION_KEY")),
            "inside": {**{v: back["docs"].get(k, 0) for k, v in SHOWN.items()}, "records": sum(back["docs"].values()),
                       "files": sum(f["count"] for f in back["files"].values()), "file_bytes": sum(f["bytes"] for f in back["files"].values())}}


async def look(run: Dict[str, Any], password: str, where: str = "here") -> Dict[str, Any]:
    """Open a backup with the password and count what's in it. Nothing is changed, and nothing is kept."""
    if where != "store":
        path = folder() / run["name"]
        if not path.exists():
            raise RuntimeError("This file isn't on the server any more")
        return await asyncio.to_thread(_look, str(path), password)
    s = (await settings())["store"]
    fd, tmp = tempfile.mkstemp(prefix="look-", dir=str(folder()))
    os.close(fd)
    try:
        await s3_store.fetch(store_cfg(s), s["prefix"] + run["name"], tmp)
        return await asyncio.to_thread(_look, tmp, password)
    finally:
        os.unlink(tmp)
