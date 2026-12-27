"""v4.2 — the website lists every service by practice (four since v4.9, eleven services since v4.10); e-commerce management is a service on the website and in the app."""
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import revenue  # noqa: E402  (pure maths, no database)

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API = f"{BASE_URL}/api"
PASSWORD = "Dotindot@2026"
TAG = uuid.uuid4().hex[:6]
WEBSITE = Path(__file__).resolve().parents[2] / "website"


@pytest.fixture(scope="module")
def sa():
    r = requests.post(f"{API}/auth/login", json={"email": "admin@dotindot.in", "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


# ---------------------------------------------------------------- the app's service vocabulary
def test_ecommerce_is_a_project_service():
    assert revenue.SERVICES["ecommerce"] == "E-commerce"
    assert revenue.SERVICE_TAG["ecommerce"] == "ecommerce"
    for name in ("Shopify store set-up", "Amazon and Flipkart listings", "E-commerce website", "Meesho account management", "WooCommerce migration"):
        assert revenue.infer_service(name) == "ecommerce", name
    assert revenue.infer_service("Corporate website") == "web"
    assert revenue.infer_service("ERP for the factory") == "software"
    assert revenue.infer_service("Instagram reels") == "social"


def test_ecommerce_project_and_billing_tag(sa):
    r = requests.post(f"{API}/clients", headers=sa, json={"name": f"T42 Decor {TAG}", "state": "Tamil Nadu", "city": "Erode"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    try:
        p = requests.post(f"{API}/projects", headers=sa, json={"kind": "client", "client_id": cid, "name": f"T42 Shopify and Amazon {TAG}",
                                                           "billing_type": "recurring", "recurring_amount": 40000, "billing_cycle": "monthly",
                                                           "start_date": "2026-01-01", "status": "in_progress"})
        assert p.status_code == 200, p.text
        assert p.json()["service"] == "ecommerce"  # worked out from the name
        chosen = requests.post(f"{API}/projects", headers=sa, json={"kind": "client", "client_id": cid, "name": f"T42 store {TAG}", "service": "ecommerce", "budget": 90000})
        assert chosen.status_code == 200, chosen.text
        assert chosen.json()["service"] == "ecommerce"
        meta = requests.get(f"{API}/billing/meta", headers=sa)
        assert meta.status_code == 200 and "ecommerce" in meta.json()["service_tags"]
    finally:
        for pr in requests.get(f"{API}/projects", headers=sa, params={"client_id": cid}).json():
            requests.delete(f"{API}/projects/{pr['id']}", headers=sa)
        requests.delete(f"{API}/clients/{cid}", headers=sa)


# ---------------------------------------------------------------- the website
def test_website_lists_every_service_by_practice():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    out = subprocess.run([node, "--input-type=module", "-e",
                          "import('./src/content.mjs').then((m) => console.log(JSON.stringify({practices: m.practices, services: m.services, needs: m.needs, seo: m.seoTitles})))"],
                         cwd=WEBSITE, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    d = json.loads(out.stdout)
    groups = [k for k, *_ in d["practices"]]
    assert groups == ["marketing", "commerce", "automation", "software"]  # v4.9: along the customer's way, from the first click to the invoice
    slugs = [s["slug"] for s in d["services"]]
    assert len(slugs) == 11 and len(set(slugs)) == 11
    assert "ecommerce-management" in slugs and "brand-video" not in slugs and slugs.index("ai-chatbots") + 1 == slugs.index("ai-automation")
    for s in d["services"]:
        assert s["group"] in groups, s["slug"]
        assert s["slug"] in d["seo"], s["slug"]
        for key in ("name", "aka", "short", "promise", "plain", "flow", "example", "gets", "needs", "highlights", "fit", "steps", "faq", "technical"):
            assert s.get(key), (s["slug"], key)
        assert "tagline" not in s  # no slogans: each service is described plainly
    assert {slug for _, slug in d["needs"]} == set(slugs)  # every service is reachable from an objective
    ec = next(s for s in d["services"] if s["slug"] == "ecommerce-management")
    text = json.dumps(ec)
    for word in ("Shopify", "WooCommerce", "Amazon", "Flipkart", "Meesho"):
        assert word in text


def test_old_branding_address_redirects_on_the_public_site():
    r = requests.get(f"{BASE_URL}/services/brand-video/", headers={"Host": "dotindot.in"}, allow_redirects=False, timeout=30)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"].endswith("/services/branding-design/")
    # other hosts (the app's own address, staging copies) keep old website paths as they are
    r2 = requests.get(f"{BASE_URL}/services/brand-video/", allow_redirects=False, timeout=30)
    assert r2.status_code == 404


def test_chat_offers_every_service_including_ecommerce():
    import ast
    tree = ast.parse((Path(__file__).resolve().parents[1] / "routes_chat.py").read_text())
    found = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "SERVICE_CHIPS" for t in n.targets)]
    assert found, "SERVICE_CHIPS not found"
    chips = " ".join(found[0]).lower()
    for word in ("e-commerce", "website", "software", "seo", "social", "marketing", "ai chatbot", "ai automation", "branding", "not sure"):
        assert word in chips, word
