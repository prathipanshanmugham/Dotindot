"""v4.14 — photographs on the website, uncovered by the orange line. Each one is named, credited and light; without a script or with less motion everything is there
at once. In the app (Website → Photos) the team puts pictures of its own in the place of any of them."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import requests

from own_server import HERE, MONGO, OwnServer

REPO = HERE.parent
WEBSITE = REPO / "website"
PHOTOS = json.loads((WEBSITE / "src" / "photos.json").read_text())
NODE = shutil.which("node")
own = pytest.mark.skipif(not MONGO or not NODE, reason="needs a MongoDB of its own (TEST_MONGO_URL) and Node.js")
node = pytest.mark.skipif(not NODE, reason="needs Node.js")


def _ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:400]}"
    return r.json()


def _build(content: dict = None, media: Path = None):
    tmp = Path(tempfile.mkdtemp(prefix="photos-"))
    (tmp / "content.json").write_text(json.dumps(content or {}))
    r = subprocess.run([NODE, "build.mjs"], cwd=WEBSITE, capture_output=True, text=True, timeout=120,
                       env={**os.environ, "OUT_DIR": str(tmp / "dist"), "PREVIEW": "", "CONTENT_FILE": str(tmp / "content.json"), "WEBSITE_MEDIA_DIR": str(media or tmp / "media")})
    assert r.returncode == 0, r.stdout + r.stderr
    return tmp


@pytest.fixture(scope="module")
def site():
    tmp = _build()
    yield tmp / "dist"
    shutil.rmtree(tmp, ignore_errors=True)


def _pictures(html: str) -> list:
    """The photographs of a page as [(img tag, the span's attributes)]."""
    return [(img, span) for span, img in re.findall(r'<span class="ph[^"]*"([^>]*)>(<img [^>]*>)</span>', html)]


def _picture(w: int, h: int, colour=(200, 90, 30), turned: int = 0) -> bytes:
    from PIL import Image
    im, buf = Image.new("RGB", (w, h), colour), io.BytesIO()
    im.paste((20, 30, 60), (0, 0, w, h // 4))                                # a dark strip where the top of the file is
    exif = Image.Exif()
    if turned:
        exif[0x0112] = turned
    im.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


@node
def test_every_photograph_exists_is_described_and_credited(site):
    from PIL import Image
    credits = (site / "picture-credits" / "index.html").read_text()
    for key, p in PHOTOS.items():
        assert p["by"] and len(p["alt"]) > 12 and re.fullmatch(r"\d+% \d+%", p["at"]) and (not p["link"] or p["link"].startswith("https://unsplash.com/photos/")), key
        assert p["alt"] in credits and p["by"].replace("&", "&amp;") in credits, key
        for cut in ("s", "w"):
            for w, h in p.get(cut, []):
                f = WEBSITE / "assets" / "photos" / f"{key}-{cut}-{w}.webp"
                with Image.open(f) as im:
                    assert im.size == (w, h) and not im.getexif() and f.stat().st_size < 320_000, f.name
                    if w <= 800:
                        assert f.stat().st_size < 150_000, f.name            # what a phone gets
    kept = {f"{k}-{c}-{w}.webp" for k, p in PHOTOS.items() for c in ("s", "w") for w, _ in p.get(c, [])}
    assert {f.name for f in (WEBSITE / "assets" / "photos").iterdir()} == kept, "files nobody uses"
    # said openly, linked from every page, and nothing for a search engine
    assert "stock pictures" in credits and "not our team" in credits and 'content="noindex' in credits and "picture-credits" not in (site / "sitemap.xml").read_text()
    assert all('href="/picture-credits/"' in f.read_text() for f in site.rglob("*.html"))


@node
def test_pages_show_them_in_the_right_sizes(site):
    for f in site.rglob("*.html"):
        html = f.read_text()
        for img, span in _pictures(html):
            assert re.search(r' alt="[^"]*"', img) and ' sizes="' in img and re.search(r' width="\d+" height="\d+"', img), (f, img[:200])
            for one in [re.search(r' src="([^"]+)"', img).group(1), *(x.split()[0] for x in re.search(r' srcset="([^"]+)"', img).group(1).split(", "))]:
                assert re.fullmatch(r"/assets/photos/[a-z]+-[sw]-\d+\.[0-9a-f]{8}\.webp", one) and (site / one.lstrip("/")).is_file(), (f, one)
        assert html.count('fetchpriority="high"') <= 1, f                      # one picture first, the others when they are needed
        assert all('loading="lazy"' in i or 'fetchpriority="high"' in i for i, _ in _pictures(html)), f
    home = (site / "index.html").read_text()
    top = home[home.index('class="line strip"'):home.index('class="hero-end"')]
    assert len(_pictures(top)) == 4 and top.count('class="rec') == 4 and "Example: " in top and top.count("data-nosnippet") == 4
    keys = [re.search(r"/photos/([a-z]+)-", i).group(1) for i, _ in _pictures(home)]
    assert len(keys) == len(set(keys)) >= 18, "the same picture twice on the home page"
    for p in ("services/seo-ai-search", "solutions/contractor-erp", "solutions", "ai-first", "why-dotindot", "process", "about", "insights", "careers", "contact", "free-audit", "markets/germany", "insights/geo-vs-seo"):
        assert _pictures((site / p / "index.html").read_text()), p


@node
def test_nothing_stays_hidden_without_a_script_or_with_less_motion(site):
    css = re.search(r"<style>([\s\S]*?)</style>", (site / "index.html").read_text()).group(1)
    for rule in re.findall(r"([^{}]+)\{[^{}]*(?:clip-path:inset\(0 100% 0 0\)|opacity:0|scale:0|scaleX\(0\))[^{}]*\}", css):
        for one in rule.split(","):
            if re.search(r"\.(?:ph|strip|stn|rec|demo:not|scene|band)\b", one) and "::after" not in one:
                assert one.strip().startswith(".js "), one                     # only hidden while a script is there to show it again
    # each photograph lies under a cover that is pushed aside: it is out of the way unless the script put it there, also where a browser doesn't know the newest properties
    cover, over = re.search(r"\.ph::after\{([^}]*)\}", css).group(1), [r for r in re.findall(r"([^{}]*\.ph[^{},]*::after)\{[^}]*transform:none", css)]
    assert "transform:translateX(100%)" in cover and "translate:" not in cover.replace("transform:", "") and [r.strip() for r in over] == [".js .ph:not(.in)::after"]
    assert "transition:transform" in re.search(r"\.js \.ph\.in::after\{([^}]*)\}", css).group(1)
    calm = css[css.index("@media(prefers-reduced-motion:reduce)"):]
    assert "animation:none!important;transition:none!important" in calm and ".film{overflow-x:auto!important}" in calm and ".ph::after{display:none}" in calm
    assert "aria-hidden" in re.search(r'<div class="solx-view"[^>]*>', (site / "index.html").read_text()).group(0)       # the list beside it says the same in words


@node
def test_the_plain_text_for_assistants_has_no_picture_lines(site):
    text = (site / "llms-full.txt").read_text()
    pages = text.split("URL: https://dotindot.in/picture-credits/")[0]
    assert "(Example: Reel, Friday 6 pm. Approved. The new brass lamp, 20 seconds)" in pages
    assert not [p["alt"] for p in PHOTOS.values() if p["alt"] in pages]


@node
def test_a_picture_that_has_gone_missing_gives_way_to_the_stock_photograph(site):
    tmp = _build({"photos": {"camera": {"image": "media/00000000-0000-0000-0000-000000000000.webp", "alt": "Gone"}, "unknown": {"image": "media/x.webp"}, "card": "nonsense", "phone": None}})
    try:
        home = (tmp / "dist" / "index.html").read_text()
        assert "/assets/photos/camera-s-" in home and "Gone" not in home and "/media/" not in home and "undefined" not in home
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_the_server_calls_them_pictures_with_any_version_of_python():
    """Python learnt WebP in version 3.13. Before that it depends on what else is installed, and an unknown file goes out as plain text."""
    code = ("import mimetypes; mimetypes.init([]); [mimetypes.types_map.pop(x, None) for x in ('.webp', '.woff2', '.avif', '.webmanifest')]; "
            "import web_static; print([mimetypes.guess_type('a' + x)[0] for x in ('.webp', '.woff2', '.avif', '.webmanifest')])")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend", capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "['image/webp', 'font/woff2', 'image/avif', 'application/manifest+json']", r.stdout + r.stderr


@own
def test_the_team_puts_its_own_pictures_on_the_website():
    from PIL import Image
    tmp = Path(tempfile.mkdtemp(prefix="photos-"))
    s = OwnServer("photos", WEBSITE_DIR=str(tmp / "dist"), WEBSITE_CONTENT_FILE=str(tmp / "content.json"), WEBSITE_MEDIA_DIR=str(tmp / "media")).start()
    try:
        h, home = s.login("boss"), tmp / "dist" / "index.html"
        up = lambda data, photo=True, who=h: requests.post(f"{s.api}/website/media{'?photo=true' if photo else ''}", headers={"Authorization": who["Authorization"]}, files={"file": ("x.jpg", data, "image/jpeg")}, timeout=60)  # noqa: E731
        put = lambda photos, who=h: requests.put(f"{s.api}/website-settings", headers=who, json={"photos": photos}, timeout=120)  # noqa: E731
        _ok(requests.post(f"{s.api}/website-publish", headers=h, timeout=120))
        seen = {p["key"]: p for p in _ok(requests.get(f"{s.api}/website", headers=h))["photos"]}
        assert set(seen) == set(PHOTOS) and seen["camera"]["own"] is None and {p["title"].lower() for p in seen["camera"]["pages"]} >= {"home page", "influencer marketing"}
        assert all((tmp / "dist" / p["thumb"].lstrip("/")).is_file() for p in seen.values())

        got = requests.get(s.api.removesuffix("/api") + seen["camera"]["thumb"], timeout=30)
        assert got.status_code == 200 and got.headers["content-type"] == "image/webp" and "max-age=31536000" in got.headers["cache-control"]       # its name changes with the picture

        # a phone held upright saves the picture lying down with a note: it is turned, made smaller, and gets a small version
        r = _ok(up(_picture(4000, 3000, turned=6)))
        big, small = tmp / r["path"], tmp / r["path"].replace(".webp", "-800.webp")
        with Image.open(big) as a, Image.open(small) as b:
            assert a.size == (1350, 1800) and b.size[0] == 800 and not a.getexif()
            assert a.convert("RGB").getpixel((1300, 900))[2] > 40 and a.convert("RGB").getpixel((100, 900))[0] > 150        # the dark strip is now on the right
        for bad, why in ((_picture(700, 500), "700 pixels wide"), (b"not a picture", "PNG, JPG or WebP")):
            x = up(bad)
            assert x.status_code == 400 and why in x.json()["detail"], x.text
        assert _ok(up(_picture(700, 500), photo=False))["width"] == 700                                                   # a logo may be small

        d = _ok(put({"camera": {"image": r["path"], "alt": "  Our  crew on a roof in Erode "}}))
        assert d["publish"]["status"] == "live"
        page = home.read_text()
        img = re.search(r'<img src="/media/[^>]+>', page).group(0)
        assert 'alt="Our crew on a roof in Erode"' in img and f'/{small.relative_to(tmp)} 800w' in img and "/assets/photos/camera-" not in page
        assert f"/{r['path']}" in (tmp / "dist" / "services" / "influencer-marketing" / "index.html").read_text()        # everywhere the first one was
        assert "Marco Xu" not in (tmp / "dist" / "picture-credits" / "index.html").read_text()
        mine = next(p for p in _ok(requests.get(f"{s.api}/website", headers=h))["photos"] if p["key"] == "camera")
        assert mine["own"] == {"image": r["path"], "alt": "Our crew on a roof in Erode"} and mine["pages"] and (tmp / "dist" / mine["thumb"].lstrip("/")).is_file()

        # other settings don't touch it, one picture doesn't touch another, and the first one comes back
        _ok(requests.put(f"{s.api}/website-settings", headers=h, json={"email": "hello@own.test"}, timeout=120))
        _ok(put({"phone": {"image": r["path"], "alt": ""}}))
        assert set(json.loads((tmp / "content.json").read_text())["photos"]) == {"camera", "phone"}
        _ok(put({"camera": {"image": ""}}))
        assert "/assets/photos/camera-s-" in home.read_text() and set(json.loads((tmp / "content.json").read_text())["photos"]) == {"phone"}

        for bad in ({"nobody": {"image": r["path"]}}, {"camera": {"image": "media/../../etc/passwd"}}, {"camera": {"image": "https://example.com/x.webp"}}, {"camera": {"image": "media/00000000-0000-0000-0000-000000000000.webp"}}):
            assert put(bad).status_code == 400, bad
        s.person("reader", "employee")
        reader = s.login("reader")
        assert put({"camera": {"image": ""}}, reader).status_code == 403 and up(_picture(1200, 900), who=reader).status_code == 403
    finally:
        s.stop()
        shutil.rmtree(tmp, ignore_errors=True)
