"""v4.10 — the website presents dotindot as an AI-first marketing and technology company: what AI does and what people do in every service, chatbots and automation on
pages of their own, example conversations that work without a script, and an assistant that answers about AI and writes back in the visitor's language."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

import pytest
import requests

WEBSITE = Path(__file__).resolve().parents[2] / "website"
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
NODE = shutil.which("node")
node = pytest.mark.skipif(not NODE, reason="needs Node.js")
WHAT = "AI-first marketing and technology company"
TAG = uuid.uuid4().hex[:6]


@pytest.fixture(scope="module")
def site():
    """The website as a deploy builds it, and what its texts are made of."""
    tmp = Path(tempfile.mkdtemp(prefix="ai-first-"))
    r = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120, env={**os.environ, "OUT_DIR": str(tmp), "PREVIEW": "", "CONTENT_FILE": "/nowhere"})
    assert r.returncode == 0, r.stdout + r.stderr
    out = subprocess.run([NODE, "--input-type=module", "-e", "import('./src/content.mjs').then((m) => console.log(JSON.stringify({services: m.services, work: m.aiWork, steps: m.aiSteps, stages: m.stages, demos: m.demos, "
                          "trace: m.aiTrace, runs: m.aiRuns, pairs: m.pairs})))"], cwd=WEBSITE, capture_output=True, text=True, timeout=60)
    yield tmp, json.loads(out.stdout)
    shutil.rmtree(tmp, ignore_errors=True)


def _page(root: Path, path: str) -> str:
    return (root / path.strip("/") / "index.html").read_text()


def _words(html: str) -> str:
    t = re.sub(r"<(script|style|svg)[\s\S]*?</\1>", " ", html[html.index("<main"):html.index("</main>")])
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).replace("&amp;", "&")


@node
def test_every_page_says_what_we_are(site):
    root, d = site
    home = _page(root, "/")
    assert f"<h1 id=\"h\" class=\"h-hero\">An {WHAT}</h1>" in home and f"<title>Dotindot Creative: {WHAT}</title>" in home
    for f in root.rglob("*.html"):
        t = f.read_text()
        assert f"{WHAT}, working since 2020" in t and f"is an {WHAT}" in t, f
    for f in [*root.rglob("*.html"), root / "llms.txt", root / "llms-full.txt", WEBSITE / "site-index.json"]:
        assert "marketing and technology agency" not in f.read_text() and not re.search(r"\bten services\b", f.read_text(), re.I), f
    assert f"an {WHAT} based in India" in (root / "llms.txt").read_text() and "/ai-first/" in (root / "llms.txt").read_text() and "/ai-first/" in (root / "sitemap.xml").read_text()
    assert "Eleven services in four parts" in _words(home) and len(d["services"]) == 11
    # chatbots, automation and the division of work come before the list of services
    at = [home.index(f'id="{x}"') for x in ("ai-first", "ai-chatbots", "ai-automation", "services")]
    assert at == sorted(at)


@node
def test_ai_and_people_share_the_work_in_every_service(site):
    root, d = site
    assert set(d["work"]) == {s["slug"] for s in d["services"]} and set(d["steps"]) == {s["key"] for s in d["stages"]} == {key for key, _ in d["trace"]}
    page = _words(_page(root, "/ai-first/"))
    for s in d["services"]:
        ai, people = d["work"][s["slug"]]
        assert s["name"] in page and ai in page and people in page, s["slug"]
    assert {who for _, lines in d["trace"] for _, _, who in lines} == {"auto", "person"}
    assert all(len(row) == 3 and row[2] for row in d["runs"])                       # everything that runs by itself still has something a person does


@node
def test_chatbots_and_automation_have_pages_of_their_own(site):
    root, d = site
    bots, auto = _words(_page(root, "/services/ai-chatbots/")), _words(_page(root, "/services/ai-automation/"))
    for said in ("What a customer sees", "Where an assistant can answer", "Menu chatbot or AI assistant", "The inbox behind it", "How we build it", "When we advise against it", "Safeguards", "Solutions in this field", "WhatsApp messages are charged by Meta"):
        assert said in bots, said
    for said in ("What can run by itself", "Team by team", "An example: the morning summary", "How we build it", "When we advise against it", "Safeguards"):
        assert said in auto, said
    assert all(row[0] in auto for row in d["runs"]) and d["runs"][-1][0] not in _words(_page(root, "/"))      # the home page shows the first few
    for s in d["services"]:                                                         # "Goes well with" had the class of the bar above the header, which phones hide
        html = _page(root, f"/services/{s['slug']}/")
        block = html[html.index("Goes well with"):]
        assert '<ul class="svc also">' in block[:120] and all(f'href="/services/{x}/"' in block for x in d["pairs"][s["slug"]]), s["slug"]


@node
def test_example_conversations_work_without_a_script(site):
    root, d = site
    assert {x["lang"] for x in d["demos"]} >= {"en", "ta", "hi-Latn"}
    for x in d["demos"]:
        assert {w for w, *_ in x["talk"]} == {"in", "out", "ev"} and x["talk"][0][0] == "in" and len(x["end"]) == 2, x["key"]
        if x["lang"] != "en":                                                       # with the English under it, except for what runs in the background
            assert all(len(line) == 3 for line in x["talk"] if line[0] != "ev"), x["key"]
    for path in ("/", "/services/ai-chatbots/"):
        html = _page(root, path)
        inputs, labels = re.findall(r'<input class="sr" type="radio" name="demo" id="([^"]+)"( checked)?>', html), re.findall(r'<label for="(demo-[^"]+)">', html)
        assert [i for i, _ in inputs] == labels == [f"demo-{x['key']}" for x in d["demos"]] and [bool(c) for _, c in inputs] == [True, False, False, False]
        assert "Example conversations." in _words(html) and 'lang="ta"' in html
    css = (WEBSITE / "src" / "styles.css").read_text()
    assert all(f".demo input:nth-of-type({k}):checked~.stage .demo-all>:nth-child({k})" in css for k in range(1, len(d["demos"]) + 1))


@node
def test_the_plain_text_for_other_ai_assistants_reads_well(site):
    root, _ = site
    t = (root / "llms-full.txt").read_text()
    assert "\n- Customer: Hi, do you install rooftop solar" in t and "\n- Employee: Dealer price for the 1.5 HP pump" in t                       # who says what
    assert "\nAI: Drafts versions of ads and posts" in t and "\nPeople: Choose the message" in t and "\n- Three days later: No answer yet." in t
    assert "\nWhen this happens | This runs by itself | Your team\n" in t and "\n- AI Automation: Follow-ups, documents" in t
    assert not re.search(r"--:--|undefined|</?[a-z]|&(?:amp|lt|gt|quot);|\n-\s*\n", t)                                                          # no clocks without hands, no code, no empty points


def _ask(text, sid=None):
    r = requests.post(f"{API}/chat", json={"session_id": sid, "message": text, "page": "/services/ai-chatbots/"}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_assistant_knows_about_ai(site):
    for question, said in {"What does AI-first mean?": "what has to stay with a person", "Can you build a chatbot for our website?": "/services/ai-chatbots/", "Can you automate our invoices?": "/services/ai-automation/",
                           "What can be automated in our company?": "follow-ups, reminders", "Does the chatbot understand Tamil?": "English, Tamil, Hindi", "Can we keep our WhatsApp number?": "Usually, yes", "How long does a chatbot take?": "About three weeks",
                           "Will AI replace our staff?": "That isn't what we build it for", "Is our data safe?": "rule out training on your data", "Do you use AI?": "/ai-first/", "Are you a real person?": "I'm an assistant, not a person"}.items():
        assert said in _ask(question)["reply"], question
    # a language in the question doesn't make it a question about chatbots
    assert "/services/performance-ads/" in _ask("Do you run ads in Hindi?")["reply"] and "/services/websites-apps/" in _ask("Can you make a website in Tamil?")["reply"]


def test_the_assistant_answers_in_the_visitors_language(site):
    import regional
    admin = requests.post(f"{API}/auth/login", json={"email": "admin@dotindot.in", "password": "Dotindot@2026"}, timeout=30).json()
    sa = {"Authorization": f"Bearer {admin['access_token']}"}
    a = _ask("வணக்கம்")
    assert a["reply"] == regional.say("ta", "site_hello") and not a["lead_saved"]
    b = _ask("எனக்கு ஒரு WhatsApp chatbot வேண்டும்", a["session_id"])
    assert b["reply"].startswith(regional.say("ta", "site_ask")) and b["reply"].endswith("/services/ai-chatbots/")
    c = _ask("ok", a["session_id"])                                                 # doesn't say which language: the conversation keeps its own
    assert c["reply"] == regional.say("ta", "site_ask")
    number = f"98{int(TAG, 16) % 10**8:08d}"
    e = _ask(f"கவிதா {number}", a["session_id"])
    assert e["lead_saved"] and e["reply"] == regional.say("ta", "site_done")
    lead = next(x for x in requests.get(f"{API}/sales/leads", headers=sa, timeout=30).json() if re.sub(r"\D", "", x.get("contact_phone") or "").endswith(number))
    try:
        assert lead["name"] == "கவிதா" and "எனக்கு ஒரு WhatsApp chatbot வேண்டும்" in lead["notes"]
    finally:
        requests.delete(f"{API}/records/leads/{lead['id']}", headers=sa, params={"permanent": True}, timeout=30)
    # typed in English letters, and in every other language: hello and what they need
    assert _ask("mujhe website banwani hai")["reply"].startswith(regional.say("hi", "site_ask")) and _ask("Enakku website venum")["reply"].startswith(regional.say("ta", "site_ask"))
    for code in regional.ORDER[1:]:
        said = _ask(regional.say(code, "q_person"))["reply"]
        assert said == regional.say(code, "site_ask"), (code, said)
    # somebody who goes on in English is answered in English, and English stays English
    assert "Who am I speaking with" in _ask("We need a website for our shop", _ask("vanakkam")["session_id"])["reply"]
    assert _ask("Hi")["reply"] == "Hello! What would you like help with?"
