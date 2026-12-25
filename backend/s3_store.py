"""v4.8 Online storage that speaks Amazon's S3 language: Cloudflare R2, Backblaze B2, Amazon S3 and most others.

Only what the nightly backup needs: put a file there, look at it, fetch it, list and delete. Requests are signed with AWS Signature Version 4,
and the file's SHA-256 is part of the signature, so the storage itself refuses a file that arrived damaged.
"""
import hashlib
import hmac
import html
import re
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional
from urllib.parse import quote, urlsplit

import httpx

from plain import plain_error

NOTHING = hashlib.sha256(b"").hexdigest()
PIECE = 1 << 18

PROVIDERS = {"r2": "Cloudflare R2", "b2": "Backblaze B2", "s3": "Amazon S3", "other": "Online storage"}
# where an address tells the region
REGIONS = ((r"r2\.cloudflarestorage\.com$", lambda m: "auto"),
           (r"(?:^|\.)s3[.-]([a-z0-9-]+)\.(?:backblazeb2|amazonaws|wasabisys|scw|idrivee2-\d+|ovh)\.", lambda m: m[1]),
           (r"(?:^|\.)([a-z0-9-]+)\.(?:digitaloceanspaces|your-objectstorage|linodeobjects|vultrobjects)\.com$", lambda m: m[1]))


class StoreError(Exception):
    """What went wrong, in words for the person who set it up."""


def tidy(provider: str, endpoint: str, region: str, bucket: str) -> Dict[str, str]:
    """The address, region and bucket out of what people copy: with or without https://, with the bucket behind it, or only a region (Amazon)."""
    e, region, bucket = (endpoint or "").strip(), (region or "").strip().lower(), (bucket or "").strip()
    if provider == "s3" and not e and region:
        e = f"https://s3.{region}.amazonaws.com"
    if not e:
        raise StoreError("Add the address (endpoint) your storage shows for the bucket" if provider != "s3" else "Choose the region of the bucket")
    u = urlsplit(e if "://" in e else "https://" + e)
    host = (u.hostname or "").lower()
    if not host or (u.scheme != "https" and host not in ("127.0.0.1", "localhost")):
        raise StoreError("The address should look like https://s3.eu-central-003.backblazeb2.com")
    tail = u.path.strip("/")
    if tail and not bucket:
        bucket = tail.split("/")[0]                                   # R2 shows the address with the bucket at the end
    if bucket and host.startswith(bucket.lower() + "."):
        host = host[len(bucket) + 1:]                                 # …and some show it in front
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,99}", bucket):
        raise StoreError("Add the bucket's name")
    for rx, get in REGIONS:
        m = re.search(rx, host)
        if m:
            region = get(m)
            break
    return {"endpoint": f"{u.scheme}://{host}" + (f":{u.port}" if u.port else ""), "region": region or "us-east-1", "bucket": bucket}


def _enc(s: str, safe: str = "-_.~") -> str:
    return quote(s, safe=safe)


def sign(method: str, host: str, path: str, query: Dict[str, str], body_hash: str, cfg: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, str]:
    """The headers that prove this request is ours (AWS Signature Version 4). path is already encoded."""
    now = now or datetime.now(timezone.utc)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    q = "&".join(f"{_enc(k)}={_enc(v)}" for k, v in sorted(query.items()))
    heads = {"host": host, "x-amz-content-sha256": body_hash, "x-amz-date": stamp}
    names = ";".join(sorted(heads))
    canon = "\n".join([method, path, q, "".join(f"{k}:{heads[k]}\n" for k in sorted(heads)), names, body_hash])
    scope = f"{day}/{cfg['region']}/s3/aws4_request"
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canon.encode()).hexdigest()])
    k = ("AWS4" + cfg["secret"]).encode()
    for part in (day, cfg["region"], "s3", "aws4_request"):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(k, text.encode(), hashlib.sha256).hexdigest()
    return {"x-amz-content-sha256": body_hash, "x-amz-date": stamp,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={cfg['key_id']}/{scope}, SignedHeaders={names}, Signature={sig}"}


def _why(r: httpx.Response, body: str, cfg: Dict[str, Any], doing: str) -> str:
    code = (re.search(r"<Code>([^<]+)</Code>", body) or [None, ""])[1]
    said = html.unescape((re.search(r"<Message>([^<]+)</Message>", body) or [None, ""])[1])[:200]
    region = (re.search(r"<Region>([^<]+)</Region>", body) or [None, ""])[1] or r.headers.get("x-amz-bucket-region", "")
    if code == "NoSuchBucket" or (r.status_code == 404 and doing != "read"):
        return f"There is no bucket called “{cfg['bucket']}” at this address"
    if code in ("InvalidAccessKeyId", "Unauthorized") or r.status_code == 401:
        return "The storage doesn't know this key ID"
    if code == "SignatureDoesNotMatch":
        return "The secret key doesn't belong to this key ID"
    if code in ("AuthorizationHeaderMalformed", "PermanentRedirect", "IllegalLocationConstraintException", "InvalidRegionName") or r.status_code in (301, 307):
        return f"The bucket is in another region{': ' + region if region else ''}"
    if code == "RequestTimeTooSkewed":
        return "The server's clock is wrong, so the storage refused the request"
    if code == "AccessDenied" or r.status_code == 403:
        return {"write": "This key may not write to the bucket", "read": "This key may not read from the bucket", "delete": "This key may not delete"}.get(doing, "This key may not do that")
    return f"The storage said no ({r.status_code}{' ' + code if code else ''}){': ' + said if said else ''}"


async def _ask(method: str, cfg: Dict[str, Any], key: str = "", query: Optional[Dict[str, str]] = None, content=None, size: int = 0,
               body_hash: str = NOTHING, doing: str = "write", timeout: float = 30.0) -> httpx.Response:
    from infra_checks import public_url
    if not await public_url(cfg["endpoint"]):
        raise StoreError("The address doesn't lead anywhere on the internet")
    host = urlsplit(cfg["endpoint"]).netloc
    path = f"/{_enc(cfg['bucket'])}" + (f"/{_enc(key, '/-_.~')}" if key else "")
    q = "&".join(f"{_enc(k)}={_enc(v)}" for k, v in sorted((query or {}).items()))
    heads = sign(method, host, path, query or {}, body_hash, cfg)
    if content is not None:
        heads["Content-Length"] = str(size)
        heads["Content-Type"] = "application/octet-stream"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=15.0)) as cx:
            r = await cx.request(method, cfg["endpoint"] + path + ("?" + q if q else ""), headers=heads, content=content)
    except (httpx.HTTPError, OSError) as e:
        raise StoreError(plain_error(e, "The storage"))
    if r.status_code >= 300:
        raise StoreError(_why(r, r.text[:4000] if method != "HEAD" else "", cfg, doing))
    return r


async def _pieces(path: str) -> AsyncIterator[bytes]:
    with open(path, "rb") as f:
        while piece := f.read(PIECE):
            yield piece


async def put_file(cfg: Dict[str, Any], key: str, path: str, size: int, sha256: str) -> None:
    """Send a file. The storage checks its SHA-256 before it says yes. A slow line gets time: at least a minute for every 10 MB."""
    await _ask("PUT", cfg, key, content=_pieces(path), size=size, body_hash=sha256, timeout=max(120.0, size / (10 << 20) * 60))


async def put_bytes(cfg: Dict[str, Any], key: str, data: bytes) -> None:
    await _ask("PUT", cfg, key, content=data, size=len(data), body_hash=hashlib.sha256(data).hexdigest())


async def fetch(cfg: Dict[str, Any], key: str, path: str) -> int:
    """Bring a file back into `path`. Returns its size."""
    from infra_checks import public_url
    if not await public_url(cfg["endpoint"]):
        raise StoreError("The address doesn't lead anywhere on the internet")
    where = f"/{_enc(cfg['bucket'])}/{_enc(key, '/-_.~')}"
    heads, n = sign("GET", urlsplit(cfg["endpoint"]).netloc, where, {}, NOTHING, cfg), 0
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0)) as cx, cx.stream("GET", cfg["endpoint"] + where, headers=heads) as r:
            if r.status_code == 404:
                raise StoreError("This backup isn't in the storage any more")
            if r.status_code >= 300:
                raise StoreError(_why(r, (await r.aread()).decode("utf-8", "replace")[:4000], cfg, "read"))
            with open(path, "wb") as f:
                async for piece in r.aiter_bytes(PIECE):
                    f.write(piece)
                    n += len(piece)
    except (httpx.HTTPError, OSError) as e:
        raise StoreError(plain_error(e, "The storage"))
    return n


async def names(cfg: Dict[str, Any], prefix: str) -> List[str]:
    out: List[str] = []
    more = ""
    for _ in range(20):
        r = await _ask("GET", cfg, query={"list-type": "2", "prefix": prefix, "max-keys": "1000", **({"continuation-token": more} if more else {})}, doing="read")
        out += [html.unescape(k) for k in re.findall(r"<Key>([^<]+)</Key>", r.text)]
        more = html.unescape((re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", r.text) or [None, ""])[1])
        if not more:
            break
    return out


async def delete(cfg: Dict[str, Any], key: str) -> None:
    await _ask("DELETE", cfg, key, doing="delete")


async def try_out(cfg: Dict[str, Any], prefix: str) -> Dict[str, bool]:
    """Can this key write? (It must.) Can it read and delete too? (Good to know: without them old backups stay there for ever.)"""
    key, can = f"{prefix}dotindot-test.txt", {"write": True, "read": True, "delete": True}
    await put_bytes(cfg, key, b"dotindot can write here. This file can be deleted.\n")
    try:
        await names(cfg, prefix)
    except StoreError:
        can["read"] = False
    try:
        await delete(cfg, key)
    except StoreError:
        can["delete"] = False
    return can
