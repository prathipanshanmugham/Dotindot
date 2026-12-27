"""v4.13 — the website shows solutions instead of projects: what they do and what they are built with. It names no client and says nothing about the systems
we run ourselves. The solutions are edited in the app: the ones that come with the site arrive once and stay the way the team leaves them."""
import hashlib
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
SHIPPED = json.loads((WEBSITE / "src" / "solutions.json").read_text())
ARTICLES = json.loads((WEBSITE / "src" / "insights.json").read_text())
NODE = shutil.which("node")
own = pytest.mark.skipif(not MONGO or not NODE, reason="needs a MongoDB of its own (TEST_MONGO_URL) and Node.js")
node = pytest.mark.skipif(not NODE, reason="needs Node.js")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
# the names of our clients, as fingerprints: a list of them in plain words would only move them from the website into the code. A new client: add its fingerprint (_print)
NAMES = {"3ca45ca59d", "4126de1ed9", "14d51b99af", "26b1fe30f3", "b4be86fc6c", "dab80c1cbd", "731287def2", "7d07663cc7", "11e2da2c98", "c70a36ff8f", "b6a05fac2f", "d046ade9f7", "5ed2f27549", "abf95e1352",
         "97a3c942e9", "1aca75b4d5", "a25be3a4f3", "1a2382a674", "8292b4b51c", "9908e43c49"}


def _print(word: str) -> str:
    return hashlib.sha256(f"client:{word.lower()}".encode()).hexdigest()[:10]


def _ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:400]}"
    return r.json()


def _words(f: Path) -> str:
    """What a visitor reads on a page."""
    t = f.read_text()
    t = re.sub(r"<(script|style|svg)[\s\S]*?</\1>", " ", t[t.index("<main"):t.index("</main>")])
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).replace("&amp;", "&")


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


@pytest.fixture(scope="module")
def site():
    """The website as a deploy builds it, before the app has said anything."""
    tmp = Path(tempfile.mkdtemp(prefix="solutions-"))
    r = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120, env={**os.environ, "OUT_DIR": str(tmp), "PREVIEW": "", "CONTENT_FILE": "/nowhere"})
    assert r.returncode == 0, r.stdout + r.stderr
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)


@own
def test_the_names_leave_the_website_with_the_next_deploy():
    """The app as it is live today: the editor in use, projects with the names of clients, one of them rewritten by the team."""
    import pymongo
    tmp = Path(tempfile.mkdtemp(prefix="solutions-"))
    s = OwnServer("solutions", **_paths(tmp))
    db, then = pymongo.MongoClient(MONGO)[s.name], "2026-12-26T02:58:06+00:00"
    db.site_settings.insert_one({"id": "website", "created_at": then, "updated_at": then, "email": "team@own.test", "phone": "+919876543210", "phone_display": "+919876543210", "whatsapp": "919876543210", "numbers": [],
                                 "social": [], "pages": {"clients_intro": "We work for Kaveri Foods."}, "seeded_articles": True, "seeded_article_slugs": [a["slug"] for a in ARTICLES], "seeded_project_slugs": ["kaveri-foods", "kongu-mills", "nila-stores"]})
    row = {"date": "2026-11-10", "image": "", "seo_title": "", "seo_description": "", "visible": True, "order": 0, "created_at": then, "created_by": "website"}
    db.site_insights.insert_many([{**row, "id": "a1", "slug": ARTICLES[0]["slug"], "title": ARTICLES[0]["title"], "summary": "As it was", "body": "As it was.", "updated_at": then},
                                  {**row, "id": "a2", "slug": ARTICLES[1]["slug"], "title": "Our own title", "summary": "Ours", "body": "Our own words.", "updated_at": "2026-12-01T09:00:00+00:00"}])
    old = {"industry": "Food", "summary": "What was needed", "lead": "", "scope": "Online store\nPackaging", "services": ["ecommerce-management"], "status": "Delivered", "result": "", "url": "https://kaverifoods.example", "image": "", "visible": True, "created_at": then}
    db.site_cases.insert_many([{**old, "id": "p1", "slug": "kaveri-foods", "client": "Kaveri Foods", "title": "Website for Kaveri Foods", "order": 0, "updated_at": then, "created_by": "website"},
                               {**old, "id": "p2", "slug": "kongu-mills", "client": "Kongu Mills", "title": "ERP for Kongu Mills", "order": 1, "updated_at": "2026-12-27T09:00:00+00:00", "created_by": "website"},
                               {**old, "id": "p3", "slug": "nila-stores", "client": "Nila Stores", "title": "Online stores for brands and shops", "order": 2, "updated_at": then, "created_by": "u1"}])
    db.site_clients.insert_one({"id": "c1", "name": "Kaveri Foods", "visible": True, "order": 0})
    db.site_testimonials.insert_one({"id": "t1", "quote": "They kept their word.", "name": "Priya Raman", "role": "Founder", "company": "Kaveri Foods", "business": "Food company in Erode", "consent": True, "visible": True, "order": 0})
    # a site built between the update and the first start still finds the old content file: no names from it either
    (tmp / "content.json").write_text(json.dumps({"clients": [{"name": "Kaveri Foods"}], "projects": [{**old, "slug": "kaveri-foods", "client": "Kaveri Foods", "title": "Website for Kaveri Foods"}],
                                                  "testimonials": [{"quote": "They kept their word.", "name": "Priya Raman", "company": "Kaveri Foods"}]}))
    between = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120, env={**os.environ, "OUT_DIR": str(tmp / "between"), "PREVIEW": "", "CONTENT_FILE": str(tmp / "content.json")})
    assert between.returncode == 0 and "They kept their word." in _words(tmp / "between" / "index.html")
    s.start()
    try:
        for _ in range(120):                                               # the first start puts the new site live by itself
            if (db.site_settings.find_one({"id": "website"}).get("publish") or {}).get("status"):
                break
            time.sleep(0.5)
        assert db.site_settings.find_one({"id": "website"})["publish"]["status"] == "live", s.said()
        dist = tmp / "dist"
        for root in (tmp / "between", dist):
            for f in [*root.rglob("*.html"), root / "llms.txt", root / "llms-full.txt", root / "sitemap.xml", tmp / "content.json" if root == dist else root / "llms.txt"]:
                assert not re.search(r"Kaveri|Kongu Mills|Nila|Priya Raman", f.read_text()), f
        home = _words(dist / "index.html")
        assert "They kept their word. Founder Food company in Erode" in home and "Solutions we build" in home and "+91 98765 43210" in (dist / "index.html").read_text() and not _dead_links(dist)
        # the ones that came with the site are gone; what the team wrote or changed is kept, hidden and without the client, until they have looked at it
        rows = {r["slug"]: r for r in db.site_solutions.find({})}
        assert db.site_cases.count_documents({}) == 0 and [r["slug"] for r in db.site_solutions.find({"visible": True}).sort("order", 1)] == [p["slug"] for p in SHIPPED]
        assert {r["slug"] for r in rows.values() if not r["visible"]} == {"erp-for-kongu-mills", "online-stores-for-brands-and-shops"} and not any("client" in r or "url" in r for r in rows.values())
        for p in SHIPPED:
            assert (dist / "solutions" / p["slug"] / "index.html").is_file(), p["slug"]
        # articles: the untouched one follows our text, the rewritten one is theirs, deleted ones don't come back
        assert {r["slug"]: r["body"] for r in db.site_insights.find({})} == {ARTICLES[0]["slug"]: ARTICLES[0]["body"], ARTICLES[1]["slug"]: "Our own words."}

        h = s.login("boss")
        seen = _ok(requests.get(f"{s.api}/website", headers=h))
        assert "clients" not in seen and "cases" not in seen and {r["slug"]: r["site_picture"] for r in seen["solutions"]}["contractor-erp"] == "/assets/og/solutions-contractor-erp.jpg"
        ids = {r["slug"]: r["id"] for r in seen["solutions"]}
        put = lambda slug, **body: _ok(requests.put(f"{s.api}/website/solutions/{ids[slug]}", headers=h, json=body, timeout=120))  # noqa: E731
        put("retail-wholesale-erp", title="ERP for trading companies")
        put("ai-access", visible=False)
        _ok(requests.delete(f"{s.api}/website/solutions/{ids['website-calculators']}", headers=h, timeout=120))
        db.site_solutions.update_one({"slug": "online-stores"}, {"$set": {"summary": "An older text of ours"}})      # never touched by the team
        db.site_solutions.insert_one({"id": "x1", "slug": "once-shipped", "title": "No longer in the file", "visible": True, "order": 50, "created_at": then, "updated_at": then, "created_by": "website"})
        _next_deploy(s, tmp)
        after = {r["slug"]: r for r in db.site_solutions.find({})}
        assert "website-calculators" not in after and "once-shipped" not in after and after["ai-access"]["visible"] is False and len(after) == len(SHIPPED) - 1 + 2
        assert after["retail-wholesale-erp"]["title"] == "ERP for trading companies" and after["online-stores"]["summary"] == next(p["summary"] for p in SHIPPED if p["slug"] == "online-stores")
        # nothing on the site speaks of, or leads to, what isn't shown any more
        assert not (dist / "solutions" / "ai-access").exists() and not (dist / "solutions" / "website-calculators").exists() and not _dead_links(dist)
        assert "See how AI access works" not in _words(dist / "ai-first" / "index.html") and "/solutions/ai-access/" not in (dist / "sitemap.xml").read_text()
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)


@own
def test_a_solution_added_in_the_app_gets_its_page():
    tmp = Path(tempfile.mkdtemp(prefix="solutions-"))
    s = OwnServer("solutions", **_paths(tmp)).start()
    try:
        h, dist = s.login("boss"), tmp / "dist"
        add = lambda **body: requests.post(f"{s.api}/website/solutions", headers=h, json=body, timeout=120)  # noqa: E731
        d = _ok(add(title="Software for cold stores", industry="Cold stores and dairies", summary="Stock was counted by hand.", lead="Every crate has a place and a date.", tech="React, Python", connects="WhatsApp",
                    scope="Places: Every crate is found by <row> and level.\n- Rent by the day\n\n", services=["custom-software", "ai-automation", "custom-software"]))
        p = d["item"]
        assert p["slug"] == "software-for-cold-stores" and p["services"] == ["custom-software", "ai-automation"] and d["publish"]["status"] == "live"
        page = _words(dist / "solutions" / "software-for-cold-stores" / "index.html")
        for said in ("Software for cold stores", "Cold stores and dairies", "Stock was counted by hand.", "Every crate has a place and a date.", "Places Every crate is found by &lt;row&gt; and level.", "Rent by the day", "React, Python", "ERP & Custom Software"):
            assert said in page, said
        assert "- Rent" not in page and "/solutions/software-for-cold-stores/" in (dist / "sitemap.xml").read_text()
        for where in ("index.html", "solutions/index.html", "services/custom-software/index.html", "markets/germany/index.html"):
            assert "Software for cold stores" in _words(dist / where), where
        # a second one with the same name has an address of its own; one with nothing to show is a line without a page
        q = _ok(add(title="Software for cold stores"))["item"]
        assert q["slug"] == "software-for-cold-stores-2" and not (dist / "solutions" / "software-for-cold-stores-2").exists() and not _dead_links(dist)
        # refused: a service we don't have the form of, no name, too long. A client has no field at all
        for bad in ({"title": "Y", "services": ["../etc"]}, {"title": "Y", "services": ["a"] * 13}, {"title": ""}, {"industry": "Food"}, {"title": "X" * 141}):
            assert add(**bad).status_code == 400, bad
        assert "client" not in _ok(add(title="Something else", client="Kaveri Foods"))["item"]
        assert requests.post(f"{s.api}/website/clients", headers=h, json={"name": "Kaveri Foods"}, timeout=60).status_code == 404
        # a quote says what kind of company it comes from, never who
        t = _ok(requests.post(f"{s.api}/website/testimonials", headers=h, json={"quote": "They kept their word.", "name": "Priya Raman", "company": "Kaveri Foods", "role": "Founder", "business": "Food company in Erode"}, timeout=120))["item"]
        assert "They kept their word." not in _words(dist / "index.html")                                               # not before the client agreed
        _ok(requests.put(f"{s.api}/website/testimonials/{t['id']}", headers=h, json={"consent": True}, timeout=120))
        assert "They kept their word. Founder Food company in Erode" in _words(dist / "index.html")
        assert not any(re.search("Priya Raman|Kaveri", f.read_text()) for f in [*dist.rglob("*.html"), dist / "llms.txt", dist / "llms-full.txt", tmp / "content.json", WEBSITE / "site-index.json"])
        _ok(requests.put(f"{s.api}/website/solutions/{p['id']}", headers=h, json={"visible": False}, timeout=120))
        assert not (dist / "solutions" / "software-for-cold-stores").exists() and "Every crate has a place" not in _words(dist / "index.html") and not _dead_links(dist)
        # only people who may change the website can
        s.person("reader", "employee")
        assert requests.post(f"{s.api}/website/solutions", headers=s.login("reader"), json={"title": "Y"}, timeout=60).status_code == 403
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)


@node
def test_the_website_names_no_client(site, facts):
    """Every word a visitor, a search engine or an AI can read, in the pages, the files beside them and their names."""
    found = set()
    for f in site.rglob("*"):
        text = f.name + " " + (f.read_text() if f.is_file() and f.suffix in (".html", ".txt", ".xml", ".js", ".json", ".svg", ".webmanifest", "") else "")
        found |= {(str(f.relative_to(site)), w) for w in set(re.findall(r"[a-z]{3,}", text.lower())) if _print(w) in NAMES}
    text = (WEBSITE / "site-index.json").read_text().lower()                # what the assistant knows
    found |= {("site-index.json", w) for w in set(re.findall(r"[a-z]{3,}", text)) if _print(w) in NAMES}
    assert not found, sorted(found)[:20]
    assert not (site / "assets" / "clients").exists() and not (site / "assets" / "work").exists()                          # no logos, and no pictures of their systems
    for f in site.rglob("*.html"):
        assert not re.search(r'alt="[^"]*(?:logo|client of)', f.read_text(), re.I), f


def test_the_code_names_no_client_either():
    """What the browser loads (the app's texts and examples) and what lies beside it in the repository."""
    files = [f for d in ("frontend/src", "frontend/public", "website/src", "website/assets", "backend", "deploy", "memory") for f in (REPO / d).rglob("*") if f.is_file()] + [*WEBSITE.glob("*.m*"), WEBSITE / "site.config.json", *REPO.glob("*.md")]
    found = {(str(f.relative_to(REPO)), w) for f in files if f.suffix in (".js", ".jsx", ".mjs", ".css", ".html", ".json", ".py", ".md", ".sh", ".txt", ".svg", ".conf", ".yml") and "node_modules" not in f.parts
             for w in set(re.findall(r"[a-z]{3,}", f"{f.name} {f.read_text(errors='ignore')}".lower())) if _print(w) in NAMES}
    assert not found, sorted(found)[:20]


@node
def test_nothing_is_said_about_the_systems_we_run_ourselves(site):
    for f in [*site.rglob("*.html"), site / "llms.txt", site / "llms-full.txt", WEBSITE / "site-index.json"]:
        t = f.read_text()
        said = re.search(r"[^.>]*\b(?:our own (?:platform|system|company|office|software|assistant)|(?:built|automated|made) (?:it )?(?:for )?ourselves|we use what we build|in our own work|our platform)\b[^.<]*", t, re.I)
        assert not said, (str(f), said.group(0))


@node
def test_every_solution_says_what_it_does_and_what_it_is_built_with(site):
    index = _words(site / "solutions" / "index.html")
    for p in SHIPPED:
        html, page = (site / "solutions" / p["slug"] / "index.html").read_text(), _words(site / "solutions" / p["slug"] / "index.html")
        assert p["title"] in index and p["lead"] in index, p["slug"]
        for said in (p["title"], p["lead"], p["summary"], p["industry"], p["tech"], p["connects"]):
            assert said in page, (p["slug"], said)
        for line in p["scope"]:                                             # a heading and its text for each part
            name, text = line.split(": ", 1)
            assert f"<h3>{name}</h3>" in html and text in page, (p["slug"], line)
        # its screen is drawn, described for people who can't see it, and says that it is an example
        assert re.search(r'<figure class="scr" role="img" aria-label="Example screen: [^"]{30,}">', html) and "Example screen with sample data." in page, p["slug"]
        assert (WEBSITE / "assets" / "og" / f"solutions-{p['slug']}.jpg").is_file() and f"/assets/og/solutions-{p['slug']}.jpg" in html
    for said in ("What they are built with", "Security", "Database", "Which clients have you worked for?"):
        assert said in index, said
    assert not _dead_links(site)
    # the sample data isn't offered to search engines as if it were ours, and the plain text for AI assistants describes the screens instead
    assert (site / "index.html").read_text().count("data-nosnippet") >= len(SHIPPED) and "Second earth pit" not in (site / "llms-full.txt").read_text() and "(Example screen: " in (site / "llms-full.txt").read_text()


@node
@pytest.mark.parametrize("content", [None, {"testimonials": [], "email": "a@b.test"}, {"solutions": []}, {"solutions": [{"slug": "", "title": "Logo"}]}, {"solutions": [{"slug": "x", "title": "Film", "lead": "One film.", "services": "video-production"}]}],
                         ids=["no app yet", "an app from before", "no solutions", "one bare solution", "one in marketing"])
def test_the_site_builds_whole_whatever_the_list_holds(content):
    tmp = Path(tempfile.mkdtemp(prefix="solutions-"))
    try:
        (tmp / "content.json").write_text(json.dumps(content or {}))
        r = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120,
                           env={**os.environ, "OUT_DIR": str(tmp / "dist"), "PREVIEW": "", "CONTENT_FILE": str(tmp / "content.json") if content is not None else "/nowhere"})
        assert r.returncode == 0 and re.search(r"^built \d+ pages", r.stdout, re.M), r.stdout + r.stderr
        shown = SHIPPED if "solutions" not in (content or {}) else []
        assert all((tmp / "dist" / "solutions" / p["slug"] / "index.html").is_file() for p in shown) and (tmp / "dist" / "solutions" / "index.html").is_file()
        assert not _dead_links(tmp / "dist") and "undefined" not in _words(tmp / "dist" / "index.html") + _words(tmp / "dist" / "solutions" / "index.html")
        assert ("Solutions we build" in _words(tmp / "dist" / "index.html")) == (content != {"solutions": []})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@node
def test_the_editor_offers_the_services_the_site_has():
    out = subprocess.run([NODE, "--input-type=module", "-e", "import('./src/content.mjs').then((m) => console.log(JSON.stringify([m.services.map((s) => s.slug), m.solPairs, m.showcase])))"], cwd=WEBSITE, capture_output=True, text=True, timeout=60)
    services, pairs, showcase = json.loads(out.stdout)
    editor = re.search(r"SITE_SERVICES = \[([\s\S]*?)\n\];", (REPO / "frontend/src/pages/website/ContentTab.jsx").read_text()).group(1)
    assert re.findall(r'\["([a-z-]+)",', editor) == services
    slugs = {p["slug"] for p in SHIPPED}
    assert all(x in services for p in SHIPPED for x in p["services"]) and set(pairs) == slugs and all(x in slugs - {k} for k, v in pairs.items() for x in v)
    assert all(v[0] in slugs or len(v) == 3 for v in showcase.values())
    sys.path.insert(0, str(HERE))
    from routes_website import FIELDS                                       # what ships could also be saved in the editor
    for p in SHIPPED:
        assert all(len("\n".join(p[k]) if k == "scope" else p[k]) <= FIELDS["solutions"][k][0] for k in ("title", "industry", "lead", "summary", "scope", "tech", "connects")), p["slug"]


def test_old_addresses_lead_to_the_solutions():
    go = lambda path, host: requests.get(f"{BASE_URL}{path}", headers={"Host": host}, allow_redirects=False, timeout=30)  # noqa: E731
    for old in ("/clients/", "/clients", "/work", "/work/", "/our-work", "/our-work/", "/our-work/a-project/", "/our-work/a-project/?from=chat"):
        r = go(old, "dotindot.in")
        assert r.status_code == 301 and r.headers["location"].split("?")[0].endswith("/solutions/"), (old, r.status_code)
    r = go("/our-work/a-project/", "internal.dotindot.in")                  # links to the old pages are in chats too, whatever the address
    assert r.status_code == 301 and r.headers["location"].endswith("/solutions/")
    r = go("/clients", "internal.dotindot.in")                              # on the app's own address it's still the app's page
    assert r.status_code == 302 and r.headers["location"].endswith("/app/clients")


@pytest.fixture()
def facts():
    """Every build writes down what the assistant may say (site-index.json), the ones of the tests above too: once more as a deploy does it."""
    tmp = Path(tempfile.mkdtemp(prefix="solutions-"))
    subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, timeout=120, check=True, env={**os.environ, "OUT_DIR": str(tmp), "PREVIEW": "", "CONTENT_FILE": "/nowhere"})
    shutil.rmtree(tmp, ignore_errors=True)


@node
def test_the_assistant_answers_from_the_website_without_an_ai(facts):
    ask = lambda text, sid=None: _ok(requests.post(f"{BASE_URL}/api/chat", json={"session_id": sid, "message": text, "page": "/"}, timeout=30))  # noqa: E731
    for question, said in {"How long have you been working?": "/solutions/", "Do you have experience with solar companies?": "since 2020", "Why should we choose you?": "/why-dotindot/", "Is there a long contract?": "30 days' notice",
                           "Can you do SEO?": "/services/seo-ai-search/", "Can AI answer our WhatsApp enquiries?": "Yes. We build AI chatbots and assistants", "What is an ERP?": "Enterprise resource planning", "Where are you based?": "India",
                           "What do you do?": "Four things that belong together", "How much does it cost?": "quotation", "Do you work with companies in Dubai?": "Yes. We are set up to work",
                           "Do you have software for solar companies?": "/solutions/solar-business-software/", "Can you build an ERP for contractors?": "/solutions/contractor-erp/", "Do you build calculators?": "/solutions/website-calculators/",
                           "Can you connect Claude to our ERP?": "/solutions/ai-access/", "Can AI read our ERP?": "/solutions/ai-access/", "Do you run ads for solar companies?": "/services/performance-ads/",
                           "What are your solutions built with?": "Screens: React and TypeScript.", "Which technology do you use?": "/solutions/#technology", "Is the code ours afterwards?": "Accounts, code, content and data are yours.",
                           "Who owns the chatbot?": "It runs in your accounts", "Can you build a website with payment?": "/services/websites-apps/", "We have our own website, can you do SEO?": "/services/seo-ai-search/",
                           "What software do you use in your own company?": "We build systems for other companies.", "Do you use your own ERP?": "We build systems for other companies."}.items():
        reply = ask(question)["reply"]
        assert said in reply and reply.endswith("Who am I speaking with? Your first name is enough."), (question, reply)
    for question in ("Which clients have you worked for?", "Who are your clients?", "Can you give us references?", "Who have you worked with?", "Which companies did you build an ERP for?"):
        assert "We don't publish the names of our clients" in ask(question)["reply"], question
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


@node
def test_what_an_ai_is_told_about_clients(facts):
    """With an AI behind it the assistant gets the same rules in words, and all the facts fit."""
    sys.path.insert(0, str(HERE))
    os.environ.setdefault("JWT_SECRET", "own-server")
    import routes_chat
    text = routes_chat._system({"name": "Dot"}, {})
    assert "Never name a client" in text and "Don't talk about the systems" in text and '"solutions":[' in text and '"insights":[' in text
    assert len(json.dumps(routes_chat._knowledge(), ensure_ascii=False, separators=(",", ":"))) < routes_chat.FACTS
