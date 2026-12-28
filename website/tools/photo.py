"""Prepare a photograph for the website: crop it round the part that matters, give it the light and colour of the others,
and save it in the sizes the pages ask for (assets/photos), with an entry in src/photos.json.

    python3 website/tools/photo.py KEY FILE --by "Name" --link https://… --alt "What the picture shows" --at 0.5,0.4 [--zoom 1.2] [--wide 0.5,0.6]

--at      the middle of the cut, from the left and from the top; --zoom goes closer
--keep    "40% 30%": what stays in view where a page shows less than the whole cut
--wide    adds the wide cut for a band across the page, with a middle of its own; --wide-zoom goes closer
--light   0.1 makes it brighter; --colour 0.6 takes back a colour cast

Needs Pillow and OpenCV; the website itself needs neither. Only use pictures you may use: your own, or stock with a licence for commercial
sites. Name the photographer: the page "Picture credits" lists everyone.
"""
import argparse, json, math, pathlib
import cv2
import numpy as np
from PIL import Image, ImageOps

SITE = pathlib.Path(__file__).resolve().parent.parent
OUT, LIST = SITE / "assets/photos", SITE / "src/photos.json"
CUTS = {"s": (6 / 5, (480, 800, 1200), 64), "w": (12 / 5, (800, 1400, 2000), 62)}   # shape, widths, quality


def load(path):
    im = ImageOps.exif_transpose(Image.open(path))
    icc = im.info.get("icc_profile")
    if icc:
        import io
        from PIL import ImageCms
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception:
            pass
    return np.asarray(im.convert("RGB"))[:, :, ::-1].copy()


def cut(im, ratio, at, zoom):
    h, w = im.shape[:2]
    cw, ch = (w, w / ratio) if w / h < ratio else (h * ratio, h)
    cw, ch = cw / zoom, ch / zoom
    x = min(max(at[0] * w - cw / 2, 0), w - cw)
    y = min(max(at[1] * h - ch / 2, 0), h - ch)
    return im[int(y):int(y + ch), int(x):int(x + cw)]


def grade(im, light=0.0, colour=1.0):
    """One light for all: calmer greens, shadows a little towards the navy of the site, dark pictures a little brighter."""
    grey = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    mean = float(grey.mean()) / 255
    gamma = min(max(math.log(0.5) / math.log(max(min(mean, 0.9), 0.05)), 0.80), 1.06) - light
    ramp = np.arange(256) / 255
    tone = ramp ** gamma
    tone = tone + 0.045 * np.sin((tone - 0.5) * 2 * math.pi) * 0.9          # a slight s-curve
    im = cv2.LUT(im, np.clip(tone * 255, 0, 255).astype(np.uint8))
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    hue = np.arange(256)
    calm = np.full(256, 0.94)
    calm[(hue >= 34) & (hue <= 88)] = 0.74                                   # greens
    calm[(hue >= 25) & (hue < 34)] = 0.86
    factor = cv2.LUT(hsv[:, :, 0], np.clip(calm * colour * 255, 0, 255).astype(np.uint8))
    hsv[:, :, 1] = cv2.multiply(hsv[:, :, 1], factor, scale=1 / 255)
    im = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    lum = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    depth = cv2.LUT(lum, np.clip((1 - np.arange(256) / 105) * 0.20 * 255, 0, 255).astype(np.uint8))
    for c, v in enumerate((58, 32, 16)):                                     # navy #10203a in b, g, r
        ch = im[:, :, c]
        up = cv2.multiply(cv2.subtract(np.full_like(ch, v), ch), depth, scale=1 / 255)
        im[:, :, c] = cv2.add(ch, up)
    return im


def save(im, key, kind, widths, quality):
    h, w = im.shape[:2]
    done = []
    for want in widths:
        if done and want > w * 1.08:
            break
        nw = min(want, w)
        small = cv2.resize(im, (nw, round(h * nw / w)), interpolation=cv2.INTER_AREA) if nw != w else im
        soft = cv2.GaussianBlur(small, (0, 0), 0.9)
        small = cv2.addWeighted(small, 1.22, soft, -0.22, 0)
        Image.fromarray(small[:, :, ::-1]).save(OUT / f"{key}-{kind}-{nw}.webp", quality=quality, method=6)
        done.append([nw, small.shape[0]])
    return done


def add(key, path, by, link, alt, at=(0.5, 0.5), zoom=1.0, wide=None, wide_zoom=1.0, light=0.0, keep="50% 50%", colour=1.0):
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob(f"{key}-[sw]-*.webp"):
        old.unlink()
    im = grade(load(path), light, colour)
    sizes = {"s": save(cut(im, CUTS["s"][0], at, zoom), key, "s", *CUTS["s"][1:])}
    if wide:
        sizes["w"] = save(cut(im, CUTS["w"][0], wide, wide_zoom), key, "w", *CUTS["w"][1:])
    b, g, r = (int(x) for x in cv2.resize(cut(im, CUTS["s"][0], at, zoom), (1, 1), interpolation=cv2.INTER_AREA)[0, 0])
    data = json.loads(LIST.read_text("utf8")) if LIST.exists() else {}
    data[key] = {"by": by, "link": link, "alt": alt, "at": keep, "tone": f"#{r:02x}{g:02x}{b:02x}", **sizes}
    LIST.write_text("{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(data.items())) + "\n}\n", "utf8")
    return data[key]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key"); p.add_argument("file"); p.add_argument("--by", required=True); p.add_argument("--link", default="")
    p.add_argument("--alt", required=True); p.add_argument("--at", default="0.5,0.5"); p.add_argument("--zoom", type=float, default=1.0)
    p.add_argument("--keep", default="50% 50%"); p.add_argument("--wide", default=""); p.add_argument("--wide-zoom", type=float, default=1.0); p.add_argument("--light", type=float, default=0.0); p.add_argument("--colour", type=float, default=1.0)
    a = p.parse_args()
    pair = lambda s: tuple(float(x) for x in s.split(",")) if s else None
    print(json.dumps(add(a.key, a.file, a.by, a.link, a.alt, pair(a.at), a.zoom, pair(a.wide), a.wide_zoom, a.light, a.keep, a.colour), ensure_ascii=False))
