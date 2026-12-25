"""v4.8 What a backup looks like on disk: one sealed file that only the backup password opens.

    DOTBAK1\\n | length | header (JSON) | sealed blocks of 1 MB …
              └ inside: a gzipped tar with about.json, secret.json, db/<collection>/<n>.bson, files/<root>/<path>, end.json

The server never keeps the backup password. When it's chosen, a key pair is made from it (scrypt, then X25519) and only the public half is
saved: enough to seal tonight's backup, useless for opening one. Every file has its own key (X25519 with a throwaway pair, HKDF-SHA256) and is
sealed with AES-256-GCM block by block, so nothing in it can be read, changed, reordered or cut off without that being noticed.

Everything here works on streams: a big database never has to fit in memory, and nothing is written in the clear.
Only `cryptography` and `pymongo` are needed, so restore_backup.py also runs on a new, empty server.
"""
import base64
import gzip
import hashlib
import io
import json
import os
import re
import secrets
import struct
import tarfile
import unicodedata
import zlib
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

MAGIC = b"DOTBAK1\n"
BLOCK = 1 << 20                 # 1 MB of content per sealed block
PART = 4 << 20                  # a collection is written in pieces of about 4 MB
COST = {"n": 2 ** 16, "r": 8, "p": 1}      # 64 MB and about a fifth of a second for one try
LEAST = 12                      # letters a self-chosen backup password needs

MADE = re.compile(r"[a-hjkmnp-z2-9]{16}")  # the kind the app makes: k7mp-x2rd-9hqt-w4fn


class WrongPassword(Exception):
    """This password doesn't open this backup."""


class Damaged(Exception):
    """The file was cut off or changed, or it isn't a backup."""


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


# ───────────────────────────── the password and its keys ─────────────────────────────
def tidy(password: str) -> str:
    """The same password however it's typed: "K7MP X2RD 9HQT W4FN" is k7mp-x2rd-9hqt-w4fn, and double spaces don't count."""
    s = unicodedata.normalize("NFKC", password or "").strip()
    plain = re.sub(r"[\s\-–—]+", "", s).lower()
    return plain if MADE.fullmatch(plain) else re.sub(r"\s+", " ", s)


def _private(password: str, salt: bytes, cost: Dict[str, int]) -> X25519PrivateKey:
    if not (2 ** 10 <= int(cost["n"]) <= 2 ** 20 and int(cost["r"]) <= 32 and int(cost["p"]) <= 16):
        raise Damaged("The file's settings aren't ones dotindot writes")
    raw = Scrypt(salt=salt, length=32, n=int(cost["n"]), r=int(cost["r"]), p=int(cost["p"])).derive(tidy(password).encode())
    return X25519PrivateKey.from_private_bytes(raw)


def _pub(k) -> bytes:
    return k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def new_lock(password: str) -> Dict[str, Any]:
    """What the server keeps for a new backup password: the public half, and how to make the other half from the password again."""
    salt = secrets.token_bytes(16)
    pub = _pub(_private(password, salt, COST))
    return {"public": b64(pub), "salt": b64(salt), "cost": dict(COST), "key_id": hashlib.sha256(pub).hexdigest()[:12]}


def _file_key(shared: bytes, once: bytes, pub: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=once + pub, info=b"dotindot backup 1").derive(shared)


# ───────────────────────────── sealing and opening ─────────────────────────────
def _nonce(n: int, last: bool) -> bytes:
    return struct.pack(">Q", n) + (b"\0\0\0\1" if last else b"\0\0\0\0")     # the key is new for every file, so counting up is safe


class Sealer(io.RawIOBase):
    """Write into it, and the sealed file comes out in `out`."""

    def __init__(self, out, lock: Dict[str, Any], made_at: str):
        pub = base64.b64decode(lock["public"])
        once = X25519PrivateKey.generate()
        self.key = _file_key(once.exchange(X25519PublicKey.from_public_bytes(pub)), _pub(once), pub)
        head = json.dumps({"v": 1, "made_at": made_at, "key_id": lock["key_id"], "public": lock["public"], "salt": lock["salt"], "cost": lock["cost"],
                           "once": b64(_pub(once))}, separators=(",", ":")).encode()
        self.out, self.aead, self.aad = out, AESGCM(self.key), hashlib.sha256(head).digest()
        self.n, self.buf = 0, bytearray()
        out.write(MAGIC + struct.pack(">I", len(head)) + head)

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self.buf += data
        while len(self.buf) > BLOCK:                      # the last block is only known when finish() is called
            self._block(bytes(self.buf[:BLOCK]), False)
            del self.buf[:BLOCK]
        return len(data)

    def _block(self, data: bytes, last: bool) -> None:
        sealed = self.aead.encrypt(_nonce(self.n, last), data, self.aad)
        self.out.write(struct.pack(">I", len(sealed)) + sealed)
        self.n += 1

    def finish(self) -> None:
        self._block(bytes(self.buf), True)
        self.buf.clear()


def read_head(f) -> Tuple[Dict[str, Any], bytes]:
    """The readable first lines of a backup file: when it was made and which password opens it."""
    if f.read(len(MAGIC)) != MAGIC:
        raise Damaged("This isn't a dotindot backup")
    size = struct.unpack(">I", (f.read(4) + b"\0\0\0\0")[:4])[0]
    if not 0 < size <= 4096:
        raise Damaged("The start of the file is damaged")
    raw = f.read(size)
    try:
        head = json.loads(raw)
        assert head["v"] == 1 and head["salt"] and head["once"] and head["public"]
    except Exception:
        raise Damaged("The start of the file is damaged")
    return head, hashlib.sha256(raw).digest()


class Opener(io.RawIOBase):
    """Read the content of a sealed file from it. Give the password, or the file's own key (right after making it)."""

    def __init__(self, f, password: Optional[str] = None, key: Optional[bytes] = None):
        self.f = f
        self.head, self.aad = read_head(f)
        if key is None:
            pub, once = base64.b64decode(self.head["public"]), base64.b64decode(self.head["once"])
            mine = _private(password or "", base64.b64decode(self.head["salt"]), self.head["cost"])
            if not secrets.compare_digest(_pub(mine), pub):
                raise WrongPassword("That isn't the password of this backup")
            key = _file_key(mine.exchange(X25519PublicKey.from_public_bytes(once)), once, pub)
        self.aead, self.n, self.left, self.done = AESGCM(key), 0, memoryview(b""), False

    def readable(self) -> bool:
        return True

    def _next(self) -> None:
        size = self.f.read(4)
        if len(size) < 4:
            raise Damaged("The file ends too early: a part of it is missing")
        n = struct.unpack(">I", size)[0]
        if not 16 <= n <= BLOCK + 16:
            raise Damaged("A part of the file is damaged")
        sealed = self.f.read(n)
        if len(sealed) < n:
            raise Damaged("The file ends too early: a part of it is missing")
        for last in (False, True):
            try:
                self.left = memoryview(self.aead.decrypt(_nonce(self.n, last), sealed, self.aad))
                break
            except InvalidTag:
                if last:
                    raise Damaged("A part of the file is damaged")
        self.n += 1
        if last:
            self.done = True
            if self.f.read(1):
                raise Damaged("There is something after the end of the backup")

    def readinto(self, b) -> int:
        while not self.left:
            if self.done:
                return 0
            self._next()
        n = min(len(b), len(self.left))
        b[:n], self.left = self.left[:n], self.left[n:]
        return n


# ───────────────────────────── making one ─────────────────────────────
def _add(tar: tarfile.TarFile, name: str, data: bytes, when: int = 0) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(data), when, 0o600
    tar.addfile(info, io.BytesIO(data))


def walk(root: str, skip: Tuple[str, ...] = ()) -> Iterator[Tuple[str, str]]:
    """Every saved file under a folder: (its path inside the folder, the real path). Links aren't followed."""
    root = os.path.abspath(root)
    away = {os.path.abspath(s) for s in skip}
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if os.path.abspath(os.path.join(folder, d)) not in away and not os.path.islink(os.path.join(folder, d)))
        for n in sorted(names):
            full = os.path.join(folder, n)
            if os.path.isfile(full) and not os.path.islink(full):
                yield os.path.relpath(full, root).replace(os.sep, "/"), full


def make(path: str, lock: Dict[str, Any], database, made_at: str, about: Dict[str, Any], secret: Dict[str, str],
         roots: Optional[Dict[str, str]] = None, skip: Tuple[str, ...] = (), leave_out: Tuple[str, ...] = ()) -> Dict[str, Any]:
    """Write everything into one sealed file. `database`: a pymongo database (this runs in a thread of its own).
    roots: folders with saved files, by name. skip: folders in them that stay out. leave_out: collections that stay out."""
    from bson.codec_options import CodecOptions
    from bson.raw_bson import RawBSONDocument
    raw = CodecOptions(document_class=RawBSONDocument)
    docs: Dict[str, int] = {}
    files: Dict[str, Dict[str, int]] = {}
    lost: List[str] = []
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
        sealed = Sealer(out, lock, made_at)
        with gzip.GzipFile(filename="", fileobj=sealed, mode="wb", compresslevel=6, mtime=0) as gz, \
                tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as tar:
            _add(tar, "about.json", json.dumps({**about, "made_at": made_at}, ensure_ascii=False, indent=1).encode())
            _add(tar, "secret.json", json.dumps(secret).encode())
            for name in sorted(n for n in database.list_collection_names() if not n.startswith("system.") and n not in leave_out):
                docs[name], part, buf = 0, 0, bytearray()
                for doc in database[name].with_options(codec_options=raw).find({}, batch_size=500):
                    buf += doc.raw
                    docs[name] += 1
                    if len(buf) >= PART:
                        _add(tar, f"db/{name}/{part:05d}.bson", bytes(buf))
                        part, buf = part + 1, bytearray()
                if buf or not part:
                    _add(tar, f"db/{name}/{part:05d}.bson", bytes(buf))
            for root, folder in (roots or {}).items():
                files[root] = {"count": 0, "bytes": 0}
                for rel, full in walk(folder, skip) if os.path.isdir(folder) else ():
                    try:
                        with open(full, "rb") as f:
                            data = f.read()
                        when = int(os.path.getmtime(full))
                    except OSError:            # deleted this very moment, or not ours to read
                        lost.append(f"{root}/{rel}")
                        continue
                    _add(tar, f"files/{root}/{rel}", data, when)
                    files[root]["count"] += 1
                    files[root]["bytes"] += len(data)
            _add(tar, "end.json", json.dumps({"docs": docs, "files": files, "lost": lost[:50]}).encode())
        sealed.finish()
        out.flush()
        os.fsync(out.fileno())
    return {"docs": docs, "files": files, "lost": lost, "key": sealed.key}


# ───────────────────────────── reading one ─────────────────────────────
def count_bson(data: bytes) -> int:
    n = at = 0
    while at < len(data):
        size = struct.unpack_from("<i", data, at)[0] if at + 4 <= len(data) else 0
        if size < 5 or at + size > len(data) or data[at + size - 1] != 0:
            raise Damaged("A record in the backup can't be read")
        at, n = at + size, n + 1
    return n


def safe_name(rel: str) -> bool:
    parts = rel.split("/")
    return bool(rel) and not rel.startswith("/") and "\\" not in rel and "\0" not in rel and all(p not in ("", ".", "..") for p in parts)


def read(f, password: Optional[str] = None, key: Optional[bytes] = None,
         on_records: Optional[Callable[[str, bytes, int], None]] = None, on_file: Optional[Callable[[str, str, bytes, float], None]] = None) -> Dict[str, Any]:
    """Go through a whole backup and check that all of it is there. on_records(collection, bson, how many) and on_file(root, path, data, mtime)
    get the content; without them nothing is kept. Returns what's inside."""
    opened = Opener(f, password, key)
    about, secret, end = {}, {}, None
    docs: Dict[str, int] = {}
    files: Dict[str, Dict[str, int]] = {}
    try:
        with gzip.GzipFile(fileobj=io.BufferedReader(opened, BLOCK), mode="rb") as gz, tarfile.open(fileobj=gz, mode="r|") as tar:
            for m in tar:
                if not m.isfile() or end is not None:
                    raise Damaged("There is something in the backup that doesn't belong there")
                data = tar.extractfile(m).read()
                kind, _, rest = m.name.partition("/")
                if m.name == "about.json":
                    about = json.loads(data)
                elif m.name == "secret.json":
                    secret = json.loads(data)
                elif m.name == "end.json":
                    end = json.loads(data)
                elif kind == "db" and rest.count("/") == 1:
                    name, n = rest.split("/")[0], count_bson(data)
                    docs[name] = docs.get(name, 0) + n
                    if on_records:
                        on_records(name, data, n)
                elif kind == "files" and "/" in rest and safe_name(rest):
                    root, _, rel = rest.partition("/")
                    c = files.setdefault(root, {"count": 0, "bytes": 0})
                    c["count"], c["bytes"] = c["count"] + 1, c["bytes"] + len(data)
                    if on_file:
                        on_file(root, rel, data, m.mtime)
                else:
                    raise Damaged("There is something in the backup that doesn't belong there")
            while gz.read(BLOCK):                     # the padding after the last file, so the end of the sealed file is checked too
                pass
        while opened.read(BLOCK):
            pass
    except Damaged:
        raise
    except (tarfile.TarError, zlib.error, EOFError, OSError, ValueError, KeyError, struct.error) as e:
        raise Damaged("The content of the backup can't be read") from e
    if end is None:
        raise Damaged("The end of the backup is missing")
    if docs != end["docs"] or {k: v for k, v in files.items() if v["count"]} != {k: v for k, v in end["files"].items() if v["count"]}:
        raise Damaged("Not everything that was saved is in the file")
    return {"made_at": opened.head["made_at"], "key_id": opened.head["key_id"], "about": about, "secret": secret, "docs": docs, "files": end["files"], "lost": end.get("lost") or []}


def made_password() -> str:
    """A strong one that's easy to write down: k7mp-x2rd-9hqt-w4fn (no letters that look alike)."""
    s = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(16))
    return "-".join(s[i:i + 4] for i in range(0, 16, 4))

