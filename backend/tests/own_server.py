"""A second copy of the app with a database of its own and a pretend Meta next to it, for tests that change company-wide settings (WhatsApp, ad leads, the AI).
Needs TEST_MONGO_URL; without it those tests are skipped."""
import base64
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent.parent
for _k, _v in {"MONGO_URL": "mongodb://127.0.0.1:1", "DB_NAME": "unused", "JWT_SECRET": "test-only", "CRED_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"7" * 32).decode()}.items():
    os.environ.setdefault(_k, _v)                                          # the app's own modules want these when they are imported
MONGO = os.environ.get("TEST_MONGO_URL", "")
PW = "Dotindot@2026"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class OwnServer:
    def __init__(self, name: str, before=None, **env):
        self.name, self.env, self.before = f"{name}_{uuid.uuid4().hex[:8]}", env, before      # before: runs in the new process just before the app starts
        self.port, self.meta_port = free_port(), free_port()
        self.api, self.stub = f"http://127.0.0.1:{self.port}/api", f"http://127.0.0.1:{self.meta_port}/stub"

    def start(self) -> "OwnServer":
        import pymongo
        import uvicorn
        from fastapi import FastAPI

        import pretend_llms
        import pretend_meta
        self.mongo = pymongo.MongoClient(MONGO)
        self.db = self.mongo[self.name]
        app = FastAPI()
        app.include_router(pretend_meta.pretend_ai_and_messages())
        app.include_router(pretend_meta.meta_stub(self.port, self.meta_port))
        pretend_llms.fresh()
        pretend_meta.fresh()
        app.include_router(pretend_llms.llm_stub())
        self.meta = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.meta_port, log_level="error"))
        threading.Thread(target=self.meta.run, daemon=True).start()
        from auth import hash_password
        self._hash = hash_password(PW)
        self.db.branches.insert_many([{"id": f"b-{x}", "name": x.title(), "city": x.title(), "status": "active"} for x in ("erode", "chennai")])
        self.person("boss", "super_admin")
        files = tempfile.mkdtemp(prefix="own-")
        self.log = open(os.path.join(files, "log.txt"), "w+")
        self.app_env = {**os.environ, "MONGO_URL": MONGO, "DB_NAME": self.name, "JWT_SECRET": "own-server", "CRED_ENCRYPTION_KEY": os.environ["CRED_ENCRYPTION_KEY"], "DOT_RIG": "1",
                        "WHATSAPP_API_BASE": f"{self.stub}/graph", "WA_PAUSE": "0.3", "UPLOAD_DIR": files, "BACKUP_DIR": files, "PUBLIC_BASE_URL": "https://dotindot.test", **pretend_llms.env(self.stub), **self.env}
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"], cwd=HERE, stdout=self.log, stderr=self.log, preexec_fn=self.before,
                                     env=self.app_env)
        for _ in range(240):
            try:
                if requests.get(f"{self.api}/", timeout=2).ok:
                    break
            except requests.RequestException:
                time.sleep(0.25)
            if self.proc.poll() is not None:
                raise RuntimeError("The app didn't start:\n" + self.said())
        else:
            raise RuntimeError("The app didn't answer in time:\n" + self.said())
        self.db.settings.update_one({"id": "security"}, {"$set": {"id": "security", "require_2fa_roles": []}}, upsert=True)
        return self

    def said(self) -> str:
        self.log.flush()
        self.log.seek(0)
        return self.log.read()[-4000:]

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.meta.should_exit = True
        self.mongo.drop_database(self.name)

    def person(self, name: str, role: str, **more) -> dict:
        u = {"id": f"u-{name}", "name": name.title(), "email": f"{name}@own.test", "password_hash": self._hash, "role": role, "is_active": True, "created_at": datetime.now(timezone.utc).isoformat(), **more}
        self.db.users.insert_one(dict(u))
        return u

    def login(self, name: str) -> dict:
        r = requests.post(f"{self.api}/auth/login", json={"email": f"{name}@own.test", "password": PW}, timeout=30)
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}

    def run(self, code: str) -> str:
        """A job of the app, run now, the way its scheduler would: `code` is Python with the app's modules at hand."""
        r = subprocess.run([sys.executable, "-c", "import asyncio\nasync def go():\n    " + code.replace("\n", "\n    ") + "\nasyncio.run(go())"], cwd=HERE, env=self.app_env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        return r.stdout.strip()

    # the pretend Meta
    def tell(self, **state):
        assert requests.post(f"{self.stub}/_meta", json=state, timeout=10).ok

    def seen(self, what: str):
        return requests.get(f"{self.stub}/_meta", timeout=10).json()[what]
