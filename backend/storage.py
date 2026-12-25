"""Receipt and file storage.

Files go to the hosted object store when EMERGENT_LLM_KEY is set and it answers; otherwise (v4.1) they're kept on
this server's disk under UPLOAD_DIR (default: backend/uploads, outside git). Paths look the same either way, and
reading checks the local copy first — so receipts keep working on a plain VPS.
"""
import os
import requests

STORAGE_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
STORAGE_URL = STORAGE_BASE.rstrip("/") + "/objstore/api/v1/storage"
APP_NAME = "dotindot-ops"
UPLOAD_DIR = os.environ.get("UPLOAD_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")

storage_key = None


def _remote_on() -> bool:
    return bool(os.environ.get("EMERGENT_LLM_KEY"))


def init_storage(force: bool = False):
    """Call once at startup. Session-scoped reusable storage key (only when the hosted store is configured)."""
    global storage_key
    if not _remote_on():
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        return None
    if storage_key and not force:
        return storage_key
    resp = requests.post(
        f"{STORAGE_URL}/init",
        json={"emergent_key": os.environ.get("EMERGENT_LLM_KEY")},
        timeout=30,
    )
    resp.raise_for_status()
    storage_key = resp.json()["storage_key"]
    return storage_key


def _local_path(path: str) -> str:
    clean = os.path.normpath(path).lstrip(os.sep)
    if clean.startswith("..") or os.path.isabs(clean):
        raise ValueError("bad path")
    full = os.path.join(UPLOAD_DIR, clean)
    if not os.path.abspath(full).startswith(os.path.abspath(UPLOAD_DIR) + os.sep):
        raise ValueError("bad path")
    return full


def _put_local(path: str, data: bytes) -> dict:
    full = _local_path(path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(data)
    return {"path": path, "size": len(data), "local": True}


def put_object(path: str, data: bytes, content_type: str) -> dict:
    if not _remote_on():
        return _put_local(path, data)
    try:
        key = init_storage()
        resp = requests.put(
            f"{STORAGE_URL}/objects/{path}",
            headers={"X-Storage-Key": key, "Content-Type": content_type},
            data=data,
            timeout=120,
        )
        if resp.status_code == 404:
            key = init_storage(force=True)
            resp = requests.put(
                f"{STORAGE_URL}/objects/{path}",
                headers={"X-Storage-Key": key, "Content-Type": content_type},
                data=data,
                timeout=120,
            )
        resp.raise_for_status()
        return resp.json()
    except Exception:   # hosted store down or unreachable: keep the file here instead of losing it
        return _put_local(path, data)


def get_object(path: str):
    try:
        full = _local_path(path)
        if os.path.isfile(full):
            with open(full, "rb") as f:
                return f.read(), "application/octet-stream"
    except ValueError:
        raise
    key = init_storage()
    if not key:
        raise FileNotFoundError(path)
    resp = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=60)
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")


def delete_object(path: str) -> None:
    """Take a file off this server's disk. (The hosted store has no way to do that; nothing points at the file any more.)"""
    try:
        os.unlink(_local_path(path))
    except (ValueError, OSError):
        pass
