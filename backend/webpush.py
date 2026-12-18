"""v4.1 Web Push — phone alerts for the installed app, with the `cryptography` package the server already has.

  • VAPID (RFC 8292): an ES256-signed JWT tells the browser's push service (Google, Apple, Mozilla, Microsoft) who sends.
  • Payload encryption (RFC 8291, "aes128gcm" content coding, RFC 8188): only the person's device can read the alert.

The keys are made once and kept in db.settings {id: "push_keys"} (private key encrypted with the app's secret key).
"""
import base64
import json
import os
import struct
import time
from typing import Tuple
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

RECORD_SIZE = 4096
MAX_PAYLOAD = 3000          # well under one 4096-byte record after encryption overhead

# Push services browsers use today. Only these get our POSTs, so a made-up "endpoint" can't point the server at
# something else (DOT_PUSH_ANY_HOST=1 lifts this for local testing only).
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
              "web.push.apple.com", "notify.windows.com", "push.api.chromium.org")


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    s = (s or "").strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def allowed_endpoint(endpoint: str) -> bool:
    try:
        u = urlparse(endpoint or "")
    except Exception:
        return False
    if os.environ.get("DOT_PUSH_ANY_HOST") == "1":
        return u.scheme in ("http", "https") and bool(u.netloc)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def new_vapid_keys() -> Tuple[str, str]:
    """(private key as PEM, public key as base64url uncompressed point — what the browser's subscribe() needs)."""
    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, b64u(pub)


def vapid_authorization(endpoint: str, private_pem: str, public_b64u: str, subject: str, now: float = None) -> str:
    u = urlparse(endpoint)
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    key = serialization.load_pem_private_key(private_pem.encode(), password=None)
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"vapid t={head}.{body}.{b64u(sig)}, k={public_b64u}"


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes = None, sender_key=None) -> bytes:
    """RFC 8291: one aes128gcm record (header: salt · record size · key id = our one-off public key)."""
    ua_public = b64u_dec(p256dh)
    auth_secret = b64u_dec(auth)
    if len(ua_public) != 65 or len(auth_secret) < 16:
        raise ValueError("This device's push keys aren't valid")
    sender_key = sender_key or ec.generate_private_key(ec.SECP256R1())
    as_public = sender_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = sender_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    cipher = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)   # 0x02 = last (and only) record, no padding
    return salt + struct.pack("!L", RECORD_SIZE) + bytes([len(as_public)]) + as_public + cipher


def decrypt(body: bytes, ua_private_key, auth: str) -> bytes:
    """The device's side — used by the tests to prove an alert can be read with the device's keys."""
    salt, idlen = body[:16], body[20]
    as_public = body[21:21 + idlen]
    cipher = body[21 + idlen:]
    ua_public = ua_private_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = ua_private_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _hkdf(b64u_dec(auth), shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, cipher, None)
    return plain.rstrip(b"\x00")[:-1]
