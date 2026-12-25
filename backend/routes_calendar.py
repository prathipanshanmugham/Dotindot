"""v4.1 Calendar sync — a private calendar link per person that Google Calendar (and Apple / Outlook) subscribes to.

What's in it (only what that person can see): their lead follow-ups, milestones and end dates of projects they're
on, their leave, holidays for their location, and — for people with billing — invoice due dates. Google refreshes
subscribed calendars every few hours, so changes show up later the same day.

The link carries a random key; only its SHA-256 is stored, so the full link is shown once (and can be reset).
"""
import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from auth import get_current_user, log_activity
from database import db
from clock import ist_today
from permissions import has_permission, scoped_client_ids
from settling import left_to_pay

router = APIRouter()
OPEN_STAGES = ["new", "contacted", "qualified", "proposal", "negotiation"]


def _h(t: str) -> str:
    return hashlib.sha256((t or "").encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """iCalendar lines are at most 75 bytes; longer ones continue on the next line after a space."""
    b = line.encode()
    if len(b) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        e = ch.encode()
        if len(cur) + len(e) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += e
    out.append(cur.decode())
    return "\r\n ".join(out)


def _day(iso: str) -> str:
    return iso[:10].replace("-", "")


def event(uid: str, start: str, end: Optional[str], summary: str, desc: str = "", url: str = "") -> list:
    last = date.fromisoformat((end or start)[:10]) + timedelta(days=1)   # all-day events end the day after
    lines = ["BEGIN:VEVENT", f"UID:{uid}@dotindot", f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
             f"DTSTART;VALUE=DATE:{_day(start)}", f"DTEND;VALUE=DATE:{last.strftime('%Y%m%d')}", f"SUMMARY:{_esc(summary)}",
             "TRANSP:TRANSPARENT"]
    if desc:
        lines.append(f"DESCRIPTION:{_esc(desc)}")
    if url:
        lines.append(f"URL:{url}")
    lines.append("END:VEVENT")
    return lines


async def build_ics(user: dict, base: str) -> str:
    from routes_daily import _home_branch
    today = ist_today()
    since, until = (today - timedelta(days=60)).isoformat(), (today + timedelta(days=400)).isoformat()
    ev = []
    async for l in db.leads.find({"owner_id": user["id"], "stage": {"$in": OPEN_STAGES}, "follow_up_date": {"$gte": since, "$lte": until}},
                                 {"_id": 0, "id": 1, "name": 1, "company": 1, "follow_up_date": 1, "contact_phone": 1}):
        ev += event(f"followup-{l['id']}-{l['follow_up_date']}", l["follow_up_date"], None, f"Follow up: {l.get('company') or l['name']}",
                    f"Lead: {l['name']}" + (f" · {l['contact_phone']}" if l.get("contact_phone") else ""), f"{base}/app/sales/leads/{l['id']}")
    async for p in db.projects.find({"team_member_ids": user["id"], "status": {"$nin": ["completed"]}}, {"_id": 0, "id": 1, "name": 1, "end_date": 1, "milestones": 1}):
        for m in p.get("milestones") or []:
            if m.get("due_date") and not m.get("done") and since <= m["due_date"] <= until:
                ev += event(f"milestone-{m.get('id') or m['title'][:20]}-{p['id']}", m["due_date"], None, f"{m['title']} — {p['name']}",
                            "Stage of a project", f"{base}/app/projects/{p['id']}")
        if p.get("end_date") and since <= p["end_date"] <= until:
            ev += event(f"project-end-{p['id']}", p["end_date"], None, f"Project due: {p['name']}", "", f"{base}/app/projects/{p['id']}")
    async for r in db.leave_requests.find({"user_id": user["id"], "status": {"$in": ["approved", "pending"]}, "to": {"$gte": since}}, {"_id": 0}):
        ev += event(f"leave-{r['id']}", r["from"], r["to"], f"{r['type_label']}{' (waiting for approval)' if r['status'] == 'pending' else ''}",
                    r.get("reason") or "", f"{base}/app/my-hr?tab=leave")
    br = _home_branch(user)
    async for h in db.holidays.find({"date": {"$gte": since, "$lte": until}}, {"_id": 0}):
        if not h.get("branch_ids") or (br and br in h["branch_ids"]):
            ev += event(f"holiday-{h.get('id') or h['date']}", h["date"], None, h["name"] + (" (optional)" if h.get("type") == "optional" else ""), "Holiday")
    if has_permission(user, "billing"):
        scope = await scoped_client_ids(user)
        async for d in db.billing_docs.find({"type": "invoice", "status": {"$in": ["sent", "part_paid", "overdue"]}, "due_date": {"$gte": since, "$lte": until}},
                                            {"_id": 0, "id": 1, "number": 1, "due_date": 1, "client_id": 1, "client_name": 1, "total": 1, "payments": 1, "credited": 1, "currency": 1}):
            if scope is not None and d.get("client_id") and d["client_id"] not in scope:
                continue
            bal = left_to_pay(d)
            if bal > 0:
                ev += event(f"invoice-{d['id']}", d["due_date"], None, f"Invoice due: {d['number']} {d.get('client_name') or ''}".strip(),
                            f"{d.get('currency', 'INR')} {bal:,.2f} outstanding", f"{base}/app/finance/billing/{d['id']}")
        from scope import visible
        plans = await db.plans.find({"status": "active", "end_date": {"$gte": since, "$lte": until}}, {"_id": 0}).to_list(2000)
        for p in (await visible(user)).only("plans", plans):
            ev += event(f"plan-end-{p['id']}", p["end_date"], None, f"Plan ends: {p['name']}", "Renew it, or let it end", f"{base}/app/finance/plans/{p['id']}")
    from routes_infra import calendar_rows
    for i in await calendar_rows(user, since, until):
        what = "expires" if i["kind"] == "domain" else "renews"
        ev += event(f"infra-{i['id']}-{i['renews_on']}", i["renews_on"], None, f"{i['name']} {what}{' (renews itself)' if i.get('auto_renew') else ''}",
                    " · ".join(x for x in (i.get("provider_name"), i.get("client_name")) if x), f"{base}/app/infra/{i['id']}")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dotindot Creative//dotindot//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_esc('dotindot — ' + user['name'].split(' ')[0])}", "X-WR-TIMEZONE:Asia/Kolkata",
             "REFRESH-INTERVAL;VALUE=DURATION:PT3H", "X-PUBLISHED-TTL:PT3H"] + ev + ["END:VCALENDAR"]
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def _links(base: str, token: str) -> dict:
    https = f"{base}/api/calendar/{token}.ics"
    webcal = "webcal://" + https.split("://", 1)[1]
    return {"url": https, "webcal": webcal, "google": f"https://calendar.google.com/calendar/render?cid={quote(webcal, safe='')}"}


@router.get("/calendar/feed")
async def feed_status(user: dict = Depends(get_current_user)):
    f = await db.calendar_feeds.find_one({"user_id": user["id"]}, {"_id": 0, "hash": 0})
    return {"active": bool(f), "created_at": (f or {}).get("created_at"), "last_fetch": (f or {}).get("last_fetch"), "fetches": (f or {}).get("fetches", 0)}


@router.post("/calendar/feed")
async def make_feed(request: Request, user: dict = Depends(get_current_user)):
    """Make (or reset) your private calendar link. The old link stops working."""
    from ai_connector import base_url
    token = "cal_" + secrets.token_urlsafe(32)
    await db.calendar_feeds.update_one({"user_id": user["id"]}, {"$set": {"user_id": user["id"], "hash": _h(token), "created_at": _now(), "last_fetch": None, "fetches": 0}},
                                       upsert=True)
    await log_activity(user, "calendar_link_created", "user", user["id"], user["name"])
    return {"active": True, **_links(await base_url(request), token)}


@router.delete("/calendar/feed")
async def drop_feed(user: dict = Depends(get_current_user)):
    await db.calendar_feeds.delete_one({"user_id": user["id"]})
    await log_activity(user, "calendar_link_removed", "user", user["id"], user["name"])
    return {"active": False}


@router.get("/calendar/{token}.ics", include_in_schema=False)
async def feed(token: str, request: Request):
    from ai_connector import base_url
    f = await db.calendar_feeds.find_one({"hash": _h(token)}, {"_id": 0})
    if not f:
        raise HTTPException(status_code=404, detail="This calendar link isn't valid any more")
    user = await db.users.find_one({"id": f["user_id"], "is_active": {"$ne": False}}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(status_code=404, detail="This calendar link isn't valid any more")
    await db.calendar_feeds.update_one({"user_id": f["user_id"]}, {"$set": {"last_fetch": _now()}, "$inc": {"fetches": 1}})
    return Response(await build_ics(user, await base_url(request)), media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=900", "Content-Disposition": 'inline; filename="dotindot.ics"'})
