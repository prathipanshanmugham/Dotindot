"""v4.6 Provider accounts for Domains & hosting: Hostinger, GoDaddy, Cloudflare and DigitalOcean.

Each `fetch_*` only reads (GET) and returns the account's domains, hosting plans, servers and other services in one shape:
  {kind, external_id, name, fields {…written on the item}, provider_info {…}, usage {…}, points [{at, cpu, ram, disk}], backup {…}, primary}
`primary` is False when the account only runs the domain's DNS (it's registered somewhere else).

Checked against the providers' own documentation in December 2026: Hostinger API 11.1 (90 calls a minute), GoDaddy Domains
v3 with a Personal Access Token (the older key + secret is being retired), Cloudflare v4, DigitalOcean v2.
"""
import asyncio
import os
import re
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from infra_checks import IST, RIG


def _base(env: str, real: str) -> str:
    return ((RIG and os.environ.get(env)) or real).rstrip("/")


HOSTINGER = _base("DOT_HOSTINGER_API", "https://developers.hostinger.com")
GODADDY = _base("DOT_GODADDY_API", "https://api.godaddy.com")
CLOUDFLARE = _base("DOT_CLOUDFLARE_API", "https://api.cloudflare.com/client/v4")
DIGITALOCEAN = _base("DOT_DIGITALOCEAN_API", "https://api.digitalocean.com")

PROVIDERS: Dict[str, Dict[str, Any]] = {
    "hostinger": {"label": "Hostinger", "gives": "Domains, web hosting and VPS with usage, backups, firewall and malware scan, plus every renewal date and price",
                  "token": "API token", "where": "hPanel → your profile → API → Generate token. A token that ends within a year is safest.", "url": "https://hpanel.hostinger.com/profile/api"},
    "godaddy": {"label": "GoDaddy", "gives": "Domains with expiry, auto-renew, lock and privacy", "token": "Personal Access Token",
                "where": "developer.godaddy.com → create a Personal Access Token with the scope domains.domain:read. The account needs at least one domain.", "url": "https://developer.godaddy.com/keys"},
    "cloudflare": {"label": "Cloudflare", "gives": "Domains whose DNS or registration is at Cloudflare", "token": "API token",
                   "where": "dash.cloudflare.com → My profile → API tokens → Create token, with Zone: Read and Registrar Domains: Read.", "url": "https://dash.cloudflare.com/profile/api-tokens"},
    "digitalocean": {"label": "DigitalOcean", "gives": "Droplets with their state, size, price and backups", "token": "Personal access token",
                     "where": "cloud.digitalocean.com → API → Generate new token, with read-only access.", "url": "https://cloud.digitalocean.com/account/api/tokens"},
}
TOKEN_RE = re.compile(r"^[\x21-\x7e]{16,400}$")


class ProviderError(Exception):
    pass


class Api:
    """GETs with a token, a call limit and errors people can act on."""

    def __init__(self, label: str, base: str, token: str, per_minute: int = 60):
        self.label, self.base, self.per_minute, self.calls = label, base, per_minute, deque()
        self.cx = httpx.AsyncClient(timeout=25, headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "dotindot-ops/1.0"})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.cx.aclose()

    async def _pace(self):
        while True:
            now = time.monotonic()
            while self.calls and now - self.calls[0] > 60:
                self.calls.popleft()
            if len(self.calls) < self.per_minute:
                self.calls.append(now)
                return
            await asyncio.sleep(61 - (now - self.calls[0]))

    async def get(self, path: str, params: Optional[dict] = None, ok404: bool = False, optional: bool = False) -> Any:
        """The JSON answer. ok404 / optional: None instead of an error when it isn't there / isn't allowed."""
        for turn in range(2):
            await self._pace()
            try:
                r = await self.cx.get(path if path.startswith("http") else self.base + path, params=params)
            except httpx.HTTPError:
                if turn == 0:
                    await asyncio.sleep(1)
                    continue
                if optional:
                    return None
                raise ProviderError(f"{self.label} can't be reached right now")
            if r.status_code == 429 and turn == 0:
                wait = r.headers.get("retry-after", "")
                await asyncio.sleep(min(65, int(wait) if wait.isdigit() else 20) if not RIG else 0.1)
                continue
            break
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise ProviderError(f"{self.label} sent an answer that couldn't be read")
        if optional or (ok404 and r.status_code == 404):
            return None
        if r.status_code == 401:
            raise ProviderError(f"{self.label} doesn't accept this token. It may be wrong, expired or deleted there.")
        if r.status_code == 403:
            raise ProviderError(f"This token isn't allowed to read that at {self.label}. Give it the permissions listed next to the token box.")
        if r.status_code == 429:
            raise ProviderError(f"{self.label} says there were too many calls. The next sync will try again.")
        raise ProviderError(f"{self.label} answered with an error ({r.status_code})")


def _iso(v: Any) -> Optional[str]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


def _day(v: Any) -> Optional[str]:
    """The India date of a moment."""
    s = _iso(v)
    return datetime.fromisoformat(s).astimezone(IST).date().isoformat() if s else None


def _months(n: Any, unit: str) -> int:
    n = int(n or 0)
    return {"year": 12 * n, "month": n}.get((unit or "").rstrip("s"), 0)


def _one(v: Any) -> dict:
    """Some answers wrap a single object in a list."""
    return (v[0] if v else {}) if isinstance(v, list) else (v or {})


def _keep(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


# ───────────────────────── Hostinger ─────────────────────────
async def fetch_hostinger(token: str) -> List[dict]:
    async with Api("Hostinger", HOSTINGER, token, 75) as api:
        subs = [x for x in await api.get("/api/billing/v1/subscriptions") or [] if x.get("status") in ("active", "in_trial", "not_renewing", "paused")]
        by_id = {x["id"]: x for x in subs}
        used: set = set()
        out: List[dict] = []

        def bill(sub: Optional[dict]) -> dict:
            if not sub:
                return {}
            used.add(sub["id"])
            return _keep({"auto_renew": bool(sub.get("is_auto_renewed")) and sub.get("status") != "not_renewing", "bills_on": _day(sub.get("next_billing_at")),
                          "cost": round((sub.get("renewal_price") or sub.get("total_price") or 0) / 100, 2) or None, "currency": sub.get("currency_code"),
                          "cycle_months": _months(sub.get("billing_period"), sub.get("billing_period_unit")) or None})

        # domains: the price sits in a subscription named after the ending (".CLOUD Domain"), billed some weeks before expiry
        for d in await api.get("/api/domains/v1/portfolio") or []:
            name = (d.get("domain") or "").lower()
            if not name or d.get("type") not in (None, "domain") or d.get("status") in ("deleted",):
                continue
            info = await api.get(f"/api/domains/v1/portfolio/{name}", ok404=True, optional=True) or {}
            exp = _iso(info.get("expires_at") or d.get("expires_at"))
            tld, best = name.split(".", 1)[-1], None
            if exp:
                end = datetime.fromisoformat(exp)
                for x in subs:
                    m = re.match(r"^\.([a-z0-9.\-]+)\s+domain", (x.get("name") or "").lower())
                    nxt = _iso(x.get("next_billing_at") or x.get("expires_at"))
                    if x["id"] in used or not m or m.group(1) != tld or not nxt:
                        continue
                    gap = (end - datetime.fromisoformat(nxt)).days
                    if -5 <= gap <= 75 and (best is None or gap < best[0]):
                        best = (gap, x)
            ver = _one(info.get("contact_verification"))
            pending = [_one(ver.get(k)) for k in ("email", "phone", "contact_name")]
            verify_by = min([_day(p.get("ends_at")) for p in pending if p.get("status") == "pending" and p.get("ends_at")] or [None], key=lambda v: v or "9999")
            ns = [str(v).lower() for v in (info.get("name_servers") or {}).values() if v] if isinstance(info.get("name_servers"), dict) else []
            out.append({"kind": "domain", "external_id": name, "name": name, "primary": True,
                        "fields": _keep({"renews_on": _day(exp), "registered_on": _day(info.get("registered_at") or d.get("created_at")), **bill(best[1] if best else None)}),
                        "provider_info": _keep({"status": info.get("status") or d.get("status"), "locked": info.get("is_locked"), "privacy": info.get("is_privacy_protected"),
                                                "ns": ns or None, "verify_by": verify_by})})

        # servers
        for v in await api.get("/api/vps/v1/virtual-machines") or []:
            if v.get("state") == "destroyed":
                continue
            vid, sub = v["id"], by_id.get(v.get("subscription_id"))
            met = await api.get(f"/api/vps/v2/virtual-machines/{vid}/metrics", {"period": "daily"}, optional=True) or {}
            month = await api.get(f"/api/vps/v2/virtual-machines/{vid}/metrics", {"period": "monthly"}, optional=True) or {}
            backs = (await api.get(f"/api/vps/v1/virtual-machines/{vid}/backups", optional=True) or {}).get("data") or []
            snap = await api.get(f"/api/vps/v1/virtual-machines/{vid}/snapshot", ok404=True, optional=True) or {}
            scan = await api.get(f"/api/vps/v1/virtual-machines/{vid}/monarx", ok404=True, optional=True) or {}
            disk_total = (v.get("disk") or 0) * 1048576
            points = []
            for p in met.get("points") or []:
                mem = p.get("memory") or {}
                points.append(_keep({"at": datetime.fromtimestamp(p["timestamp"], timezone.utc).isoformat(), "cpu": (p.get("cpu_usage") or {}).get("avg"),
                                     "ram": round(100 * mem["used_avg"] / mem["total"], 1) if mem.get("total") else None,
                                     "disk": round(100 * p["disk"]["used_avg"] / disk_total, 1) if disk_total and (p.get("disk") or {}).get("used_avg") else None}))
            last_raw = (met.get("points") or [{}])[-1]
            traffic = sum((p.get("bandwidth") or {}).get("total") or 0 for p in month.get("points") or [])
            tmpl = _one(v.get("template"))
            last_b = max((_iso(b.get("created_at")) or "" for b in backs), default="")
            out.append({"kind": "server", "external_id": str(vid), "name": v.get("hostname") or f"VPS {vid}", "primary": True,
                        "fields": _keep({"plan": v.get("plan"), "hostname": v.get("hostname"), "ip": next((a.get("address") for a in v.get("ipv4") or [] if isinstance(a, dict)), None),
                                         "ipv6": next((a.get("address") for a in v.get("ipv6") or [] if isinstance(a, dict)), None), "os": tmpl.get("name"), "cpus": v.get("cpus"),
                                         "ram_mb": v.get("memory"), "disk_mb": v.get("disk"), "traffic_mb": v.get("bandwidth"), "state": v.get("state"),
                                         "renews_on": _day((sub or {}).get("next_billing_at") or (sub or {}).get("expires_at")), **bill(sub)}),
                        "provider_info": _keep({"firewall": v.get("firewall_group_id") is not None, "snapshot_at": _iso(snap.get("created_at")),
                                                "malware": {"open": int(scan.get("malicious") or 0) + int(scan.get("compromised") or 0), "scanned_at": _iso(scan.get("scan_ended_at"))}
                                                if scan.get("scan_ended_at") else None}),
                        "usage": _keep({**{k: points[-1].get(k) for k in ("cpu", "ram", "disk")}, "uptime_s": last_raw.get("uptime"), "at": points[-1]["at"],
                                        "disk_used_mb": round(((last_raw.get("disk") or {}).get("used_avg") or 0) / 1048576) or None,
                                        "traffic_30d_mb": round(traffic / 1048576) if traffic else None}) if points else {},
                        "points": points,
                        "backup": _keep({"last_ok_at": last_b or None, "size_mb": round(max(backs, key=lambda b: b.get("created_at") or "").get("size", 0) / 1024) if backs else None,
                                         "every_hours": 168})})

        # web hosting plans and the sites on them
        orders = (await api.get("/api/hosting/v1/orders", {"per_page": 100}, optional=True) or {}).get("data") or []
        sites: List[dict] = []
        if orders:
            for page in range(1, 6):
                d = await api.get("/api/hosting/v1/websites", {"per_page": 100, "page": page}, optional=True) or {}
                sites += d.get("data") or []
                if len(sites) >= ((d.get("meta") or {}).get("total") or 0) or not d.get("data"):
                    break
        notices = (await api.get("/api/hosting/v1/service-notices", {"is_in_effect": "true", "per_page": 50}, optional=True) or {}).get("data") or [] if orders else []
        for o in orders:
            if o.get("status") in ("deleted", "deleting"):
                continue
            sub = by_id.get(o.get("subscription_id"))
            mine = [w for w in sites if w.get("order_id") == o["id"]]
            users = sorted({w["username"] for w in mine if w.get("username")})
            open_files, scanned, last_b, size = 0, None, "", None
            for un in users[:5]:
                m = await api.get(f"/api/hosting/v1/accounts/{un}/malware/overview", optional=True) or {}
                open_files += int(m.get("malicious_non_remediated") or 0) + int(m.get("compromised_non_remediated") or 0)
                scanned = max(filter(None, (scanned, _iso(m.get("last_scan_end")))), default=None)
                snaps = [b for b in await api.get(f"/api/hosting/v1/accounts/{un}/backups/snapshots", {"types": "files"}, optional=True) or [] if isinstance(b, dict)]
                if snaps:
                    b = max(snaps, key=lambda x: x.get("created_at") or "")
                    last_b, size = max(last_b, _iso(b.get("created_at")) or ""), round((b.get("size_bytes") or 0) / 1048576) or None
            main = next((w for w in mine if w.get("vhost_type") == "main"), mine[0] if mine else None)
            php = await api.get(f"/api/hosting/v1/accounts/{main['username']}/websites/{main['domain']}/php/details", optional=True) if main and main.get("username") else None
            plan = ((o.get("plan") or {}).get("name") or "").replace("hostinger_", "").replace("_", " ").title()
            out.append({"kind": "hosting", "external_id": str(o["id"]), "name": (sub or {}).get("name") or f"{plan or 'Web'} hosting", "primary": True,
                        "fields": _keep({"plan": plan or None, "php": (php or {}).get("php_version"), "sites": [w["domain"] for w in mine if w.get("domain")][:100],
                                         "renews_on": _day((sub or {}).get("next_billing_at") or (sub or {}).get("expires_at")), **bill(sub)}),
                        "provider_info": _keep({"status": o.get("status"), "malware": {"open": open_files, "scanned_at": scanned} if scanned else None,
                                                "notices": [" ".join(filter(None, ((n.get("type") or "").replace("_", " "), n.get("domain"), n.get("note")))) for n in notices if n.get("order_id") == o["id"]][:5] or None}),
                        "backup": _keep({"last_ok_at": last_b or None, "size_mb": size, "every_hours": 168})})

        # anything else that renews: business email, SSL, licences
        for x in subs:
            if x["id"] in used or re.match(r"^\.[a-z0-9.\-]+\s+domain", (x.get("name") or "").lower()):
                continue
            out.append({"kind": "other", "external_id": f"sub-{x['id']}", "name": x.get("name") or "Service", "primary": True,
                        "fields": _keep({"renews_on": _day(x.get("next_billing_at") or x.get("expires_at")), **bill(x)}), "provider_info": {"status": x.get("status")}})
        return out


# ───────────────────────── GoDaddy ─────────────────────────
async def fetch_godaddy(token: str) -> List[dict]:
    async with Api("GoDaddy", GODADDY, token, 50) as api:
        out, path = [], "/v3/domains/domain-names?pageSize=100"
        for _ in range(50):
            d = await api.get(path) or {}
            for x in d.get("items") or []:
                name, st = (x.get("domain") or "").lower(), str(x.get("status") or "").lower()
                if not name or st.startswith(("cancelled", "transferred", "deleted")):
                    continue
                out.append({"kind": "domain", "external_id": name, "name": name, "primary": True,
                            "fields": _keep({"renews_on": _day(x.get("expiresAt")), "registered_on": _day(x.get("createdAt")), "auto_renew": x.get("autoRenew"), "cycle_months": 12}),
                            "provider_info": _keep({"status": st or None, "locked": x.get("transferLock"), "privacy": x.get("privacy"),
                                                    "ns": [str(n).lower() for n in x.get("nameServers") or []] or None})})
            nxt = next((ln.get("href") for ln in d.get("links") or [] if ln.get("rel") == "next"), None)
            if not nxt:
                break
            if nxt.startswith("http") and not nxt.startswith(GODADDY + "/"):       # the token only ever goes to GoDaddy
                break
            path = nxt
        return out


# ───────────────────────── Cloudflare ─────────────────────────
async def fetch_cloudflare(token: str) -> List[dict]:
    async with Api("Cloudflare", CLOUDFLARE, token, 200) as api:
        zones: List[dict] = []
        for page in range(1, 41):
            d = await api.get("/zones", {"per_page": 50, "page": page}) or {}
            zones += d.get("result") or []
            if page >= ((d.get("result_info") or {}).get("total_pages") or 1):
                break
        regs: Dict[str, dict] = {}
        for acc in sorted({(z.get("account") or {}).get("id") for z in zones} - {None}):
            cursor = ""
            for _ in range(20):
                d = await api.get(f"/accounts/{acc}/registrar/registrations", {"cursor": cursor} if cursor else None, optional=True) or {}
                for r in d.get("result") or []:
                    if r.get("domain_name"):
                        regs[r["domain_name"].lower()] = r
                cursor = (d.get("result_info") or {}).get("cursor") or ""
                if not cursor or not d.get("result"):
                    break
        out = []
        for name in sorted({z["name"].lower() for z in zones if z.get("name")} | set(regs)):
            z, r = next((x for x in zones if (x.get("name") or "").lower() == name), {}), regs.get(name)
            info = _keep({"dns_host": "Cloudflare" if z else None, "zone": z.get("status"), "ns": [str(n).lower() for n in z.get("name_servers") or []] or None})
            fields: Dict[str, Any] = {}
            if r:
                fields = _keep({"renews_on": _day(r.get("expires_at")), "registered_on": _day(r.get("created_at")), "auto_renew": r.get("auto_renew"), "cycle_months": 12})
                info.update(_keep({"status": r.get("status"), "locked": r.get("locked"), "privacy": r.get("privacy_mode") not in (None, "off")}))
            out.append({"kind": "domain", "external_id": name, "name": name, "primary": bool(r), "fields": fields, "provider_info": info})
        return out


# ───────────────────────── DigitalOcean ─────────────────────────
async def fetch_digitalocean(token: str) -> List[dict]:
    async with Api("DigitalOcean", DIGITALOCEAN, token, 200) as api:
        drops: List[dict] = []
        for page in range(1, 21):
            d = await api.get("/v2/droplets", {"per_page": 100, "page": page}) or {}
            drops += d.get("droplets") or []
            if "next" not in ((d.get("links") or {}).get("pages") or {}):
                break
        out = []
        for v in drops:
            has = "backups" in (v.get("features") or [])
            backs = (await api.get(f"/v2/droplets/{v['id']}/backups", optional=True) or {}).get("backups") or [] if has else []
            last = max(backs, key=lambda b: b.get("created_at") or "", default=None)
            size, img = v.get("size") or {}, v.get("image") or {}
            nets = {f"v{n}": next((a.get("ip_address") for a in ((v.get("networks") or {}).get(f"v{n}") or []) if a.get("type") == "public"), None) for n in (4, 6)}
            out.append({"kind": "server", "external_id": str(v["id"]), "name": v.get("name") or f"Droplet {v['id']}", "primary": True,
                        "fields": _keep({"plan": size.get("slug") or v.get("size_slug"), "hostname": v.get("name"), "ip": nets["v4"], "ipv6": nets["v6"],
                                         "os": " ".join(filter(None, (img.get("distribution"), img.get("name")))) or None, "cpus": v.get("vcpus"), "ram_mb": v.get("memory"),
                                         "disk_mb": (v.get("disk") or 0) * 1024 or None, "location": (v.get("region") or {}).get("name"),
                                         "state": {"active": "running", "off": "off", "archive": "archive", "new": "creating"}.get(v.get("status"), v.get("status")),
                                         "cost": size.get("price_monthly"), "currency": "USD", "cycle_months": 1, "rolling": True}),
                        "provider_info": {}, "backup": _keep({"last_ok_at": _iso(last.get("created_at")) if last else None, "every_hours": 168 if has else None,
                                                              "size_mb": round((last.get("size_gigabytes") or 0) * 1024) or None if last else None})})
        return out


FETCH = {"hostinger": fetch_hostinger, "godaddy": fetch_godaddy, "cloudflare": fetch_cloudflare, "digitalocean": fetch_digitalocean}


async def test_token(provider: str, token: str) -> None:
    """One light read, to say straight away whether the token works. Raises ProviderError."""
    where = {"hostinger": ("Hostinger", HOSTINGER, "/api/billing/v1/subscriptions"), "godaddy": ("GoDaddy", GODADDY, "/v3/domains/domain-names?pageSize=1"),
             "cloudflare": ("Cloudflare", CLOUDFLARE, "/zones?per_page=5"), "digitalocean": ("DigitalOcean", DIGITALOCEAN, "/v2/droplets?per_page=1")}[provider]
    async with Api(where[0], where[1], token) as api:
        await api.get(where[2])

