"""v4.8 Our app at Meta (Facebook, Instagram, WhatsApp): one place for its keys and one address Meta sends its news to.

The app's ID and secret are typed in once (WhatsApp → Set up, or Ad leads → Set up), encrypted at rest and never shown again. With them this app
  • tells Meta by itself where WhatsApp messages and new ad leads should go (listen), so nobody has to copy addresses around in Meta's pages, and
  • can tell that what arrives really comes from Meta: it is signed with the secret (signed). Everything else is turned away (routes_meta).
"""
import hashlib
import hmac
import json
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any, List, Optional

from auth import decrypt_secret, encrypt_secret
from database import db
from messaging import WHATSAPP_API

log = logging.getLogger(__name__)
GRAPH = WHATSAPP_API                                  # https://graph.facebook.com, or the pretend one of the tests
NEWS_PATH = "/api/intake/meta"


class MetaError(Exception):
    """What Meta answered, in words a person can act on. code is Meta's own number."""

    def __init__(self, text: str, code: int = 0, status: int = 0):
        super().__init__(text)
        self.text, self.code, self.status = text, code, status


# Meta's number → what to do about it
PLAIN = {
    190: "The access token has expired or was removed. Make a new permanent one (a System User token) and save it.",
    10: "Meta doesn't allow this token to do that yet. Give the token the right permission and make it again.",
    200: "Meta doesn't allow this token to do that yet. Give the token the right permission and make it again.",
    100: "",                                                                    # "invalid parameter": Meta's own words say which
    4: "Meta asks us to slow down. It works again in a while.",
    80007: "Meta asks us to slow down. It works again in a while.",
    130429: "Too many messages at once. Try again in a minute.",
    131026: "This number can't get WhatsApp messages. It may not be on WhatsApp, or its app is too old.",
    131030: "Meta's test number only writes to numbers you added in Meta's API setup. Add this one there, or use your own number.",
    131047: "More than 24 hours have passed since they last wrote, so WhatsApp takes only approved templates now.",
    131048: "WhatsApp limits this number for now, because people marked its messages as spam.",
    131049: "WhatsApp held this message back, to keep people from getting too many.",
    131050: "This person doesn't want marketing messages from this number.",
    131056: "Too many messages to this person in a short time. Try again in a few minutes.",
    131062: "This person can't be reached without their phone number.",
    132001: "WhatsApp doesn't know this template in this language. Check its name and language.",
    133010: "This number isn't registered with WhatsApp's Cloud API yet. Do that in Meta's API setup.",
}


def in_words(error: Any, status: int = 0) -> MetaError:
    e = error if isinstance(error, dict) else {}
    code = int(e.get("code") or 0)
    own = " ".join(str(e.get("error_user_msg") or (e.get("error_data") or {}).get("details") or e.get("message") or e.get("title") or "").split())[:240]
    own = re.sub(r"EA[A-Za-z0-9]{20,}", "…", own)                              # a token never ends up in a message or a log
    text = PLAIN.get(code) or (f"Meta said: {own}" if own else f"Meta answered with an error ({status or code})")
    return MetaError(text, code, status)


async def graph(method: str, path: str, token: str, version: str = "", timeout: float = 20, **how) -> dict:
    """One call to Meta. how: params=, json=, data=. Raises MetaError."""
    import httpx
    v = version or await api_version()
    try:
        async with httpx.AsyncClient(timeout=timeout) as cx:
            r = await cx.request(method, f"{GRAPH}/{v}/{path.lstrip('/')}", headers={"Authorization": f"Bearer {token}"}, **how)
    except httpx.HTTPError as e:
        raise MetaError(f"Meta couldn't be reached ({type(e).__name__}). Try again.")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 300 or (isinstance(data, dict) and data.get("error")):
        raise in_words(data.get("error") if isinstance(data, dict) else None, r.status_code)
    return data if isinstance(data, dict) else {"data": data}


async def pages_of(path: str, token: str, most: int = 1000, **params) -> List[dict]:
    """All rows of a list that Meta hands out in pages."""
    out, after = [], ""
    while len(out) < most:
        d = await graph("GET", path, token, params={"limit": 100, **params, **({"after": after} if after else {})})
        rows = d.get("data") or []
        out += rows
        after = (((d.get("paging") or {}).get("cursors") or {}).get("after") or "") if (d.get("paging") or {}).get("next") else ""
        if not after or not rows:
            break
    return out[:most]


async def api_version() -> str:
    from messaging import get_settings
    v = (await get_settings())["whatsapp"].get("api_version") or ""
    return v if re.fullmatch(r"v\d{1,2}\.\d", v) else "v25.0"


# ------------------------------------------------------------------ our app's own keys
async def our_app() -> dict:
    """{app_id, secret_enc, secret_hint, verify, listening{object: {...}}, verified_at, last_news_at}. The word Meta has to say at the door (verify) is made here."""
    d = await db.settings.find_one({"id": "meta_app"}, {"_id": 0}) or {}
    if not d.get("verify"):
        await db.settings.update_one({"id": "meta_app", "verify": {"$exists": False}}, {"$set": {"id": "meta_app", "verify": secrets.token_urlsafe(24)}}, upsert=not d)
        d = await db.settings.find_one({"id": "meta_app"}, {"_id": 0}) or {}
    return d


async def news_address() -> str:
    from routes_reminders import public_base
    return f"{await public_base()}{NEWS_PATH}"


async def public_app() -> dict:
    """For the set-up pages: never the secret itself."""
    a = await our_app()
    return {"app_id": a.get("app_id") or "", "secret_set": bool(a.get("secret_enc")), "secret_hint": a.get("secret_hint") or "", "address": await news_address(), "verify": a.get("verify") or "",
            "listening": a.get("listening") or {}, "verified_at": a.get("verified_at"), "last_news_at": a.get("last_news_at") or {}}


async def save_app(app_id: Optional[str], secret: Optional[str]) -> dict:
    sets: dict = {}
    if app_id is not None:
        app_id = app_id.strip()
        if app_id and not re.fullmatch(r"\d{8,25}", app_id):
            raise ValueError("The App ID is the long number at the top of your app's page at Meta (digits only)")
        sets["app_id"] = app_id
    if secret is not None:
        secret = secret.strip()
        if secret and not re.fullmatch(r"[0-9a-fA-F]{32}", secret):
            raise ValueError("The App secret has 32 letters and digits. You find it under App settings → Basic → App secret → Show")
        sets |= {"secret_enc": encrypt_secret(secret) if secret else "", "secret_hint": f"…{secret[-4:]}" if secret else ""}
    if sets:
        await our_app()
        await db.settings.update_one({"id": "meta_app"}, {"$set": sets})
    return await public_app()


async def signed(raw: bytes, header: str) -> bool:
    """Did Meta send this? It signs every message with our app's secret."""
    a = await our_app()
    if not a.get("secret_enc") or not (header or "").startswith("sha256="):
        return False
    want = hmac.new(decrypt_secret(a["secret_enc"]).encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:].strip().lower())


async def listen(obj: str, fields: List[str], replace: bool = False) -> dict:
    """Ask Meta to send this kind of news (whatsapp_business_account, page) to our address. Meta knocks at the address first (routes_meta answers).
    An app at Meta has one address per kind: is another one in there, the person decides (replace)."""
    a = await our_app()
    if not a.get("app_id") or not a.get("secret_enc"):
        raise MetaError("Save the App ID and the App secret first")
    address = await news_address()
    if not address.startswith("https://") and "127.0.0.1" not in GRAPH:
        raise MetaError("Meta only sends to a public https address. Open the app at its real address and try again.")
    token = f"{a['app_id']}|{decrypt_secret(a['secret_enc'])}"
    now = await graph("GET", f"{a['app_id']}/subscriptions", token)
    there = next((x for x in now.get("data") or [] if x.get("object") == obj and x.get("active") is not False), None)
    if there and there.get("callback_url") and there["callback_url"] != address and not replace:
        raise Elsewhere(there["callback_url"])
    have = {f.get("name") for f in (there or {}).get("fields") or [] if isinstance(f, dict)} if there and there.get("callback_url") == address else set()
    await graph("POST", f"{a['app_id']}/subscriptions", token, data={"object": obj, "callback_url": address, "verify_token": a["verify"],
                                                                    "fields": ",".join(sorted(have | set(fields))), "include_values": "true"})
    row = {"address": address, "fields": sorted(have | set(fields)), "at": datetime.now(timezone.utc).isoformat()}
    await db.settings.update_one({"id": "meta_app"}, {"$set": {f"listening.{obj}": row}})
    return row


class Elsewhere(MetaError):
    """This app at Meta already sends its news to another address (another tool uses it)."""

    def __init__(self, address: str):
        host = re.sub(r"^https?://", "", address).split("/")[0][:100]
        super().__init__(f"This app at Meta sends its news to {host} now. Another tool may be using it.", code=-1)
        self.address = host


async def heard_from(obj: str) -> None:
    await db.settings.update_one({"id": "meta_app"}, {"$set": {f"last_news_at.{obj}": datetime.now(timezone.utc).isoformat()}})


def loads(raw: bytes) -> dict:
    """What Meta sent, without the hidden characters the database can't keep."""
    d = json.loads(raw.decode("utf-8", "replace").replace("\\u0000", ""))
    return d if isinstance(d, dict) else {}
