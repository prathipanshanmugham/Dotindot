"""v3.3 Website editor.

The public website (website/, served at /) is a static build. Its solutions, testimonials, team, key numbers and contact
details live here so the team can change them without code. The website names no client (v4.13): there is no field for one. Every change is saved,
exported to website/content.json, and the site is rebuilt next to the live one and swapped in (about a second).

Collections: site_solutions, site_testimonials, site_team, site_locations (offices), site_certs (certification and partner
logos), site_insights (articles) — one row per item, with `visible` and `order` — and site_settings (id "website":
numbers, contact details, social links, SEO, legal pages, llms.txt, pictures of our own in the place of the stock photographs,
the chat assistant and the last publish).
Chat conversations from the website assistant are in chat_sessions (see routes_chat.py).
Permissions: `website` opens the editor, `website.manage` changes content, `website.delete` deletes (24h recycle bin).
Images: PNG, JPEG or WebP up to 5 MB, turned upright, re-encoded (metadata stripped, at most 1600 px) into website/media/ and served
at /media/. A photograph for the pages is kept at 1800 px, with a second one of 800 px for phones.
A testimonial appears on the site only when it is marked visible AND the client has agreed to be quoted, and then without a name:
the site says "Founder, food company in Erode".
"""
import asyncio
import io
import json
import logging
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from auth import get_current_user, log_activity
from database import db
from permissions import has_permission
from routes_records import hard_delete
from web_static import SITE_DIR

router = APIRouter()
logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parent.parent
WEBSITE = Path(os.environ.get("WEBSITE_SRC") or REPO / "website").resolve()
CONTENT_FILE = Path(os.environ.get("WEBSITE_CONTENT_FILE") or WEBSITE / "content.json")
MEDIA_DIR = Path(os.environ.get("WEBSITE_MEDIA_DIR") or WEBSITE / "media").resolve()
MAX_IMAGE = 5 * 1024 * 1024
PHOTO_MIN = 1000                                          # narrower than this, a photograph looks blurred across a page
MEDIA_RE = re.compile(r"^media/[0-9a-f-]{36}\.webp$")

KINDS = {
    "solutions": {"coll": "site_solutions", "label": "solution"},
    "testimonials": {"coll": "site_testimonials", "label": "testimonial"},
    "team": {"coll": "site_team", "label": "team member"},
    "locations": {"coll": "site_locations", "label": "office"},
    "certifications": {"coll": "site_certs", "label": "certification"},
    "insights": {"coll": "site_insights", "label": "article"},
}
# per kind: field -> (max length, required)
FIELDS = {
    # scope is one line per part, "Heading: what it does"; tech is what it is built with, connects what it works with
    "solutions": {"title": (140, True), "industry": (160, False), "lead": (300, False), "summary": (600, False), "scope": (2400, False), "tech": (300, False), "connects": (300, False),
                  "image": (80, False), "slug": (80, False)},
    "locations": {"name": (80, True), "address": (300, True), "city": (60, False), "country": (60, False), "phone": (30, False),
                  "email": (120, False), "hours": (100, False), "map_url": (500, False)},
    "certifications": {"name": (100, True), "logo": (80, False), "url": (300, False)},
    "insights": {"title": (140, True), "slug": (80, False), "summary": (300, True), "body": (30000, True), "date": (10, False),
                 "image": (80, False), "seo_title": (70, False), "seo_description": (170, False)},
    "testimonials": {"quote": (600, True), "name": (80, True), "company": (80, False), "role": (80, False), "business": (80, False)},      # name and company stay in the app
    "team": {"name": (80, True), "role": (80, True), "bio": (400, False), "photo": (80, False), "linkedin": (300, False)},
}
URL_FIELDS = {"url", "linkedin", "map_url"}
IMAGE_FIELDS = {"logo", "photo", "image"}
MULTILINE = {"quote", "bio", "summary", "address", "body", "scope"}
SERVICE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")      # the services a solution belongs to, by their web address (/services/<slug>/)
BOOLS = {"visible": None, "consent": "testimonials", "hq": "locations"}
# social profiles shown as icons in the website footer, in the order the team sets
SOCIAL_PLATFORMS = {"instagram": "Instagram", "facebook": "Facebook", "youtube": "YouTube", "linkedin": "LinkedIn", "x": "X", "threads": "Threads",
                    "whatsapp": "WhatsApp", "tiktok": "TikTok", "pinterest": "Pinterest", "behance": "Behance", "dribbble": "Dribbble",
                    "github": "GitHub", "medium": "Medium", "telegram": "Telegram", "google": "Google Business Profile", "other": "Other"}
SOCIAL_MAX = 15


def _social_list(v) -> list:
    """Saved profiles as [{platform, url, label}], also reading the older {platform: url} form."""
    if isinstance(v, dict):
        order = ("instagram", "facebook", "youtube", "linkedin", "x")
        return [{"platform": k, "url": v[k], "label": ""} for k in order if (v.get(k) or "").strip()]
    out = []
    for r in v or []:
        if isinstance(r, dict) and r.get("platform") in SOCIAL_PLATFORMS and (r.get("url") or "").strip():
            out.append({"platform": r["platform"], "url": r["url"].strip(), "label": (r.get("label") or "").strip()})
    return out


def _now():
    return datetime.now(timezone.utc).isoformat()


def _kind(kind: str) -> dict:
    if kind not in KINDS:
        raise HTTPException(status_code=404, detail="Unknown section")
    return KINDS[kind]


def _need(user: dict, key: str, what: str):
    if not has_permission(user, key):
        raise HTTPException(status_code=403, detail=f"You don't have permission to {what} the website")


def _clean(kind: str, data: dict, partial: bool) -> dict:
    out = {}
    for f, (mx, required) in FIELDS[kind].items():
        if f not in data or data[f] is None:
            if required and not partial:
                raise HTTPException(status_code=400, detail=f"{f.capitalize()} is required")
            continue
        v = re.sub(r"\s+", " ", str(data[f])).strip() if f not in MULTILINE else re.sub(r"\r\n?", "\n", str(data[f])).strip()
        if required and not v:
            raise HTTPException(status_code=400, detail=f"{f.capitalize()} is required")
        if len(v) > mx:
            raise HTTPException(status_code=400, detail=f"{f.capitalize()} is too long (max {mx} characters)")
        if v and f in URL_FIELDS:
            if not re.match(r"^https?://[^\s<>\"']+$", v):
                v = "https://" + v if re.match(r"^[\w.-]+\.[a-z]{2,}(/[^\s<>\"']*)?$", v, re.I) else None
                if not v:
                    raise HTTPException(status_code=400, detail=f"{f.capitalize()} must be a web address, like https://example.com")
        if v and f in IMAGE_FIELDS:
            if not MEDIA_RE.match(v) or not (MEDIA_DIR / v.split("/", 1)[1]).is_file():
                raise HTTPException(status_code=400, detail="Upload the image again")
        if v and f == "email" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise HTTPException(status_code=400, detail="Check the email address")
        if f == "slug":
            v = _slug(v)
        if v and f == "date":
            try:
                datetime.strptime(v, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Date must look like 2026-11-09")
        out[f] = v
    if kind == "solutions" and data.get("services") is not None:
        picked = [str(x).strip() for x in data["services"]]
        if len(picked) > 12 or any(len(x) > 60 or not SERVICE.match(x) for x in picked):
            raise HTTPException(status_code=400, detail="Pick the services from the list")
        out["services"] = list(dict.fromkeys(picked))
    for b, only in BOOLS.items():
        if b in data and data[b] is not None and (only is None or only == kind):
            out[b] = bool(data[b])
    return out


def _slug(v: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", (v or "").lower())).strip("-")[:80].strip("-")


async def _free_address(title: str) -> str:
    """A web address for a solution (/solutions/<slug>/) that no other one has."""
    base = _slug(title) or "solution"
    taken = {r.get("slug") for r in await db.site_solutions.find({}, {"_id": 0, "slug": 1}).to_list(1000)}
    return next(x for x in [base] + [f"{base[:74].strip('-')}-{n}" for n in range(2, 1002)] if x not in taken)


async def _check_solution(data: dict, item_id: Optional[str] = None) -> dict:
    """Solutions: the web address is made once from the title and kept when the texts change."""
    data.pop("slug", None)
    if not item_id:
        data["slug"] = await _free_address(data.get("title") or "")
    return data


async def _check_article(data: dict, item_id: Optional[str] = None) -> dict:
    """Articles: a unique web address (slug) from the title, and a date."""
    if "title" in data and not data.get("slug") and not item_id:
        data["slug"] = _slug(data["title"])
    if "slug" in data:
        if not data["slug"]:
            raise HTTPException(status_code=400, detail="The web address needs at least one letter or number")
        clash = await db.site_insights.find_one({"slug": data["slug"], **({"id": {"$ne": item_id}} if item_id else {})}, {"_id": 0, "title": 1})
        if clash:
            raise HTTPException(status_code=400, detail=f"Another article already uses /insights/{data['slug']}/ — change the web address")
    if not item_id and not data.get("date"):
        data["date"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return data


class Item(BaseModel):
    description: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    hours: Optional[str] = None
    map_url: Optional[str] = None
    slug: Optional[str] = None
    body: Optional[str] = None
    date: Optional[str] = None
    image: Optional[str] = None
    seo_title: Optional[str] = None
    seo_description: Optional[str] = None
    hq: Optional[bool] = None
    name: Optional[str] = None
    industry: Optional[str] = None
    url: Optional[str] = None
    logo: Optional[str] = None
    quote: Optional[str] = None
    role: Optional[str] = None
    company: Optional[str] = None
    business: Optional[str] = None
    photo: Optional[str] = None
    bio: Optional[str] = None
    linkedin: Optional[str] = None
    lead: Optional[str] = None
    scope: Optional[str] = None
    tech: Optional[str] = None
    connects: Optional[str] = None
    services: Optional[List[str]] = None
    title: Optional[str] = None
    summary: Optional[str] = None
    visible: Optional[bool] = None
    consent: Optional[bool] = None


class Order(BaseModel):
    ids: List[str]


class Number(BaseModel):
    value: str
    label: str


class SeoIn(BaseModel):
    google: Optional[str] = None
    bing: Optional[str] = None
    ga4: Optional[str] = None
    pages: Optional[Dict[str, Dict[str, str]]] = None


class PagesIn(BaseModel):
    privacy: Optional[str] = None
    terms: Optional[str] = None
    llms: Optional[str] = None
    solutions_intro: Optional[str] = None


class PhotoIn(BaseModel):
    image: str = ""       # empty: back to the stock photograph
    alt: str = ""


class ChatIn(BaseModel):
    enabled: Optional[bool] = None
    name: Optional[str] = None
    greeting: Optional[str] = None
    instructions: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    daily_limit: Optional[int] = None


class SettingsIn(BaseModel):
    seo: Optional[SeoIn] = None
    pages: Optional[PagesIn] = None
    photos: Optional[Dict[str, PhotoIn]] = None
    chat: Optional[ChatIn] = None
    numbers: Optional[List[Number]] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    phone_display: Optional[str] = None
    whatsapp: Optional[str] = None
    social: Optional[List[Dict[str, str]]] = None


# ---------------------------------------------------------------- first use: start from what's live
def _config() -> dict:
    try:
        return json.loads((WEBSITE / "site.config.json").read_text())
    except Exception:
        return {}


DEFAULT_CHAT = {"enabled": True, "name": "Dot", "greeting": "", "instructions": "", "provider": "", "model": "", "daily_limit": 400}


def _untouched(row: Optional[dict]) -> bool:
    """A row the website brought with it that nobody has changed in the app: it follows the texts we ship."""
    return bool(row) and row.get("created_by") == "website" and row.get("updated_at") == row.get("created_at")


LEGACY_SEEDED = {"answer-every-lead-in-60-seconds", "creative-testing-system", "geo-vs-seo", "get-cited-by-ai-assistants",
                 "website-speed-is-a-sales-problem", "what-should-a-lead-cost"}  # the articles v3.3 shipped with


def _shipped(name: str) -> list:
    try:
        return json.loads((WEBSITE / "src" / name).read_text())
    except Exception:
        return []


async def _claim(field: str, slug: str) -> bool:
    """True the first time a built-in item is added, once in the life of this database: two requests at the same moment don't add it twice."""
    r = await db.site_settings.update_one({"id": "website", field: {"$ne": slug}}, {"$addToSet": {field: slug}})
    return r.modified_count == 1


async def _seed_articles(now: str, doc: Optional[dict] = None) -> int:
    """The site's built-in articles (website/src/insights.json) become editable rows. New built-in articles are added
    once, when they first ship; an article you delete, rename or edit stays that way, one you never touched follows the
    text we ship. Returns how many were added or refreshed."""
    doc = doc if doc is not None else (await db.site_settings.find_one({"id": "website"}, {"_id": 0}) or {})
    if doc.get("seeded_articles") and not doc.get("seeded_article_slugs"):
        await db.site_settings.update_one({"id": "website"}, {"$addToSet": {"seeded_article_slugs": {"$each": sorted(LEGACY_SEEDED)}}})
    have = {r.get("slug"): r for r in await db.site_insights.find({}, {"_id": 0}).to_list(1000)}
    changed = 0
    for a in _shipped("insights.json"):
        sl = a.get("slug")
        if not sl or not a.get("title"):
            continue
        text, first = {k: a.get(k, "") for k in ("title", "summary", "body")}, await _claim("seeded_article_slugs", sl)
        if sl in have:
            if _untouched(have[sl]) and any(have[sl].get(k) != v for k, v in text.items()):
                await db.site_insights.update_one({"id": have[sl]["id"]}, {"$set": text})
                changed += 1
        elif first:
            await db.site_insights.insert_one({"id": str(uuid.uuid4()), "slug": sl, **text, "date": a.get("date", now[:10]), "image": "", "seo_title": "", "seo_description": "",
                                               "visible": True, "order": 0, "created_at": now, "updated_at": now, "created_by": "website"})
            changed += 1
    await db.site_settings.update_one({"id": "website"}, {"$set": {"seeded_articles": True}})
    return changed


async def _seed_solutions(now: str) -> int:
    """The solutions the site ships with (website/src/solutions.json) become editable rows, by the same rules as the articles. One that is no longer
    in the file goes with it, as long as nobody touched it."""
    shipped = [p for p in _shipped("solutions.json") if p.get("slug") and p.get("title")]
    there = await db.site_solutions.find({}, {"_id": 0}).to_list(1000)
    have, order = {r.get("slug"): r for r in there}, max([int(r.get("order") or 0) for r in there], default=-1) + 1
    changed = 0
    for p in shipped:
        sl, first = p["slug"], await _claim("seeded_solution_slugs", p["slug"])
        text = {**{k: p.get(k, "") for k in ("title", "industry", "lead", "summary", "tech", "connects")}, "scope": "\n".join(p.get("scope") or []), "services": p.get("services") or []}
        if sl in have:
            if _untouched(have[sl]) and any(have[sl].get(k) != v for k, v in text.items()):
                await db.site_solutions.update_one({"id": have[sl]["id"]}, {"$set": text})
                changed += 1
        elif first:
            await db.site_solutions.insert_one({"id": str(uuid.uuid4()), "slug": sl, **text, "image": "", "visible": True, "order": order, "created_at": now, "updated_at": now, "created_by": "website"})
            changed, order = changed + 1, order + 1
    if shipped:
        gone = [r["id"] for r in there if _untouched(r) and r.get("slug") not in {p["slug"] for p in shipped}]
        changed += (await db.site_solutions.delete_many({"id": {"$in": gone}})).deleted_count if gone else 0
    return changed + await _retire_projects(now, order)


async def _retire_projects(now: str, order: int) -> int:
    """v4.13: the website names no client, so the projects it showed until then ("Our work", site_cases) make room for the solutions. The ones that came with
    the site go. One that somebody in the team wrote or changed becomes a hidden solution without the client: they check the text and show it again."""
    rows = await db.site_cases.find({}, {"_id": 0}).sort("order", 1).to_list(1000)
    for i, r in enumerate(rows):
        if not _untouched(r) and r.get("title"):
            kept = {**{k: r.get(k) or "" for k in ("title", "industry", "lead", "summary", "scope", "image")}, "tech": "", "connects": "", "services": r.get("services") or [], "slug": await _free_address(r["title"]),
                    "visible": False, "order": order + i, "created_at": r.get("created_at") or now, "updated_at": now, "created_by": r.get("created_by")}
            await db.site_solutions.update_one({"id": r["id"]}, {"$setOnInsert": kept}, upsert=True)
        await db.site_cases.delete_one({"id": r["id"]})
    return len(rows)


async def sync_on_startup():
    """After a deploy: new or improved built-in articles and solutions (when the editor is in use) and, once, the old careers roles as job posts.
    Republishes when anything changed, so the live site matches the app."""
    try:
        from routes_jobs import seed_jobs
        jobs = await seed_jobs()
        doc = await db.site_settings.find_one({"id": "website"}, {"_id": 0})
        articles = await _seed_articles(_now(), doc) if doc else 0
        solutions = await _seed_solutions(_now()) if doc else 0
        if jobs or articles or solutions:
            await publish(None)
    except Exception as e:  # never block startup
        print("website sync skipped:", e)


async def _settings() -> dict:
    doc = await db.site_settings.find_one({"id": "website"}, {"_id": 0})
    if doc:
        if not doc.get("seeded_article_slugs"):
            await _seed_articles(_now(), doc)
        if doc.get("seeded_solution_slugs") is None:
            await _seed_solutions(_now())
        return doc
    c = _config()
    now = _now()
    doc = {"id": "website", "numbers": [], "email": c.get("email", ""), "phone": c.get("phone", ""), "phone_display": c.get("phoneDisplay", ""),
           "whatsapp": c.get("whatsapp", ""), "social": _social_list(c.get("social")), "publish": None, "created_at": now}
    seed = {"testimonials": [{"quote": x.get("quote"), "name": "", "company": "", "role": x.get("role", ""), "business": x.get("business", ""), "consent": True} for x in c.get("testimonials") or [] if x.get("quote")],
            "team": [{"name": x.get("name"), "role": x.get("role", ""), "bio": x.get("bio", ""), "linkedin": x.get("linkedin", "")} for x in c.get("team") or [] if x.get("name")]}
    for kind, rows in seed.items():
        for i, r in enumerate(rows):
            await db[KINDS[kind]["coll"]].insert_one({"id": str(uuid.uuid4()), **r, "visible": True, "order": i, "created_at": now, "updated_at": now, "created_by": "website config"})
    doc.update({"seo": {}, "pages": {}, "chat": dict(DEFAULT_CHAT)})
    await db.site_settings.update_one({"id": "website"}, {"$setOnInsert": doc}, upsert=True)
    await _seed_articles(now)
    await _seed_solutions(now)
    return await db.site_settings.find_one({"id": "website"}, {"_id": 0})


async def _rows(kind: str) -> list:
    sort = [("date", -1), ("created_at", -1)] if kind == "insights" else [("order", 1), ("created_at", 1)]
    return await db[KINDS[kind]["coll"]].find({}, {"_id": 0}).sort(sort).to_list(500)


def site_index() -> dict:
    """What the last build knew: the page list (for SEO), the generated llms.txt and the chat assistant's facts."""
    try:
        return json.loads((WEBSITE / "site-index.json").read_text())
    except Exception:
        return {}


def site_photos(settings: dict, idx: dict) -> list:
    """The photographs of the website (website/src/photos.json): what each one shows, on which pages, and the picture of our own in its place."""
    built, own = {p.get("key"): p for p in idx.get("photos") or []}, settings.get("photos") or {}
    titles = {p.get("path"): p.get("title", "").split(" | ")[0].split(": ")[0] for p in idx.get("pages") or []}
    try:
        photos = json.loads((WEBSITE / "src" / "photos.json").read_text())
    except Exception:
        return []
    out = []
    for key, p in photos.items():
        b, mine = built.get(key) or {}, own.get(key) or {}
        pages = [{"path": x, "title": "Home page" if x == "/" else titles.get(x) or x} for x in b.get("pages") or []]
        out.append({"key": key, "shows": p.get("alt", ""), "by": p.get("by", ""), "link": p.get("link", ""), "thumb": b.get("thumb", ""), "pages": pages,
                    "own": {"image": mine["image"], "alt": mine.get("alt", "")} if mine.get("image") else None})
    spot = {k: (b.get("spot") if (b.get("spot") or -1) >= 0 else 10 ** 9) for k, b in built.items()}      # in the order of the home page, the others after it
    return sorted(out, key=lambda x: (spot.get(x["key"], 10 ** 9), -len(x["pages"]), x["key"]))


def default_pages() -> dict:
    try:
        return json.loads((WEBSITE / "src" / "pages.json").read_text())
    except Exception:
        return {}


# ---------------------------------------------------------------- publish: export → build next to live → swap
_lock = asyncio.Lock()


async def _jobs() -> list:
    from routes_jobs import jobs_for_site
    return await jobs_for_site()


async def export_content() -> dict:
    s = await _settings()
    pick = lambda r, keys: {k: r.get(k, "") for k in keys}  # noqa: E731
    data = {
        "solutions": [{**pick(r, ("slug", "title", "industry", "lead", "summary", "scope", "tech", "connects", "image")), "services": r.get("services") or []} for r in await _rows("solutions") if r.get("visible", True)],
        "locations": [{**pick(r, ("name", "address", "city", "country", "phone", "email", "hours", "map_url")), "hq": bool(r.get("hq"))}
                      for r in await _rows("locations") if r.get("visible", True)],
        "certifications": [pick(r, ("name", "logo", "url")) for r in await _rows("certifications") if r.get("visible", True)],
        "insights": [{**pick(r, ("slug", "title", "summary", "body", "date", "image", "seo_title", "seo_description")), "updated": (r.get("updated_at") or "")[:10]}
                     for r in await _rows("insights") if r.get("visible", True)],
        "seo": s.get("seo") or {}, "pages": {k: v for k, v in (s.get("pages") or {}).items() if k.removesuffix("_updated") in PagesIn.model_fields},
        "photos": {k: {"image": v["image"], "alt": v.get("alt", "")} for k, v in (s.get("photos") or {}).items() if v.get("image")},
        "chat": {k: (s.get("chat") or DEFAULT_CHAT).get(k, DEFAULT_CHAT[k]) for k in ("enabled", "name", "greeting")},
        "testimonials": [pick(r, ("quote", "role", "business")) for r in await _rows("testimonials") if r.get("visible", True) and r.get("consent")],      # never the name or the company
        "team": [pick(r, ("name", "role", "bio", "photo", "linkedin")) for r in await _rows("team") if r.get("visible", True)],
        "proof": [{"value": n["value"], "label": n["label"]} for n in s.get("numbers") or [] if n.get("value") and n.get("label")],
        "email": s.get("email", ""), "phone": s.get("phone", ""), "phoneDisplay": s.get("phone_display", ""), "whatsapp": s.get("whatsapp", ""),
        "social": [{"platform": r["platform"], "url": r["url"], "name": r["label"] if r["platform"] == "other" else SOCIAL_PLATFORMS[r["platform"]]}
                   for r in _social_list(s.get("social"))],
        "jobs": await _jobs(),
        "exported_at": _now(),
    }
    CONTENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONTENT_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, CONTENT_FILE)
    return data


async def publish(user: Optional[dict] = None) -> dict:
    async with _lock:
        state = {"at": _now(), "by": (user or {}).get("name") or "system"}
        try:
            await export_content()
            node = os.environ.get("NODE_BIN") or shutil.which("node") or next((n for n in ("/usr/bin/node", "/usr/local/bin/node") if os.path.exists(n)), None)
            if not node or not (WEBSITE / "build.mjs").is_file():
                raise RuntimeError("Node.js isn't available on this server, so the website couldn't be rebuilt")
            new, prev = SITE_DIR.with_name(SITE_DIR.name + ".app"), SITE_DIR.with_name(SITE_DIR.name + ".prev")      # not .new: a deploy builds there, and one took it from under the other
            shutil.rmtree(new, ignore_errors=True)
            env = {**os.environ, "OUT_DIR": str(new), "CONTENT_FILE": str(CONTENT_FILE),
                   "PATH": f"{WEBSITE / '.tools' / 'node_modules' / '.bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
            env.pop("PREVIEW", None)
            proc = await asyncio.create_subprocess_exec(node, "build.mjs", cwd=str(WEBSITE), env=env,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            try:
                out, err = await asyncio.wait_for(proc.communicate(), timeout=180)
            except asyncio.TimeoutError:
                proc.kill()
                raise RuntimeError("The website build took too long")
            # "built 49 pages" is the last thing the build says, once everything is written. The exit code alone isn't enough: when the program that started
            # the app ignores its children (SIGCHLD), the code is lost and a good build looked like a failed one, on the live server every time until v4.8.
            said = (err or out or b"").decode(errors="replace").strip().splitlines()[-3:]
            if not re.search(rb"^built \d+ pages", out or b"", re.M):
                raise RuntimeError("The website build failed: " + (" | ".join(said) or f"it stopped with code {proc.returncode}"))
            missing = [f for f in ("index.html", "sitemap.xml") if not (new / f).is_file()]
            if missing:
                raise RuntimeError(f"The website was built, but {' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing now. Does something else work in {new.parent}?")
            if proc.returncode != 0:
                logger.warning("The website build finished, but its exit code came back as %s", proc.returncode)
            shutil.rmtree(prev, ignore_errors=True)
            if SITE_DIR.exists():
                os.replace(SITE_DIR, prev)
            os.replace(new, SITE_DIR)
            state.update(status="live", error=None)
        except Exception as e:  # content is saved either way; the editor shows what went wrong
            state.update(status="error", error=str(e)[:400])
        await db.site_settings.update_one({"id": "website"}, {"$set": {"publish": state}})
        return state


# ---------------------------------------------------------------- read
@router.get("/website")
async def get_website(user: dict = Depends(get_current_user)):
    _need(user, "website", "view")
    s = await _settings()
    idx = site_index()
    from routes_ai import pick_provider, PROVIDERS as AI_PROVIDERS
    chat = {**DEFAULT_CHAT, **(s.get("chat") or {})}
    prov = await pick_provider(chat.get("provider") or "")
    settings = {k: v for k, v in s.items() if k != "publish"}
    settings["social"] = _social_list(s.get("social"))
    content, own = {k: await _rows(k) for k in KINDS}, {p.get("slug") for p in _shipped("solutions.json")}
    for row in content["solutions"]:      # a built-in solution comes with an example screen of its own; the editor shows its share image instead
        card = f"solutions-{row.get('slug')}.jpg"
        row["site_picture"] = f"/assets/og/{card}" if row.get("slug") in own and (WEBSITE / "assets" / "og" / card).is_file() else ""
    return {**content, "settings": settings, "social_platforms": SOCIAL_PLATFORMS, "publish": s.get("publish"),
            "pages_index": [p for p in (idx.get("pages") or []) if p.get("kind") not in ("article", "job")], "llms_generated": idx.get("llms_generated", ""),
            "default_pages": default_pages(), "photos": site_photos(s, idx), "chat": chat,
            "chat_status": {"provider": prov, "provider_label": AI_PROVIDERS[prov]["label"] if prov else "", "providers": {k: v["label"] for k, v in AI_PROVIDERS.items()},
                            "conversations": await db.chat_sessions.count_documents({}), "leads": await db.chat_sessions.count_documents({"lead_id": {"$ne": None}})},
            "can_manage": has_permission(user, "website.manage"), "can_delete": has_permission(user, "website.delete")}


@router.get("/website/chats")
async def list_chats(limit: int = 60, leads_only: bool = False, user: dict = Depends(get_current_user)):
    _need(user, "website.manage", "see the chat conversations on")
    q = {"lead_id": {"$ne": None}} if leads_only else {}
    rows = await db.chat_sessions.find(q, {"_id": 0, "ip_hash": 0}).sort("updated_at", -1).to_list(max(1, min(limit, 200)))
    return [{"id": r["id"], "created_at": r.get("created_at"), "updated_at": r.get("updated_at"), "page": r.get("page", ""), "mode": r.get("mode", ""),
             "visitor_messages": sum(1 for m in (r.get("messages") or []) if m.get("role") == "user"), "lead": r.get("lead") or {}, "lead_id": r.get("lead_id"),
             "preview": next(((m.get("text") or "")[:140] for m in (r.get("messages") or []) if m.get("role") == "user"), "")} for r in rows]


@router.get("/website/chats/{chat_id}")
async def get_chat(chat_id: str, user: dict = Depends(get_current_user)):
    _need(user, "website.manage", "see the chat conversations on")
    r = await db.chat_sessions.find_one({"id": chat_id}, {"_id": 0, "ip_hash": 0})
    if not r:
        raise HTTPException(status_code=404, detail="That conversation no longer exists")
    return r


# ---------------------------------------------------------------- media
@router.post("/website/media")
async def upload_media(file: UploadFile = File(...), photo: bool = False, user: dict = Depends(get_current_user)):
    """A picture for the website. photo=true: one that is shown large on the pages, so it has to be wide enough and gets a small version for phones."""
    _need(user, "website.manage", "change")
    raw = await file.read(MAX_IMAGE + 1)
    if len(raw) > MAX_IMAGE:
        raise HTTPException(status_code=400, detail="That image is over 5 MB. Please use a smaller one.")
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("PNG", "JPEG", "WEBP"):
            raise ValueError
        im.load()
        im = ImageOps.exif_transpose(im)      # phones save a picture lying on its side with a note which way is up
    except Exception:
        raise HTTPException(status_code=400, detail="Use a PNG, JPG or WebP image")
    im = im.convert("RGBA") if (im.mode in ("RGBA", "LA", "P") and ("transparency" in im.info or im.mode != "P")) else im.convert("RGB")
    if photo:
        if im.width < PHOTO_MIN:
            raise HTTPException(status_code=400, detail=f"That picture is only {im.width} pixels wide. Use one of at least {PHOTO_MIN:,}, or it looks blurred on the website.")
        im = im.convert("RGB")
    im.thumbnail((1800, 1800) if photo else (1600, 1600))
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4()}.webp"
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=74 if photo else 88, method=5)
    (MEDIA_DIR / name).write_bytes(buf.getvalue())
    if photo:
        small = im.copy()
        small.thumbnail((800, 1800), Image.LANCZOS)
        small.save(MEDIA_DIR / name.replace(".webp", "-800.webp"), "WEBP", quality=70, method=5)
    await log_activity(user, "website_media_uploaded", "website", name, file.filename or name)
    return {"path": f"media/{name}", "url": f"/media/{name}", "width": im.width, "height": im.height}


# ---------------------------------------------------------------- items
@router.post("/website/{kind}")
async def create_item(kind: str, body: Item, user: dict = Depends(get_current_user)):
    spec = _kind(kind)
    _need(user, "website.manage", "change")
    await _settings()
    data = _clean(kind, body.model_dump(), partial=False)
    if kind == "insights":
        data = await _check_article(data)
    if kind == "solutions":
        data = await _check_solution(data)
    last = await db[spec["coll"]].find({}, {"_id": 0, "order": 1}).sort("order", -1).to_list(1)
    now = _now()
    doc = {"id": str(uuid.uuid4()), "visible": True, **({"consent": False} if kind == "testimonials" else {}), **data,
           "order": ((last[0].get("order") or 0) + 1) if last else 0, "created_at": now, "updated_at": now, "created_by": user.get("id")}
    await db[spec["coll"]].insert_one(dict(doc))
    await log_activity(user, "website_item_created", spec["coll"], doc["id"], doc.get("name") or doc.get("title"))
    return {"item": {k: v for k, v in doc.items() if k != "_id"}, "publish": await publish(user)}


@router.put("/website/{kind}/{item_id}")
async def update_item(kind: str, item_id: str, body: Item, user: dict = Depends(get_current_user)):
    spec = _kind(kind)
    _need(user, "website.manage", "change")
    existing = await db[spec["coll"]].find_one({"id": item_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail=f"That {spec['label']} no longer exists")
    data = _clean(kind, body.model_dump(exclude_unset=True), partial=True)
    if kind == "insights":
        data = await _check_article(data, item_id)
    if kind == "solutions":
        data = await _check_solution(data, item_id)
    data["updated_at"] = _now()
    await db[spec["coll"]].update_one({"id": item_id}, {"$set": data})
    await log_activity(user, "website_item_updated", spec["coll"], item_id, existing.get("name") or existing.get("title"))
    return {"item": await db[spec["coll"]].find_one({"id": item_id}, {"_id": 0}), "publish": await publish(user)}


@router.post("/website/{kind}/order")
async def reorder(kind: str, body: Order, user: dict = Depends(get_current_user)):
    spec = _kind(kind)
    _need(user, "website.manage", "change")
    for i, rid in enumerate(body.ids[:500]):
        await db[spec["coll"]].update_one({"id": rid}, {"$set": {"order": i}})
    return {"ok": True, "publish": await publish(user)}


@router.delete("/website/{kind}/{item_id}")
async def delete_item(kind: str, item_id: str, user: dict = Depends(get_current_user)):
    spec = _kind(kind)
    _need(user, "website.delete", "delete from")
    existing = await db[spec["coll"]].find_one({"id": item_id})
    if not existing:
        raise HTTPException(status_code=404, detail=f"That {spec['label']} no longer exists")
    res = await hard_delete(spec["coll"], existing, user)
    return {**res, "publish": await publish(user)}


# ---------------------------------------------------------------- settings + publish
def _meta_token(v: str) -> str:
    """Search Console / Bing give a whole <meta> tag; keep just the code."""
    v = (v or "").strip()
    m = re.search(r'content\s*=\s*["\']([^"\']+)["\']', v)
    v = (m.group(1) if m else v).strip()
    if v and not re.match(r"^[A-Za-z0-9_\-]{8,120}$", v):
        raise HTTPException(status_code=400, detail="Paste the verification code (or the whole meta tag) from Search Console or Bing")
    return v


def _clean_seo(seo: dict) -> dict:
    out = {}
    for k in ("google", "bing"):
        if seo.get(k) is not None:
            out[k] = _meta_token(seo[k])
    if seo.get("ga4") is not None:
        g = seo["ga4"].strip().upper()
        if g and not re.match(r"^G-[A-Z0-9]{4,20}$", g):
            raise HTTPException(status_code=400, detail="The Google Analytics ID looks like G-XXXXXXXXXX")
        out["ga4"] = g
    if seo.get("pages") is not None:
        pages = {}
        for path, v in seo["pages"].items():
            if not re.match(r"^/[a-z0-9/._-]*$", path or ""):
                continue
            t, dsc = re.sub(r"\s+", " ", str((v or {}).get("title") or "")).strip(), re.sub(r"\s+", " ", str((v or {}).get("description") or "")).strip()
            if len(t) > 90 or len(dsc) > 220:
                raise HTTPException(status_code=400, detail=f"{path}: keep titles under 90 and descriptions under 220 characters")
            if t or dsc:
                pages[path] = {"title": t, "description": dsc}
        out["pages"] = pages
    return out



@router.put("/website-settings")
async def update_settings(body: SettingsIn, user: dict = Depends(get_current_user)):
    _need(user, "website.manage", "change")
    await _settings()
    d = body.model_dump(exclude_unset=True)
    upd = {}
    if "numbers" in d and d["numbers"] is not None:
        nums = [{"value": str(n["value"]).strip()[:20], "label": str(n["label"]).strip()[:60]} for n in d["numbers"] if str(n["value"]).strip() and str(n["label"]).strip()]
        if len(nums) > 4:
            raise HTTPException(status_code=400, detail="Up to four numbers")
        upd["numbers"] = nums
    if d.get("email") is not None:
        e = d["email"].strip()
        if e and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e):
            raise HTTPException(status_code=400, detail="Check the email address")
        upd["email"] = e
    for f in ("phone", "phone_display"):
        if d.get(f) is not None:
            upd[f] = re.sub(r"[^\d+()\s-]", "", d[f]).strip()[:30]
    if d.get("whatsapp") is not None:
        w = re.sub(r"\D", "", d["whatsapp"])
        if w and not 8 <= len(w) <= 15:
            raise HTTPException(status_code=400, detail="WhatsApp number: digits with country code, like 919876543210")
        upd["whatsapp"] = w
    if d.get("social") is not None:
        soc, seen = [], set()
        for r in d["social"]:
            k, v, label = r.get("platform") or "", str(r.get("url") or "").strip(), re.sub(r"\s+", " ", str(r.get("label") or "")).strip()
            if not v:
                continue
            if k not in SOCIAL_PLATFORMS:
                raise HTTPException(status_code=400, detail="Pick a platform for each social profile")
            name = label if k == "other" else SOCIAL_PLATFORMS[k]
            if k == "other" and not label:
                raise HTTPException(status_code=400, detail="Give the “Other” profile a name, like Clutch or Upwork")
            if len(v) > 300 or not re.match(r"^https://[^\s<>\"']+\.[^\s<>\"']+$", v):
                raise HTTPException(status_code=400, detail=f"{name} link must be a full web address starting with https://")
            if v.lower() in seen:
                continue
            seen.add(v.lower())
            soc.append({"platform": k, "url": v, "label": label[:30] if k == "other" else ""})
        if len(soc) > SOCIAL_MAX:
            raise HTTPException(status_code=400, detail=f"Up to {SOCIAL_MAX} social profiles")
        upd["social"] = soc
    if d.get("seo") is not None:
        upd.update({f"seo.{k}": v for k, v in _clean_seo(d["seo"]).items()})
    if d.get("pages") is not None:
        cur = (await _settings()).get("pages") or {}
        for k, mx in (("privacy", 30000), ("terms", 30000), ("llms", 50000), ("solutions_intro", 300)):
            if d["pages"].get(k) is not None:
                v = re.sub(r"\r\n?", "\n", d["pages"][k]).strip()
                if len(v) > mx:
                    raise HTTPException(status_code=400, detail=f"That text is too long (max {mx:,} characters)")
                if k == "solutions_intro":
                    v = re.sub(r"\s+", " ", v)
                upd[f"pages.{k}"] = v
                if k in ("privacy", "terms") and v != (cur.get(k) or ""):
                    upd[f"pages.{k}_updated"] = _now()[:10]
    drop = {}
    if d.get("photos") is not None:
        known = {p["key"] for p in site_photos({}, {})}
        for k, v in d["photos"].items():
            if k not in known:
                raise HTTPException(status_code=400, detail="That picture is no longer on the website. Reload the page.")
            image = (v.get("image") or "").strip()
            if not image:
                drop[f"photos.{k}"] = ""
                continue
            if not MEDIA_RE.match(image) or not (MEDIA_DIR / image.split("/", 1)[1]).is_file():
                raise HTTPException(status_code=400, detail="Upload the picture again")
            upd[f"photos.{k}"] = {"image": image, "alt": re.sub(r"\s+", " ", v.get("alt") or "").strip()[:160]}
    if d.get("chat") is not None:
        c = d["chat"]
        from routes_ai import PROVIDERS as AI_PROVIDERS
        for k, mx in (("name", 30), ("greeting", 300), ("instructions", 4000), ("model", 100)):
            if c.get(k) is not None:
                v = str(c[k]).strip()
                if len(v) > mx:
                    raise HTTPException(status_code=400, detail=f"The assistant's {k} is too long (max {mx} characters)")
                upd[f"chat.{k}"] = v
        if c.get("enabled") is not None:
            upd["chat.enabled"] = bool(c["enabled"])
        if c.get("provider") is not None:
            if c["provider"] and c["provider"] not in AI_PROVIDERS:
                raise HTTPException(status_code=400, detail="Unknown AI provider")
            upd["chat.provider"] = c["provider"]
        if c.get("daily_limit") is not None:
            upd["chat.daily_limit"] = max(0, min(5000, int(c["daily_limit"])))
    upd["updated_at"] = _now()
    await db.site_settings.update_one({"id": "website"}, {"$set": upd, **({"$unset": drop} if drop else {})})
    await log_activity(user, "website_settings_updated", "website", "website",
                       ", ".join(sorted({k.split(".")[0] for k in [*upd, *drop] if k != "updated_at"})) or "settings")
    s = await _settings()
    return {"settings": {k: v for k, v in s.items() if k != "publish"}, "publish": await publish(user)}


@router.post("/website-publish")
async def publish_now(user: dict = Depends(get_current_user)):
    _need(user, "website.manage", "publish")
    await _settings()
    state = await publish(user)
    await log_activity(user, "website_published", "website", "website", state.get("status"))
    return state
