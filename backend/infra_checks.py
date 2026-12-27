"""v4.6 Outside checks for Domains & hosting (no database here):

  registry(domain)     expiry, registrar, transfer lock, DNSSEC, nameservers — from the registry itself (RDAP; WHOIS where
                       a country's registry has no RDAP)
  dns_records(domain)  nameservers, addresses, mail servers, SPF, DMARC, CAA — over DNS-over-HTTPS (Cloudflare, then Google)
  probe(url)           is the site up: one ordinary GET; how long it took, the status code, the SSL certificate
  deep_site(url)       http → https, security headers, version leaks, files that must never be public (.git, .env)

Safety: a check connects only to public addresses. The name is resolved once and the connection goes to that very
address, so a name can't point the server at itself or at anything on a private network. Only web ports are allowed.
Page contents are read for the check and never stored.
"""
import asyncio
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urljoin, urlsplit

import h11
import httpx
import idna
from cryptography import x509
from cryptography.x509.oid import ExtensionOID, NameOID

RIG = os.environ.get("DOT_RIG") == "1"            # the local test server only: names and services that live on this machine
RIG_HOSTS: Dict[str, Tuple[str, int]] = {}
if RIG:
    for pair in filter(None, os.environ.get("DOT_INFRA_HOSTS", "").split(",")):
        _n, _, _a = pair.partition("=")
        _ip, _, _p = _a.partition(":")
        RIG_HOSTS[_n.strip()] = (_ip.strip(), int(_p or 443))

RDAP_LIST = (RIG and os.environ.get("DOT_RDAP_LIST")) or "https://data.iana.org/rdap/dns.json"
DOH = [u for u in ((RIG and os.environ.get("DOT_DOH")) or "https://cloudflare-dns.com/dns-query,https://dns.google/resolve").split(",") if u]
AGENT = "dotindot-monitor/1.0 (+https://dotindot.in)"
WEB_PORTS = {80, 443, 8080, 8443}
TIMEOUT = 10.0
MAX_BODY = 32 * 1024

IST = timezone(timedelta(hours=5, minutes=30))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today_ist(now: Optional[datetime] = None) -> date:
    return (now or utc_now()).astimezone(IST).date()


# ───────────────────────── names ─────────────────────────
# Endings with two parts, so "shop.example.co.in" belongs to example.co.in. Short on purpose: India and the countries we work with.
TWO_PART = set("""co.in net.in org.in firm.in gen.in ind.in ac.in edu.in res.in gov.in nic.in co.uk org.uk me.uk ltd.uk ac.uk gov.uk com.au net.au
org.au co.nz org.nz com.sg edu.sg com.my net.my com.sa co.za com.br co.jp co.kr com.hk com.tw com.cn com.tr com.mx co.id com.ph com.pk com.bd
com.np com.lk co.ae net.ae org.ae com.qa com.kw com.bh com.om co.om co.th co.il com.eg co.ke com.ng com.gh co.tz co.ug com.vn uk.com in.net""".split())
# Addresses a platform hands out: there's nothing to renew at a registry.
PLATFORMS = ("hostingersite.com", "hstgr.cloud", "vercel.app", "netlify.app", "github.io", "pages.dev", "workers.dev", "web.app", "firebaseapp.com",
             "onrender.com", "herokuapp.com", "myshopify.com", "wixsite.com", "wordpress.com", "blogspot.com", "azurewebsites.net", "cloudfront.net",
             "amazonaws.com", "ondigitalocean.app", "fly.dev", "up.railway.app", "lovable.app", "emergent.host")
HOST_RE = re.compile(r"^(?=.{4,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")


def clean_host(raw: str) -> str:
    """'https://www.KonguTextiles.in/contact' → 'www.kongutextiles.in'. Raises ValueError with a plain reason."""
    s = (raw or "").strip().lower()
    if "://" in s:
        s = urlsplit(s).netloc
    s = s.split("/")[0].split("@")[-1].split(":")[0].strip(".")
    if not s:
        raise ValueError("Type the domain, like kongutextiles.in")
    try:
        s = idna.encode(s, uts46=True).decode() if not s.isascii() else s
    except idna.IDNAError:
        raise ValueError("That isn't a valid domain name")
    try:
        ipaddress.ip_address(s)
        raise ValueError("Type a name like kongutextiles.in, not an IP address")
    except ValueError as e:
        if "IP address" in str(e):
            raise
    if not HOST_RE.match(s) or s.rsplit(".", 1)[-1].isdigit():
        raise ValueError("That doesn't look like a domain name. Try something like kongutextiles.in")
    return s


def registrable(host: str) -> str:
    """The part you renew: 'internal.dotindot.in' → 'dotindot.in'."""
    parts = host.split(".")
    n = 3 if ".".join(parts[-2:]) in TWO_PART else 2
    return ".".join(parts[-n:]) if len(parts) >= n else host


def on_platform(host: str) -> bool:
    return any(host == p or host.endswith("." + p) for p in PLATFORMS)


def clean_url(raw: str, host: str = "") -> str:
    """The address to watch: https unless they typed http; only web ports; no logins in the address."""
    s = (raw or "").strip() or (f"https://{host}/" if host else "")
    if not s:
        raise ValueError("Type the website's address")
    if "://" not in s:
        s = "https://" + s
    u = urlsplit(s)
    if u.scheme not in ("http", "https"):
        raise ValueError("The address must start with https://")
    if u.username or u.password:
        raise ValueError("Leave logins out of the address")
    try:
        port = u.port
    except ValueError:
        raise ValueError("That port isn't valid")
    h = clean_host(u.hostname or "")
    if port and port not in WEB_PORTS and not RIG:
        raise ValueError("Only web ports (80, 443, 8080, 8443) can be checked")
    path = re.sub(r"\s", "%20", u.path or "/")[:300]
    query = f"?{u.query[:300]}" if u.query else ""
    return f"{u.scheme}://{h}{f':{port}' if port else ''}{path}{query}"


# ───────────────────────── connecting, to public addresses only ─────────────────────────
class Blocked(Exception):
    """The name points somewhere a check must not go."""


_NAT = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")]


def is_public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address):
        if a.ipv4_mapped:
            a = a.ipv4_mapped
        elif any(a in n for n in _NAT):
            return False
    return a.is_global and not a.is_multicast and not a.is_reserved and not a.is_unspecified


async def resolve(host: str, port: int) -> Tuple[str, int]:
    """One public address for this name (IPv4 first). The caller connects to exactly this address."""
    if RIG:
        for name in (f"{host}:{port}", host, f"*.{host.rsplit('.', 1)[-1]}:{port}", f"*.{host.rsplit('.', 1)[-1]}"):
            if name in RIG_HOSTS:
                return RIG_HOSTS[name]
    if port not in WEB_PORTS:
        raise Blocked("Only web ports are checked")
    infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), TIMEOUT)
    ips = list(dict.fromkeys(i[4][0] for i in infos))
    good = [i for i in ips if is_public(i)]
    if not good:
        raise Blocked("The name points to a private address")
    good.sort(key=lambda i: ":" in i)
    return good[0], port


async def public_url(url: str) -> bool:
    """Is this https address on the public internet? (webhooks)"""
    u = urlsplit(url)
    if RIG and u.hostname in ("127.0.0.1", "localhost"):
        return True
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        return False
    try:
        await resolve(u.hostname, u.port or 443)
        return True
    except (Blocked, OSError, asyncio.TimeoutError):
        return False


_CTX: Dict[bool, ssl.SSLContext] = {}


def _ctx(verify: bool) -> ssl.SSLContext:
    if verify not in _CTX:
        c = ssl.create_default_context()
        if RIG and os.environ.get("DOT_INFRA_CA") and os.path.exists(os.environ["DOT_INFRA_CA"]):
            c.load_verify_locations(os.environ["DOT_INFRA_CA"])
        if not verify:
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
        c.set_alpn_protocols(["http/1.1"])
        _CTX[verify] = c
    return _CTX[verify]


def _cert_info(der: Optional[bytes]) -> Dict[str, Any]:
    if not der:
        return {}
    c = x509.load_der_x509_certificate(der)
    issuer = next((a.value for a in c.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)), "") or \
        next((a.value for a in c.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)), "")
    try:
        names = c.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = []
    return {"issuer": str(issuer)[:80], "from": c.not_valid_before_utc.isoformat(), "expires_at": c.not_valid_after_utc.isoformat(), "names": names[:20]}


CHAIN = "Part of the certificate chain is missing on the server"
_CERT_WORDS = {10: "The certificate has expired", 9: "The certificate isn't valid yet", 18: "The certificate is self-signed, so browsers don't trust it",
               19: "The certificate is self-signed, so browsers don't trust it", 20: CHAIN, 21: CHAIN, 23: "The certificate has been revoked", 62: "The certificate is for a different name"}


def explain(e: BaseException) -> str:
    """What went wrong, in words anyone can act on."""
    if isinstance(e, Blocked):
        return str(e)
    if isinstance(e, ssl.SSLCertVerificationError):
        return _CERT_WORDS.get(e.verify_code, "Browsers don't trust the certificate")
    if isinstance(e, ssl.SSLError):
        return "The secure connection failed (SSL handshake)"
    if isinstance(e, socket.gaierror):
        return "The name doesn't lead anywhere (no DNS record)"
    if isinstance(e, (asyncio.TimeoutError, TimeoutError)):
        return f"No answer within {int(TIMEOUT)} seconds"
    if isinstance(e, ConnectionRefusedError):
        return "The server refused the connection"
    if isinstance(e, (ConnectionResetError, asyncio.IncompleteReadError)):
        return "The server closed the connection"
    if isinstance(e, h11.RemoteProtocolError):
        return "The server's answer wasn't valid"
    if isinstance(e, OSError):
        return "The server can't be reached"
    return "The check failed"


async def _get(url: str, verify: bool = True, max_body: int = MAX_BODY) -> Dict[str, Any]:
    """One GET, no redirects followed: {status, headers, body, ms, cert, tls}."""
    u = urlsplit(url)
    host, tls = u.hostname or "", u.scheme == "https"
    port = u.port or (443 if tls else 80)
    ip, real = await resolve(host, port)
    t0 = time.perf_counter()
    reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, real, ssl=_ctx(verify) if tls else None, server_hostname=host if tls else None), TIMEOUT)
    try:
        cert, version = {}, None
        if tls:
            so = writer.get_extra_info("ssl_object")
            cert, version = _cert_info(so.getpeercert(binary_form=True)), so.version()
        target = quote((u.path or "/") + (f"?{u.query}" if u.query else ""), safe="/?%:@!$&'()*+,;=~-._[]")
        netloc = host if port in (80, 443) else f"{host}:{port}"
        conn = h11.Connection(our_role=h11.CLIENT, max_incomplete_event_size=128 * 1024)
        writer.write(conn.send(h11.Request(method="GET", target=target, headers=[("Host", netloc), ("User-Agent", AGENT), ("Accept", "text/html,*/*;q=0.8"),
                                                                                 ("Accept-Encoding", "identity"), ("Connection", "close")])))
        writer.write(conn.send(h11.EndOfMessage()))
        await writer.drain()
        status, headers, body, ms = 0, [], b"", 0
        deadline = time.perf_counter() + TIMEOUT
        while True:
            ev = conn.next_event()
            if ev is h11.NEED_DATA:
                chunk = await asyncio.wait_for(reader.read(16384), max(0.1, deadline - time.perf_counter()))
                conn.receive_data(chunk)
                if not chunk and status == 0 and conn.their_state is not h11.IDLE:
                    raise ConnectionResetError()
                continue
            if isinstance(ev, h11.Response):
                status, headers = ev.status_code, [(k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in ev.headers]
                ms = int((time.perf_counter() - t0) * 1000)
                if max_body == 0:
                    break
            elif isinstance(ev, h11.Data):
                body += bytes(ev.data)
                if len(body) >= max_body:
                    break
            elif isinstance(ev, (h11.EndOfMessage, h11.ConnectionClosed)) or ev is h11.PAUSED:
                break
        return {"status": status, "headers": headers, "body": body[:max_body], "ms": ms, "cert": cert, "tls": version, "ip": ip}
    finally:
        writer.close()


def hdr(headers: List[tuple], name: str) -> str:
    return "; ".join(v for k, v in headers if k == name)


UP_CODES = (401, 403, 405, 429)           # answering, but wants a login, or doesn't like robots


def is_up(status: int) -> bool:
    return 200 <= status < 400 or status in UP_CODES


async def probe(url: str, keyword: str = "") -> Dict[str, Any]:
    """Is the site up? Follows up to 5 redirects (each hop is checked the same way)."""
    out: Dict[str, Any] = {"ok": False, "status": 0, "ms": None, "error": "", "final_url": url, "cert": {}, "cert_ok": None, "cert_error": "", "tls": None, "hops": 0}
    here, total, last = url, 0, None
    try:
        for hop in range(6):
            tls = here.startswith("https:")
            try:
                last = await _get(here)
                if tls and hop == 0:
                    out.update(cert=last["cert"], cert_ok=True, tls=last["tls"])
            except ssl.SSLCertVerificationError as e:
                last = await _get(here, verify=False)      # up, but with a browser warning
                if hop == 0:
                    out.update(cert=last["cert"], cert_ok=False, cert_error=explain(e), tls=last["tls"])
            total += last["ms"]
            out["hops"], out["final_url"] = hop, here
            where = hdr(last["headers"], "location")
            if last["status"] in (301, 302, 303, 307, 308) and where:
                here = urljoin(here, where)
                if urlsplit(here).scheme not in ("http", "https"):
                    break
                continue
            break
        else:
            out["error"] = "Too many redirects"
        out.update(status=last["status"], ms=total)
        if not out["error"]:
            if not is_up(last["status"]):
                out["error"] = {404: "The page isn't found (404)", 410: "The page is gone (410)", 500: "The site has an error (500)",
                                502: "The app behind the web server isn't answering (502)", 503: "The site is unavailable (503)",
                                504: "The app behind the web server is too slow (504)"}.get(last["status"], f"The site answers with an error ({last['status']})")
            elif keyword and keyword.lower() not in last["body"].decode("utf-8", "replace").lower():
                out["error"] = f"The page opens but “{keyword[:40]}” isn't on it"
        out["ok"] = not out["error"]
    except Exception as e:  # noqa: BLE001 — every failure is an answer
        out["error"] = explain(e)
    out["headers"] = last["headers"] if last else []
    return out


async def deep_site(url: str, files: bool = True) -> Dict[str, Any]:
    """The slower look, once a day: is http sent to https, which protections are on, does it leak versions or (files) private files."""
    u = urlsplit(url)
    host = u.netloc
    out: Dict[str, Any] = {"at": utc_now().isoformat(), "https_redirect": None, "headers": {}, "server": "", "leaks": "", "exposed": []}
    main = await probe(url)
    h = main.get("headers") or []
    if main["status"]:
        csp = hdr(h, "content-security-policy")
        out["headers"] = {"hsts": bool(hdr(h, "strict-transport-security")), "csp": bool(csp), "frame": bool(hdr(h, "x-frame-options")) or "frame-ancestors" in csp,
                          "nosniff": "nosniff" in hdr(h, "x-content-type-options").lower(), "referrer": bool(hdr(h, "referrer-policy"))}
        server, powered = hdr(h, "server")[:60], hdr(h, "x-powered-by")[:60]
        out["server"] = server
        out["leaks"] = ", ".join(x for x in (server, powered) if re.search(r"/\d", x))[:120]
    if u.scheme == "https":
        try:
            r = await _get(f"http://{u.hostname}/", max_body=0)
            out["https_redirect"] = r["status"] in (301, 302, 307, 308) and hdr(r["headers"], "location").lower().startswith("https://")
        except Exception:  # noqa: BLE001 — nothing on port 80 is fine: visitors can't land on plain http
            out["https_redirect"] = None
        for path, sign in () if not files else (("/.git/HEAD", lambda b, ct: b.startswith(b"ref: refs/")),
                           ("/.env", lambda b, ct: "html" not in ct and bool(re.search(rb"(?m)^[A-Z][A-Z0-9_]{2,}\s*=\s*\S", b)))):
            try:
                r = await _get(f"https://{host}{path}", verify=False, max_body=2048)
                if r["status"] == 200 and sign(r["body"], hdr(r["headers"], "content-type").lower()):
                    out["exposed"].append(path)
            except Exception:  # noqa: BLE001
                pass
        if files:
            out["files_at"] = out["at"]
    return out


# ───────────────────────── DNS ─────────────────────────
def _txt(v: str) -> str:
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', v)
    return "".join(parts) if parts else v.strip('"')


async def _doh(cx: httpx.AsyncClient, name: str, rtype: str) -> Dict[str, Any]:
    last: Optional[Exception] = None
    for base in DOH:
        try:
            r = await cx.get(base, params={"name": name, "type": rtype}, headers={"accept": "application/dns-json"})
            r.raise_for_status()
            d = r.json()
            if d.get("Status") not in (0, 3):                    # 0 = answered, 3 = no such name; anything else is no answer
                raise RuntimeError(f"DNS status {d.get('Status')}")
            want = {"A": 1, "NS": 2, "CNAME": 5, "MX": 15, "TXT": 16, "AAAA": 28, "DS": 43, "CAA": 257}[rtype]
            return {"status": d.get("Status"), "data": [str(a.get("data", "")).strip() for a in d.get("Answer") or [] if a.get("type") == want]}
        except Exception as e:  # noqa: BLE001 — try the next resolver
            last = e
    raise last or RuntimeError("no resolver")


async def dns_records(host: str) -> Dict[str, Any]:
    """What the world sees for this name. `error` is set when nothing could be looked up."""
    apex = registrable(host) if not on_platform(host) else host
    out: Dict[str, Any] = {"at": utc_now().isoformat(), "ns": [], "a": [], "aaaa": [], "cname": "", "mx": [], "spf": [], "dmarc": "", "caa": [], "ds": False, "error": ""}
    try:
        async with httpx.AsyncClient(timeout=8) as cx:
            ns, a, aaaa, cname, mx, txt, dmarc, caa, ds = await asyncio.gather(
                _doh(cx, apex, "NS"), _doh(cx, host, "A"), _doh(cx, host, "AAAA"), _doh(cx, host, "CNAME"), _doh(cx, apex, "MX"), _doh(cx, apex, "TXT"),
                _doh(cx, f"_dmarc.{apex}", "TXT"), _doh(cx, apex, "CAA"), _doh(cx, apex, "DS"))
    except Exception:  # noqa: BLE001
        return {**out, "error": "DNS couldn't be looked up just now"}
    clean = lambda v: v.rstrip(".").lower()                                           # noqa: E731
    out.update(ns=sorted({clean(x) for x in ns["data"]}), a=sorted(set(a["data"])), aaaa=sorted(set(aaaa["data"])),
               cname=clean(cname["data"][0]) if cname["data"] else "",
               mx=[clean(x.split(" ", 1)[-1]) for x in sorted(mx["data"], key=lambda x: int(x.split(" ")[0]) if x.split(" ")[0].isdigit() else 0) if clean(x.split(" ", 1)[-1])],
               spf=[t for t in (_txt(x) for x in txt["data"]) if t.lower().startswith("v=spf1")][:3],
               dmarc=next((t for t in (_txt(x) for x in dmarc["data"]) if t.lower().startswith("v=dmarc1")), "")[:300],
               caa=[x[:80] for x in caa["data"]][:6], ds=bool(ds["data"]))
    if ns["status"] == 3 and not out["a"]:
        out["error"] = "This name isn't in DNS"
    return out


def spf_state(spf: List[str]) -> Tuple[str, str]:
    if not spf:
        return "fail", "No SPF record, so anyone can send mail that looks like it's from this domain"
    if len(spf) > 1:
        return "fail", "There are two SPF records; mail servers then ignore both"
    s = spf[0].lower().split()
    if "+all" in s or "all" in s:
        return "fail", "The SPF record lets every server send as this domain (+all)"
    if "?all" in s:
        return "warn", "The SPF record is neutral (?all), so it doesn't stop anyone"
    return "pass", "Only the listed servers may send mail as this domain"


def dmarc_state(d: str) -> Tuple[str, str]:
    if not d:
        return "fail", "No DMARC record, so fake mail from this domain isn't rejected"
    m = re.search(r"\bp\s*=\s*(\w+)", d.lower())
    p = m.group(1) if m else ""
    if p in ("quarantine", "reject"):
        return "pass", f"Fake mail is {'rejected' if p == 'reject' else 'sent to spam'} (p={p})"
    return "warn", "DMARC only watches (p=none). Fake mail still gets through"


# ───────────────────────── the registry: when does it expire ─────────────────────────
_boot: Dict[str, Any] = {"at": 0.0, "map": {}}


async def _rdap_base(cx: httpx.AsyncClient, tld: str) -> Optional[str]:
    if not _boot["map"] or time.monotonic() - _boot["at"] > 86400:
        r = await cx.get(RDAP_LIST)
        r.raise_for_status()
        _boot["map"] = {t.lower(): urls[0] for tlds, urls in r.json().get("services") or [] for t in tlds if urls}
        _boot["at"] = time.monotonic()
    return _boot["map"].get(tld)


def _vcard_name(ent: dict) -> str:
    for row in (ent.get("vcardArray") or [None, []])[1] or []:
        if row and row[0] == "fn" and len(row) > 3:
            return str(row[3])
    return str(ent.get("handle") or "")


def _iso(v: Any) -> Optional[str]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            from dateutil import parser
            d = parser.parse(str(v))
        except (ValueError, OverflowError):
            return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


REGISTRARS = (("godaddy", "GoDaddy"), ("hostinger", "Hostinger"), ("namecheap", "Namecheap"), ("cloudflare", "Cloudflare"), ("bigrock", "BigRock"), ("squarespace", "Squarespace"),
              ("google", "Google Domains"), ("tucows", "Tucows"), ("publicdomainregistry", "PublicDomainRegistry"), ("amazon", "Amazon Route 53"), ("zoho", "Zoho"), ("name.com", "Name.com"),
              ("ionos", "IONOS"), ("porkbun", "Porkbun"), ("gandi", "Gandi"), ("dynadot", "Dynadot"), ("aerotek", "AEROTEK"), ("network solutions", "Network Solutions"))


def registrar_name(raw: str) -> str:
    """'GoDaddy.com, LLC' → 'GoDaddy', 'Acme Names Pvt. Ltd.' → 'Acme Names'."""
    name = (raw or "").strip()
    nice = next((n for key, n in REGISTRARS if key in name.lower()), "")
    if nice:
        return nice
    for _ in range(3):
        name = re.sub(r"[,\s]+(llc|inc|ltd|limited|pvt|private|gmbh|uab|b\.?v|s\.?a)\.?$", "", name, flags=re.I).strip()
    return name[:60]


def parse_rdap(d: dict) -> Dict[str, Any]:
    ev = {str(e.get("eventAction", "")).lower(): e.get("eventDate") for e in d.get("events") or []}
    status = [re.sub(r"[\s_-]+", " ", str(s).lower()).strip() for s in d.get("status") or []]
    reg = next((e for e in d.get("entities") or [] if "registrar" in (e.get("roles") or [])), {})
    sec = d.get("secureDNS") or {}
    return {"found": True, "source": "registry", "registrar": registrar_name(_vcard_name(reg)), "registered_at": _iso(ev.get("registration")),
            "expires_at": _iso(ev.get("expiration")), "changed_at": _iso(ev.get("last changed")), "status": status[:12],
            "locked": any("transfer prohibited" in s for s in status) if status else None,
            "dnssec": bool(sec.get("delegationSigned")) if "delegationSigned" in sec else None,
            "ns": sorted({str(n.get("ldhName", "")).rstrip(".").lower() for n in d.get("nameservers") or [] if n.get("ldhName")})}


async def _whois_ask(server: str, q: str) -> str:
    reader, writer = await asyncio.wait_for(asyncio.open_connection(server, 43), TIMEOUT)
    try:
        writer.write(f"{q}\r\n".encode())
        await writer.drain()
        return (await asyncio.wait_for(reader.read(65536), TIMEOUT)).decode("utf-8", "replace")
    finally:
        writer.close()


def parse_whois(text: str) -> Dict[str, Any]:
    def first(*labels):
        for lab in labels:
            m = re.search(rf"(?im)^\s*{lab}\s*[:.]+\s*(.+?)\s*$", text)
            if m:
                return m.group(1)
        return None
    exp = _iso(first(r"registry expiry date", r"registrar registration expiration date", r"expiry date", r"expiration date", r"expires on", r"expires", r"expire", r"paid-till"))
    reg = first("registrar", "registrar name", "sponsoring registrar")
    if not exp and not reg:
        return {"found": False}
    status = [re.sub(r"\s*https?://\S+", "", s).strip().lower() for s in re.findall(r"(?im)^\s*(?:domain )?status\s*:\s*(.+)$", text)]
    return {"found": True, "source": "whois", "registrar": registrar_name(reg or ""), "registered_at": _iso(first(r"creation date", r"created on", r"created", r"registered on")),
            "expires_at": exp, "changed_at": None, "status": status[:12], "locked": any("transferprohibited" in s.replace(" ", "") for s in status) if status else None,
            "dnssec": None, "ns": sorted({n.rstrip(".").lower() for n in re.findall(r"(?im)^\s*(?:name server|nserver|nameserver)s?\s*:\s*(\S+)", text)})}


async def registry(domain: str) -> Dict[str, Any]:
    """What the registry says about a domain. {found: False} when it isn't registered; `error` when nobody answered."""
    at = utc_now().isoformat()
    tld = domain.rsplit(".", 1)[-1]
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True, headers={"accept": "application/rdap+json, application/json", "user-agent": AGENT}) as cx:
            base = await _rdap_base(cx, tld)
            if base:
                r = await cx.get(f"{base.rstrip('/')}/domain/{domain}")
                if r.status_code == 404:
                    return {"found": False, "source": "registry", "at": at}
                if r.status_code == 200:
                    return {**parse_rdap(r.json()), "at": at}
    except Exception:  # noqa: BLE001 — fall through to WHOIS
        pass
    if RIG:
        return {"error": "The registry didn't answer", "at": at}
    try:
        m = re.search(r"(?im)^whois:\s*(\S+)", await _whois_ask("whois.iana.org", tld))
        if m and HOST_RE.match(m.group(1).lower()):
            return {**parse_whois(await _whois_ask(m.group(1), domain)), "at": at}
    except Exception:  # noqa: BLE001
        pass
    return {"error": "The registry didn't answer", "at": at}


# ───────────────────────── support end dates ─────────────────────────
OS_END = {("ubuntu", "18.04"): "2023-05-31", ("ubuntu", "20.04"): "2025-05-31", ("ubuntu", "22.04"): "2027-04-30", ("ubuntu", "24.04"): "2029-04-30",
          ("ubuntu", "25.04"): "2026-01-15", ("ubuntu", "25.10"): "2026-07-15", ("ubuntu", "26.04"): "2031-04-30", ("debian", "10"): "2024-06-30",
          ("debian", "11"): "2026-08-31", ("debian", "12"): "2028-06-30", ("debian", "13"): "2030-06-30", ("almalinux", "8"): "2029-05-31",
          ("almalinux", "9"): "2032-05-31", ("almalinux", "10"): "2035-05-31", ("rocky", "8"): "2029-05-31", ("rocky", "9"): "2032-05-31",
          ("rocky", "10"): "2035-05-31", ("centos", "7"): "2024-06-30", ("centos", "8"): "2021-12-31", ("centos", "9"): "2027-05-31"}
PHP_END = {"5.6": "2018-12-31", "7.0": "2019-01-10", "7.1": "2019-12-01", "7.2": "2020-11-30", "7.3": "2021-12-06", "7.4": "2022-11-28", "8.0": "2023-11-26",
           "8.1": "2025-12-31", "8.2": "2026-12-31", "8.3": "2027-12-31", "8.4": "2028-12-31", "8.5": "2029-12-31"}


def os_end(os_id: str, version: str, name: str = "") -> Optional[str]:
    """The day the maker stops fixing this system — from its id and version, or read out of a name like 'Ubuntu 24.04 with n8n'."""
    if not os_id and name:
        m = re.search(r"(ubuntu|debian|almalinux|rocky|centos)\D{0,12}(\d+(?:\.\d+)?)", name.lower())
        if m:
            os_id, version = m.group(1), m.group(2)
    v = str(version or "")
    return OS_END.get((os_id, v)) or OS_END.get((os_id, v.split(".")[0]))


def php_end(version: str) -> Optional[str]:
    return PHP_END.get(".".join(str(version or "").split(".")[:2]))


def loads(raw: bytes, limit: int = 64 * 1024) -> dict:
    """A small JSON object from the server agent, or ValueError."""
    if len(raw) > limit:
        raise ValueError("too big")
    d = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(d, dict):
        raise ValueError("not an object")
    return d


async def online() -> bool:
    """Can this server reach the internet at all? Asked before calling sites down, so our own network trouble isn't blamed on them."""
    if RIG:
        return True

    async def knock(ip: str) -> bool:
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, 443), 4)
            w.close()
            return True
        except (OSError, asyncio.TimeoutError):
            return False
    return any(await asyncio.gather(*(knock(ip) for ip in ("1.1.1.1", "8.8.8.8", "9.9.9.9"))))
