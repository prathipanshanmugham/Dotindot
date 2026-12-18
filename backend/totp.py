"""Time-based one-time codes (RFC 6238 — what Google Authenticator, Microsoft Authenticator, Authy and 1Password show)."""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from typing import Optional
from urllib.parse import quote

STEP = 30
DIGITS = 6


def new_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, step: int) -> str:
    h = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS).zfill(DIGITS)


def now_step(t: float = None) -> int:
    return int((t if t is not None else time.time()) // STEP)


def verify(secret: str, code: str, last_step: Optional[int] = None, t: float = None) -> Optional[int]:
    """The time step the code belongs to (one step either side allowed for clock drift), or None.
    A step at or before `last_step` is refused, so a code can't be used twice."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    base = now_step(t)
    for step in (base, base - 1, base + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str, issuer: str = "dotindot") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


def new_backup_codes(n: int = 10) -> list:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return ["".join(secrets.choice(alphabet) for _ in range(4)) + "-" + "".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(n)]


def hash_code(code: str) -> str:
    return hashlib.sha256(("".join(ch for ch in code.lower() if ch.isalnum())).encode()).hexdigest()
