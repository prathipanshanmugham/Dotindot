"""v4.9 — the website shows what we have built. The projects ("Our work") are edited in the app: the ones that come with the site arrive once and stay the way
the team leaves them, each gets a page of its own, and every number and link on the site follows the list."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
import requests

from own_server import HERE, MONGO, OwnServer

REPO = HERE.parent
WEBSITE = REPO / "website"
SHIPPED = json.loads((WEBSITE / "src" / "projects.json").read_text())
ARTICLES = json.loads((WEBSITE / "src" / "insights.json").read_text())
NODE = shutil.which("node")
own = pytest.mark.skipif(not MONGO or not NODE, reason="needs a MongoDB of its own (TEST_MONGO_URL) and Node.js")
node = pytest.mark.skipif(not NODE, reason="needs Node.js")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")


def _ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:400]}"
    return r.json()


def _words(f: Path) -> str:
    """What a visitor reads on a page."""
    t = f.read_text()
    t = re.sub(r"<(script|style|svg)[\s\S]*?</\1>", " ", t[t.index("<main"):t.index("</main>")])
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t))


def _dead_links(root: Path) -> set:
    dead = set()
    for f in root.rglob("*.html"):
        for to in re.findall(r'(?:href|src)="(/[^"#?]*)', f.read_text()):
            if not to.startswith(("/app", "/api", "/media", "//")) and not (root / to.lstrip("/") / ("index.html" if to.endswith("/") else "")).is_file():
                dead.add((str(f.relative_to(root)), to))
    return dead


def _paths(tmp: Path) -> dict:
    return {"WEBSITE_DIR": str(tmp / "dist"), "WEBSITE_CONTENT_FILE": str(tmp / "content.json"), "WEBSITE_MEDIA_DIR": str(tmp / "media")}


def _next_deploy(s: OwnServer, tmp: Path):
    """What the app does when it starts again after an update."""
    r = subprocess.run([sys.executable, "-c", "import asyncio, routes_website; asyncio.run(routes_website.sync_on_startup())"], cwd=HERE, capture_output=True, text=True, timeout=180,
                       env={**os.environ, "MONGO_URL": MONGO, "DB_NAME": s.name, "JWT_SECRET": "own-server", **_paths(tmp)})
    assert r.returncode == 0 and "skipped" not in r.stdout, r.stdout + r.stderr


@own
def test_projects_arrive_once_and_stay_as_the_team_leaves_them():
    import pymongo
    tmp = Path(tempfile.mkdtemp(prefix="work-"))
    s = OwnServer("work", **_paths(tmp))
    db, then = pymongo.MongoClient(MONGO)[s.name], "2026-11-10T02:58:06+00:00"
    # the app as it was before: the editor in use, one article never touched, one the team rewrote, the others deleted, no projects
    db.site_settings.insert_one({"id": "website", "created_at": then, "updated_at": then, "email": "team@own.test", "phone": "+919876543210", "phone_display": "+919876543210", "whatsapp": "919876543210", "numbers": [],
                                 "social": [], "seeded_articles": True, "seeded_article_slugs": [a["slug"] for a in ARTICLES]})
    row = {"date": "2026-11-10", "image": "", "seo_title": "", "seo_description": "", "visible": True, "order": 0, "created_at": then, "created_by": "website"}
    db.site_insights.insert_many([{**row, "id": "a1", "slug": ARTICLES[0]["slug"], "title": ARTICLES[0]["title"], "summary": "As it was", "body": "As it was.", "updated_at": then},
                                  {**row, "id": "a2", "slug": ARTICLES[1]["slug"], "title": "Our own title", "summary": "Ours", "body": "Our own words.", "updated_at": "2026-12-01T09:00:00+00:00"}])
    s.start()
    try:
        for _ in range(120):                                               # the first start puts the new site live by itself
            if (db.site_settings.find_one({"id": "website"}).get("publish") or {}).get("status"):
                break
            time.sleep(0.5)
        assert db.site_settings.find_one({"id": "website"})["publish"]["status"] == "live", s.said()
        dist = tmp / "dist"
        assert [r["slug"] for r in db.site_cases.find({}).sort("order", 1)] == [p["slug"] for p in SHIPPED]
        for p in SHIPPED:
            assert (dist / "our-work" / p["slug"] / "index.html").is_file() == bool(p.get("scope") or p.get("pictures")), p["slug"]
        home = _words(dist / "index.html")
        assert "Our experience" in home and "+91 98765 43210" in (dist / "index.html").read_text() and not _dead_links(dist)
        # articles: the untouched one follows our text, the rewritten one is theirs, deleted ones don't come back
        assert {r["slug"]: r["body"] for r in db.site_insights.find({})} == {ARTICLES[0]["slug"]: ARTICLES[0]["body"], ARTICLES[1]["slug"]: "Our own words."}

        h = s.login("boss")
        rows = {r["slug"]: r for r in _ok(requests.get(f"{s.api}/website", headers=h))["cases"]}
        assert rows["sensoper"]["site_pictures"][0].startswith("/assets/work/") and rows["umbrella-fashion-company"]["site_pictures"] == []
        put = lambda slug, **body: _ok(requests.put(f"{s.api}/website/cases/{rows[slug]['id']}", headers=h, json=body, timeout=120))  # noqa: E731
        put("sellandiamman-traders", title="ERP for a trading company", client="Sellandiamman Traders, Erode")
        put("sensoper", visible=False)
        _ok(requests.delete(f"{s.api}/website/cases/{rows['dotindot-platform']['id']}", headers=h, timeout=120))
        db.site_cases.update_one({"slug": "sellandiamman-estates"}, {"$set": {"summary": "An older text of ours"}})      # never touched by the team
        _next_deploy(s, tmp)
        after = {r["slug"]: r for r in db.site_cases.find({})}
        assert "dotindot-platform" not in after and after["sensoper"]["visible"] is False and len(after) == len(SHIPPED) - 1
        assert after["sellandiamman-traders"]["title"] == "ERP for a trading company"                                     # the address stays when the name changes
        assert after["sellandiamman-estates"]["summary"] == next(p["summary"] for p in SHIPPED if p["slug"] == "sellandiamman-estates")
        # nothing on the site speaks of, or leads to, what isn't shown any more
        assert not (dist / "our-work" / "sensoper").exists() and not (dist / "our-work" / "dotindot-platform").exists() and not _dead_links(dist)
        assert "See the Sensoper project" not in _words(dist / "why-dotindot" / "index.html") and "/our-work/sensoper/" not in (dist / "sitemap.xml").read_text()
        assert "Six business systems and five online stores delivered." in _words(dist / "why-dotindot" / "index.html")
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)


@own
def test_a_project_added_in_the_app_gets_its_page():
    tmp = Path(tempfile.mkdtemp(prefix="work-"))
    s = OwnServer("work", **_paths(tmp)).start()
    try:
        h, dist = s.login("boss"), tmp / "dist"
        add = lambda **body: requests.post(f"{s.api}/website/cases", headers=h, json=body, timeout=120)  # noqa: E731
        d = _ok(add(client="Kaveri Foods", title="Online store and packaging", industry="Food", summary="They sold by phone only.", lead="Orders arrive by themselves.", scope="Online store with <UPI> payments\n- Packaging for six products\n\n",
                    services=["ecommerce-management", "branding-design", "ecommerce-management"], url="kaverifoods.example"))
        p = d["item"]
        assert p["slug"] == "kaveri-foods" and p["services"] == ["ecommerce-management", "branding-design"] and p["url"] == "https://kaverifoods.example" and d["publish"]["status"] == "live"
        page = _words(dist / "our-work" / "kaveri-foods" / "index.html")
        for said in ("Online store and packaging", "They sold by phone only.", "Orders arrive by themselves.", "Online store with &lt;UPI&gt; payments", "Packaging for six products", "E-commerce Management", "Branding &amp; Design"):
            assert said in page, said
        assert "- Packaging" not in page and "/our-work/kaveri-foods/" in (dist / "sitemap.xml").read_text() and "Kaveri Foods" in _words(dist / "index.html")
        assert "Kaveri Foods" in _words(dist / "services" / "branding-design" / "index.html")                              # and under the services it used
        # a second one for the same client has an address of its own; without anything to show there's a line, no page
        q = _ok(add(client="Kaveri Foods", title="Annual report film"))["item"]
        assert q["slug"] == "kaveri-foods-2" and not (dist / "our-work" / "kaveri-foods-2").exists() and "Annual report film" in _words(dist / "our-work" / "index.html")
        # a client we may not name is described: in the list, not among the names on the home page
        _ok(add(client="A food company in Erode", title="Website", scope="A website"))
        wall = re.search(r'<ul class="logos"[\s\S]*?</ul>', (dist / "index.html").read_text()).group(0)
        assert "Kaveri Foods" in wall and "A food company" not in wall and (dist / "our-work" / "a-food-company-in-erode" / "index.html").is_file()
        # refused: a service we don't have the form of, no client, too long
        for bad in ({"client": "X", "title": "Y", "services": ["../etc"]}, {"client": "X", "title": "Y", "services": ["a"] * 13}, {"client": "", "title": "Y"}, {"client": "X", "title": ""}, {"client": "X" * 81, "title": "Y"}):
            assert add(**bad).status_code == 400, bad
        _ok(requests.put(f"{s.api}/website/cases/{p['id']}", headers=h, json={"visible": False}, timeout=120))
        assert not (dist / "our-work" / "kaveri-foods").exists() and "Online store and packaging" not in _words(dist / "index.html") and not _dead_links(dist)
        # only people who may change the website can
        s.person("reader", "employee")
        assert requests.post(f"{s.api}/website/cases", headers=s.login("reader"), json={"client": "X", "title": "Y"}, timeout=60).status_code == 403
        # what the assistant may say comes from the same list
        idx = json.loads((WEBSITE / "site-index.json").read_text())["knowledge"]
        assert "A food company in Erode" in [x["client"] for x in idx["our_work"]] and "Kaveri Foods" in idx["clients"]
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)


@node
@pytest.mark.parametrize("content", [None, {"clients": [], "email": "a@b.test"}, {"projects": []}, {"projects": [{"slug": "", "client": "Kaveri Foods", "title": "Logo"}]}],
                         ids=["no app yet", "an app from before", "no projects", "one bare project"])
def test_the_site_builds_whole_whatever_the_list_holds(content):
    tmp = Path(tempfile.mkdtemp(prefix="work-"))
    try:
        (tmp / "content.json").write_text(json.dumps(content or {}))
        r = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120,
                           env={**os.environ, "OUT_DIR": str(tmp / "dist"), "PREVIEW": "", "CONTENT_FILE": str(tmp / "content.json") if content is not None else "/nowhere"})
        assert r.returncode == 0 and re.search(r"^built \d+ pages", r.stdout, re.M), r.stdout + r.stderr
        shown = SHIPPED if "projects" not in (content or {}) else []
        assert all((tmp / "dist" / "our-work" / p["slug"] / "index.html").is_file() for p in shown if p.get("scope")) and (tmp / "dist" / "our-work" / "index.html").is_file()
        assert not _dead_links(tmp / "dist")
        assert ("Our experience" in _words(tmp / "dist" / "index.html")) == (content != {"projects": []})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@node
def test_the_editor_offers_the_services_the_site_has():
    out = subprocess.run([NODE, "--input-type=module", "-e", "import('./src/content.mjs').then((m) => console.log(JSON.stringify(m.services.map((s) => s.slug))))"], cwd=WEBSITE, capture_output=True, text=True, timeout=60)
    editor = re.search(r"SITE_SERVICES = \[([\s\S]*?)\n\];", (REPO / "frontend/src/pages/website/ContentTab.jsx").read_text()).group(1)
    assert re.findall(r'\["([a-z-]+)",', editor) == json.loads(out.stdout)
    assert all(x in json.loads(out.stdout) for p in SHIPPED for x in p["services"])
    for p in SHIPPED:                                                       # the pictures and logos it names are there
        assert all((WEBSITE / "assets" / "work" / f"{x['file']}.webp").is_file() and x["alt"] and x["caption"] for x in p["pictures"]), p["slug"]
        assert all((WEBSITE / f).is_file() for f in [p.get("logo")] + [x["file"] for x in p.get("logos") or []] if f), p["slug"]


def test_old_addresses_lead_to_our_work_on_the_public_site():
    go = lambda path, host: requests.get(f"{BASE_URL}{path}", headers={"Host": host}, allow_redirects=False, timeout=30)  # noqa: E731
    for old in ("/clients/", "/clients", "/work", "/work/"):                # /clients/ used to land on the app's login instead of the page
        r = go(old, "dotindot.in")
        assert r.status_code == 301 and r.headers["location"].endswith("/our-work/"), (old, r.status_code)
    r = go("/clients", "internal.dotindot.in")                              # on the app's own address it's still the app's page
    assert r.status_code == 302 and r.headers["location"].endswith("/app/clients")


@node
def test_the_assistant_answers_from_the_website_without_an_ai():
    tmp = Path(tempfile.mkdtemp(prefix="work-"))
    try:                                                                    # every build writes down what the assistant may say
        subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, timeout=120, check=True, env={**os.environ, "OUT_DIR": str(tmp), "PREVIEW": "", "CONTENT_FILE": "/nowhere"})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ask = lambda text, sid=None: _ok(requests.post(f"{BASE_URL}/api/chat", json={"session_id": sid, "message": text, "page": "/"}, timeout=30))  # noqa: E731
    for question, said in {"How long have you been working?": "/our-work/", "Do you have experience with solar companies?": "since 2020", "Why should we choose you?": "/why-dotindot/", "Is there a long contract?": "30 days' notice",
                           "Can you do SEO?": "/services/seo-ai-search/", "Can AI answer our WhatsApp enquiries?": "Yes. We build AI chatbots and assistants", "What is an ERP?": "Enterprise resource planning", "Where are you based?": "India",
                           "What do you do?": "Four things that belong together", "How much does it cost?": "quotation", "Do you work with companies in Dubai?": "Yes. We are set up to work"}.items():
        reply = ask(question)["reply"]
        assert said in reply and reply.endswith("Who am I speaking with? Your first name is enough."), (question, reply)
    d = ask("Do you have clients in Germany?")["reply"]                      # being set up to work there isn't having clients there
    assert "/markets/germany/" in d and "Yes" not in d
    for question in ("Can you help with GST filing?", "How soon can you start?", "Do you sell cars?"):      # what the site doesn't say is for a specialist
        assert "A specialist can answer that" in ask(question)["reply"], question
    # a question at any point gets its answer, and a remark about money isn't taken for one
    sid = ask("We need an online store")["session_id"]
    ask("Priya", sid)
    assert ask("Do you invoice in euros?", sid)["reply"].startswith("INR, USD, GBP, EUR")
    assert ask(f"priya-{os.getpid()}-{int(time.time())}@example.com", sid)["lead_saved"]
    assert ask("Our budget is about 50,000 a month", sid)["reply"].startswith("Noted, thank you.") and "/why-dotindot/" in ask("What makes you different?", sid)["reply"]
