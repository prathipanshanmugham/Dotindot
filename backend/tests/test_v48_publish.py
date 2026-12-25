"""v4.8 — Website → Publish: the site is built and swapped in, also when the program that started the app hides what becomes of its children (as on the live
server, where every publish built the site and then threw it away). A build that really fails leaves the site as it was and says why."""
import os
import shutil
import signal
import tempfile
from pathlib import Path

import pytest
import requests

from own_server import MONGO, OwnServer

pytestmark = pytest.mark.skipif(not MONGO or not shutil.which("node"), reason="needs a MongoDB of its own (TEST_MONGO_URL) and Node.js")


def _ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:400]}"
    return r.json()


def _deaf():
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)                          # passed on to the app


@pytest.mark.parametrize("before", [None, _deaf], ids=["usual", "exit codes get lost"])
def test_publish_puts_the_new_site_live(before):
    tmp = Path(tempfile.mkdtemp(prefix="site-"))
    s = OwnServer("site", before=before, WEBSITE_DIR=str(tmp / "dist"), WEBSITE_CONTENT_FILE=str(tmp / "content.json"), WEBSITE_MEDIA_DIR=str(tmp / "media")).start()
    try:
        h = s.login("boss")
        d = _ok(requests.post(f"{s.api}/website-publish", headers=h, timeout=120))
        assert d["status"] == "live" and not d["error"], (d, s.said())
        first = (tmp / "dist" / "index.html").read_text()
        r = _ok(requests.post(f"{s.api}/website/clients", headers=h, json={"name": "Kaveri Foods Limited", "industry": "Food", "visible": True}, timeout=120))
        assert r["publish"]["status"] == "live" and (tmp / "dist.prev" / "index.html").read_text() == first
        assert "Kaveri Foods Limited" in "".join(p.read_text(errors="ignore") for p in (tmp / "dist").rglob("*.html"))
        assert not (tmp / "dist.app").exists() and _ok(requests.get(f"{s.api}/website", headers=h))["publish"]["status"] == "live"
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)


def test_a_build_that_fails_leaves_the_site_alone():
    tmp = Path(tempfile.mkdtemp(prefix="site-"))
    fake = tmp / "node"
    fake.write_text("#!/bin/sh\necho \"no room on this disk\" >&2\nexit 1\n")
    fake.chmod(0o755)
    (tmp / "dist").mkdir()
    (tmp / "dist" / "index.html").write_text("the site as it was")
    s = OwnServer("site", NODE_BIN=str(fake), WEBSITE_DIR=str(tmp / "dist"), WEBSITE_CONTENT_FILE=str(tmp / "content.json"), WEBSITE_MEDIA_DIR=str(tmp / "media")).start()
    try:
        h = s.login("boss")
        d = _ok(requests.post(f"{s.api}/website-publish", headers=h, timeout=60))
        assert d["status"] == "error" and "no room on this disk" in d["error"]
        fake.write_text("#!/bin/sh\nexit 137\n")
        d = _ok(requests.post(f"{s.api}/website-publish", headers=h, timeout=60))
        assert d["status"] == "error" and "stopped with code 137" in d["error"]
        fake.write_text("#!/bin/sh\necho \"built 49 pages\"\n")
        d = _ok(requests.post(f"{s.api}/website-publish", headers=h, timeout=60))
        assert d["status"] == "error" and "index.html and sitemap.xml are missing now" in d["error"]
        assert (tmp / "dist" / "index.html").read_text() == "the site as it was"
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)
