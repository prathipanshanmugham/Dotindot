"""Charts for PDF reports, drawn as vectors with reportlab graphics (no extra packages).

One chart spec serves the app (frontend components/ReportChart.jsx) and the PDFs:

    {"type": "line" | "area" | "bar" | "stacked" | "hbar" | "bridge" | "donut" | "meters" | "heat",
     "title": "...", "sub": "...",                       # sub: one quiet line under the title
     "data": [{"name": "Jan 26", "<key>": 123, ...}],    # one row per category; None leaves a gap in a line
     "keys": ["value"], "names": {"value": "Label"},     # series, in fixed colour order
     "colors": {"key": "#hex"},                          # semantic colours (gained / lost); else the palette order
     "fmt": "money" | "pct" | "num",                     # how numbers read
     "wide": False}                                      # a full row instead of half

    bridge: data rows carry "kind": "total" | "up" | "down" (colours keyed by kind)
    meters: data rows {"name", "value" (0–max), "note"}; "max" (default 100)
    heat:   {"rows": [...], "cols": [...], "values": [[...]], "max": 100}

Look (the app's data-viz rules): thin marks with a rounded data end and a square baseline, 1.5 pt lines, hairline solid
grid, numbers labelled selectively (line ends, bar tips), a legend for two or more series, text in ink colours — never
the series colour. Colours: the validated categorical order shared with the app; one series uses the brand orange.
"""
import math
from typing import List, Optional

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Path, PolyLine, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

from export_engine import BOLD_FONT, FONT, RUPEE, inr

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
BRAND = "#F26B21"
INK, INK2, MUTED = "#111827", "#6B7280", "#9CA3AF"
GRID, AXIS = "#ECEEF1", "#C2C2C2"
BLUE_RAMP = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
TICK, LABEL = 6.6, 7.0        # font sizes (pt)


def hexc(h: str):
    return colors.HexColor(h)


def tint(h: str, a: float = 0.12):
    """The colour washed onto white (an area fill or a meter track)."""
    c = colors.HexColor(h)
    return colors.Color(1 - (1 - c.red) * a, 1 - (1 - c.green) * a, 1 - (1 - c.blue) * a)


def inr_short(v: float) -> str:
    a = abs(v)
    sign = "−" if v < 0 else ""
    if a >= 1e7:
        return f"{sign}{RUPEE}{a / 1e7:.{0 if a >= 1e8 else 1}f}Cr"
    if a >= 1e5:
        return f"{sign}{RUPEE}{a / 1e5:.{0 if a >= 1e6 else 1}f}L"
    if a >= 1e3:
        return f"{sign}{RUPEE}{a / 1e3:.0f}k"
    return f"{sign}{RUPEE}{a:.0f}"


def num_short(v: float) -> str:
    a = abs(v)
    sign = "−" if v < 0 else ""
    if a >= 1e6:
        return f"{sign}{a / 1e6:.1f}M"
    if a >= 1e4:
        return f"{sign}{a / 1e3:.0f}K"
    if a == int(a):
        return f"{sign}{int(a):,}"
    return f"{sign}{a:,.1f}"


def fmt(v, kind: str = "num", short: bool = True) -> str:
    if v is None:
        return "—"
    v = float(v)
    if kind == "money":
        return inr_short(v) if short else inr(v)
    if kind == "pct":
        return f"{v:.0f}%" if abs(v) >= 10 or v == int(v) else f"{v:.1f}%"
    return num_short(v)


def text_w(t: str, size: float = TICK, bold: bool = False) -> float:
    return stringWidth(t, BOLD_FONT if bold else FONT, size)


def clip(t: str, width: float, size: float = TICK) -> str:
    t = str(t or "")
    if text_w(t, size) <= width:
        return t
    while t and text_w(t + "…", size) > width:
        t = t[:-1]
    return (t + "…") if t else ""


def nice_ticks(lo: float, hi: float, n: int = 4) -> List[float]:
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    if hi - lo <= 0:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if (hi - lo) / step <= n:
            break
    start, end = math.floor(lo / step) * step, math.ceil(hi / step) * step
    out, v = [], start
    while v <= end + step * 1e-9:
        out.append(round(v, 10))
        v += step
    return out


def series_colors(spec: dict) -> dict:
    keys = spec.get("keys") or ["value"]
    given = spec.get("colors") or {}
    if len(keys) == 1:
        return {keys[0]: given.get(keys[0], BRAND)}
    return {k: given.get(k, SERIES[i % len(SERIES)]) for i, k in enumerate(keys)}


def label_of(spec: dict, k: str) -> str:
    return (spec.get("names") or {}).get(k) or k.replace("_", " ").capitalize()


K = 0.5523   # quarter circle as a cubic curve


def _bar(g: Group, x: float, y0: float, w: float, h: float, color, r: float = 2.2, rounded: bool = True):
    """A bar from the baseline y0 up (h > 0) or down (h < 0), one shape: rounded at the data end, square at the baseline."""
    if abs(h) < 0.05 or w <= 0:
        return
    hh = abs(h)
    r = min(r, w / 2, hh) if rounded else 0
    e = y0 + hh if h > 0 else y0 - hh          # the data end
    s = 1 if h > 0 else -1
    p = Path(fillColor=color, strokeColor=None, strokeWidth=0)
    p.moveTo(x, y0)
    p.lineTo(x, e - s * r)
    if r:
        p.curveTo(x, e - s * r + s * K * r, x + r - K * r, e, x + r, e)
    p.lineTo(x + w - r, e)
    if r:
        p.curveTo(x + w - r + K * r, e, x + w, e - s * r + s * K * r, x + w, e - s * r)
    p.lineTo(x + w, y0)
    p.closePath()
    g.add(p)


def _hbar_shape(g: Group, x: float, y: float, w: float, h: float, color, r: float = 2.2):
    """A horizontal bar from x to the right: square at the axis, rounded at the tip."""
    if w <= 0.05:
        return
    r = min(r, h / 2, w)
    p = Path(fillColor=color, strokeColor=None, strokeWidth=0)
    p.moveTo(x, y)
    p.lineTo(x + w - r, y)
    p.curveTo(x + w - r + K * r, y, x + w, y + r - K * r, x + w, y + r)
    p.lineTo(x + w, y + h - r)
    p.curveTo(x + w, y + h - r + K * r, x + w - r + K * r, y + h, x + w - r, y + h)
    p.lineTo(x, y + h)
    p.closePath()
    g.add(p)


def _legend(d: Drawing, items, y: float, x0: float = 0):
    """Swatch + name per series, wrapping onto a second line when needed."""
    x = x0
    for name, col in items:
        w = 7 + 3 + text_w(name, LABEL) + 10
        if x + w > d.width and x > x0:
            x, y = x0, y - 10
        d.add(Rect(x, y - 1, 7, 7, rx=1.5, ry=1.5, fillColor=hexc(col) if isinstance(col, str) else col, strokeColor=None))
        d.add(String(x + 10, y, name, fontName=FONT, fontSize=LABEL, fillColor=hexc(INK2)))
        x += w
    return y


def _legend_height(items, width: float) -> float:
    if len(items) < 2:
        return 0
    x, lines = 0, 1
    for name, _ in items:
        w = 7 + 3 + text_w(name, LABEL) + 10
        if x + w > width and x > 0:
            x, lines = 0, lines + 1
        x += w
    return 6 + lines * 10


def _y_axis(d: Drawing, ticks, kind, x0, x1, ymap):
    for t in ticks:
        y = ymap(t)
        d.add(Line(x0, y, x1, y, strokeColor=hexc(AXIS if t == 0 else GRID), strokeWidth=0.6 if t == 0 else 0.4))
        d.add(String(x0 - 3, y - 2.2, fmt(t, kind), fontName=FONT, fontSize=TICK, fillColor=hexc(INK2), textAnchor="end"))


def _x_labels(d: Drawing, names, xs, y, plot_w):
    if not names:
        return
    widest = max(text_w(str(n)) for n in names) + 4
    step = max(1, math.ceil(len(names) * widest / max(plot_w, 1)))
    last = len(names) - 1
    for i, (n, x) in enumerate(zip(names, xs)):
        if (last - i) % step == 0:
            d.add(String(x, y, clip(str(n), max(widest, plot_w / len(names) * step)), fontName=FONT, fontSize=TICK, fillColor=hexc(INK2), textAnchor="middle"))


def _empty(width, height, msg="No data for this period."):
    d = Drawing(width, max(40, height * 0.4))
    d.add(String(width / 2, d.height / 2, msg, fontName=FONT, fontSize=7.5, fillColor=hexc(MUTED), textAnchor="middle"))
    return d


def cartesian(spec: dict, width: float, height: float) -> Drawing:
    """line, area, bar (grouped), stacked (signed) — categories along x, one value axis."""
    data = spec.get("data") or []
    keys = spec.get("keys") or ["value"]
    kind = spec.get("fmt") or "num"
    typ = spec.get("type")
    cols = series_colors(spec)
    vals = [[row.get(k) for k in keys] for row in data]
    if not data or all(v in (None, 0) for r in vals for v in r):
        return _empty(width, height)
    if typ == "stacked":
        his = [sum(v for v in r if v and v > 0) for r in vals]
        los = [sum(v for v in r if v and v < 0) for r in vals]
        lo, hi = min(los + [0]), max(his + [0])
    else:
        flat = [v for r in vals for v in r if v is not None]
        lo, hi = min(flat + [0]), max(flat + [0])
    ticks = nice_ticks(lo, hi)
    legend = [(label_of(spec, k), cols[k]) for k in keys] if len(keys) > 1 else []
    leg_h = _legend_height(legend, width)
    left = max(text_w(fmt(t, kind)) for t in ticks) + 6
    end_label = typ in ("line", "area")
    right = 4
    if end_label:
        last_vals = [next((r[i] for r in reversed(vals) if r[i] is not None), None) for i in range(len(keys))]
        right = max([text_w(fmt(v, kind), LABEL, True) for v in last_vals if v is not None] + [0]) + 8
    top, bottom = 8, 12 + leg_h
    d = Drawing(width, height)
    pw, ph = width - left - right, height - top - bottom
    y0, y1 = bottom, bottom + ph
    tmin, tmax = ticks[0], ticks[-1]
    ymap = lambda v: y0 + (v - tmin) / (tmax - tmin) * ph  # noqa: E731
    _y_axis(d, ticks, kind, left, left + pw, ymap)
    n = len(data)
    slot = pw / n
    xs = [left + slot * (i + 0.5) for i in range(n)]
    base = ymap(0)

    if typ in ("bar", "stacked"):
        bw = min(slot * 0.55, 11) if typ == "stacked" else min(slot * 0.5, 10) if len(keys) == 1 else min(slot * 0.8 / len(keys) - 1.2, 8)
        for i, r in enumerate(vals):
            if typ == "stacked":
                up = down = 0.0
                pos = [(k, v) for k, v in zip(keys, r) if v and v > 0]
                neg = [(k, v) for k, v in zip(keys, r) if v and v < 0]
                for j, (k, v) in enumerate(pos):
                    ya, yb = ymap(up) + (0.8 if j else 0), ymap(up + v)
                    _bar(d, xs[i] - bw / 2, ya, bw, yb - ya, hexc(cols[k]), rounded=j == len(pos) - 1)
                    up += v
                for j, (k, v) in enumerate(neg):
                    ya, yb = ymap(down) - (0.8 if j else 0), ymap(down + v)
                    _bar(d, xs[i] - bw / 2, ya, bw, yb - ya, hexc(cols[k]), rounded=j == len(neg) - 1)
                    down += v
            else:
                total = bw * len(keys) + 1.2 * (len(keys) - 1)
                for j, (k, v) in enumerate(zip(keys, r)):
                    if v:
                        _bar(d, xs[i] - total / 2 + j * (bw + 1.2), base, bw, ymap(v) - base, hexc(cols[k]))
        if len(keys) == 1 and n <= 14:     # one series: the latest value and the peak, at the bar tips
            k = keys[0]
            got = [(i, r[0]) for i, r in enumerate(vals) if r[0]]
            if got:
                peak = max(got, key=lambda t: t[1])
                for i, v in {got[-1], peak}:
                    d.add(String(xs[i], ymap(v) + (3 if v >= 0 else -8), fmt(v, kind), fontName=BOLD_FONT, fontSize=LABEL - 0.6,
                                 fillColor=hexc(INK), textAnchor="middle"))
    else:
        ends = []
        for j, k in reversed(list(enumerate(keys))):     # the first series is drawn last, so it sits on top where lines meet
            col = hexc(cols[k])
            pts = [(xs[i], ymap(r[j])) if r[j] is not None else None for i, r in enumerate(vals)]
            runs, cur = [], []
            for p in pts:
                if p is None:
                    if cur:
                        runs.append(cur)
                    cur = []
                else:
                    cur.append(p)
            if cur:
                runs.append(cur)
            for run in runs:
                if typ == "area" and len(run) > 1:
                    d.add(Polygon([c for p in run for c in p] + [run[-1][0], base, run[0][0], base], fillColor=tint(cols[k], 0.13), strokeColor=None, strokeWidth=0))
                if len(run) > 1:
                    d.add(PolyLine([c for p in run for c in p], strokeColor=col, strokeWidth=1.5, strokeLineJoin=1, strokeLineCap=1, fillColor=None))
            if n <= 14 or typ == "line":
                for p in pts:
                    if p:
                        d.add(Circle(p[0], p[1], 2.3, fillColor=col, strokeColor=colors.white, strokeWidth=0.9))
            last = next(((i, r[j]) for i, r in reversed(list(enumerate(vals))) if r[j] is not None), None)
            if last:
                d.add(Circle(xs[last[0]], ymap(last[1]), 3, fillColor=col, strokeColor=colors.white, strokeWidth=1.1))
                ends.append((ymap(last[1]), xs[last[0]], fmt(last[1], kind)))
        ends.sort()
        shown = []
        for y, x, t in ends:        # end labels only where they sit well apart (never stacked)
            if all(abs(y - s) >= 9 for s in shown):
                d.add(String(x + 5, y - 2.4, t, fontName=BOLD_FONT, fontSize=LABEL - 0.4, fillColor=hexc(INK)))
                shown.append(y)
    _x_labels(d, [r.get("name", "") for r in data], xs, y0 - 9, pw)
    if legend:
        _legend(d, legend, 2 + leg_h - 10)
    return d


def hbar(spec: dict, width: float, height: Optional[float] = None) -> Drawing:
    rows = [r for r in (spec.get("data") or []) if r.get("value") is not None][:12]
    kind = spec.get("fmt") or "num"
    if not rows or all(not r["value"] for r in rows):
        return _empty(width, height or 80)
    col = hexc((spec.get("colors") or {}).get("value", BRAND))
    row_h = 15
    h = len(rows) * row_h + 4
    d = Drawing(width, h)
    lab_w = min(width * 0.38, max(text_w(str(r["name"]), LABEL) for r in rows) + 8)
    val_w = max(text_w(fmt(r["value"], kind), LABEL, True) for r in rows) + 6
    pw = width - lab_w - val_w
    mx = max(abs(r["value"]) for r in rows) or 1
    for i, r in enumerate(rows):
        y = h - (i + 1) * row_h + 3.5
        d.add(String(lab_w - 6, y + 1.2, clip(str(r["name"]), lab_w - 8, LABEL), fontName=FONT, fontSize=LABEL, fillColor=hexc(INK), textAnchor="end"))
        w = max(0.0, abs(r["value"]) / mx * pw)
        d.add(Line(lab_w, y - 2, lab_w, y + 9, strokeColor=hexc(AXIS), strokeWidth=0.5))
        _hbar_shape(d, lab_w, y, w, 7.5, col)
        d.add(String(lab_w + w + 4, y + 1.2, fmt(r["value"], kind), fontName=BOLD_FONT, fontSize=LABEL - 0.4, fillColor=hexc(INK)))
    return d


def bridge(spec: dict, width: float, height: float) -> Drawing:
    rows = spec.get("data") or []
    kind = spec.get("fmt") or "money"
    if not rows or all(not r.get("value") for r in rows):
        return _empty(width, height)
    cols = {"total": "#94A3B8", "up": "#2a78d6", "down": "#e34948", **(spec.get("colors") or {})}
    run, spans = 0.0, []
    for r in rows:
        v = float(r.get("value") or 0)
        if r.get("kind") == "total":
            spans.append((0.0, v))
            run = v
        else:
            spans.append((run, run + v))
            run += v
    lo, hi = min(min(a, b) for a, b in spans), max(max(a, b) for a, b in spans)
    ticks = nice_ticks(lo, hi)
    left = max(text_w(fmt(t, kind)) for t in ticks) + 6
    d = Drawing(width, height)
    top, bottom = 12, 12
    pw, ph = width - left - 4, height - top - bottom
    tmin, tmax = ticks[0], ticks[-1]
    ymap = lambda v: bottom + (v - tmin) / (tmax - tmin) * ph  # noqa: E731
    _y_axis(d, ticks, kind, left, left + pw, ymap)
    slot = pw / len(rows)
    bw = min(slot * 0.56, 22)
    xs = [left + slot * (i + 0.5) for i in range(len(rows))]
    for i, (r, (a, b)) in enumerate(zip(rows, spans)):
        k = r.get("kind") or "up"
        col = hexc(cols.get(k, BRAND))
        if k == "total":
            _bar(d, xs[i] - bw / 2, ymap(0), bw, ymap(b) - ymap(0), col)
        elif abs(b - a) > 0:
            ya, yb = ymap(min(a, b)), ymap(max(a, b))
            d.add(Rect(xs[i] - bw / 2, ya, bw, max(yb - ya, 0.6), rx=1.5, ry=1.5, fillColor=col, strokeColor=None))
        if i < len(rows) - 1:
            d.add(Line(xs[i] + bw / 2, ymap(b), xs[i + 1] - bw / 2, ymap(b), strokeColor=hexc(AXIS), strokeWidth=0.5))
        v = float(r.get("value") or 0)
        t = fmt(v, kind) if k == "total" else (("+" if v > 0 else "") + fmt(v, kind) if v else "0")
        d.add(String(xs[i], ymap(max(a, b)) + 3, t, fontName=BOLD_FONT, fontSize=LABEL - 0.6, fillColor=hexc(INK), textAnchor="middle"))
    _x_labels(d, [r.get("name", "") for r in rows], xs, 2, pw)
    return d


def segmented(spec: dict, width: float) -> Drawing:
    """A part-to-whole bar (what the app shows as a donut): up to six parts, the rest folded into Other."""
    rows = sorted([r for r in (spec.get("data") or []) if (r.get("value") or 0) > 0], key=lambda r: -r["value"])
    if not rows:
        return _empty(width, 60)
    if len(rows) > 6:
        rows = rows[:5] + [{"name": "Other", "value": sum(r["value"] for r in rows[5:])}]
    total = sum(r["value"] for r in rows)
    kind = spec.get("fmt") or "num"
    items = [(f"{r['name']} · {round(r['value'] / total * 100)}% ({fmt(r['value'], kind)})", SERIES[i]) for i, r in enumerate(rows)]
    leg_h = _legend_height(items, width) or 16
    h = 18 + 8 + leg_h
    d = Drawing(width, h)
    x, gap = 0.0, 1.5
    usable = width - gap * (len(rows) - 1)
    for i, r in enumerate(rows):
        w = r["value"] / total * usable
        d.add(Rect(x, h - 18, w, 14, rx=2.5 if w > 5 else 0, ry=2.5 if w > 5 else 0, fillColor=hexc(SERIES[i]), strokeColor=None))
        x += w + gap
    _legend(d, items, h - 18 - 12)
    return d


def meters(spec: dict, width: float) -> Drawing:
    """Progress toward a whole (retention, utilisation): name and value on one line, the bar, then a quiet note."""
    rows = spec.get("data") or []
    mx = float(spec.get("max") or 100)
    kind = spec.get("fmt") or "pct"
    row_h = 33
    d = Drawing(width, len(rows) * row_h)
    for i, r in enumerate(rows):
        top = d.height - i * row_h
        col = r.get("color") or BRAND
        v = r.get("value")
        d.add(String(0, top - 9, str(r.get("name", "")), fontName=BOLD_FONT, fontSize=7.4, fillColor=hexc(INK)))
        d.add(String(width, top - 9, fmt(v, kind), fontName=BOLD_FONT, fontSize=7.4, fillColor=hexc(INK), textAnchor="end"))
        d.add(Rect(0, top - 17.5, width, 5.5, rx=2.75, ry=2.75, fillColor=tint(col, 0.18), strokeColor=None))
        if v:
            d.add(Rect(0, top - 17.5, max(5.5, min(1.0, float(v) / mx) * width), 5.5, rx=2.75, ry=2.75, fillColor=hexc(col), strokeColor=None))
        if r.get("note"):
            d.add(String(0, top - 26.5, clip(str(r["note"]), width, 6.4), fontName=FONT, fontSize=6.4, fillColor=hexc(INK2)))
    return d


def heat(spec: dict, width: float) -> Drawing:
    rows, cols_, vals = spec.get("rows") or [], spec.get("cols") or [], spec.get("values") or []
    if not rows:
        return _empty(width, 60)
    mx = float(spec.get("max") or 100)
    lab_w = min(width * 0.3, max(text_w(str(r), LABEL) for r in rows) + 8)
    cw = (width - lab_w) / max(len(cols_), 1)
    rh = 15
    h = 14 + len(rows) * rh
    d = Drawing(width, h)
    for j, c in enumerate(cols_):
        d.add(String(lab_w + cw * (j + 0.5), h - 9, clip(str(c), cw - 2), fontName=FONT, fontSize=TICK, fillColor=hexc(INK2), textAnchor="middle"))
    for i, r in enumerate(rows):
        y = h - 14 - (i + 1) * rh
        d.add(String(lab_w - 6, y + 4.5, clip(str(r), lab_w - 8, LABEL), fontName=FONT, fontSize=LABEL, fillColor=hexc(INK), textAnchor="end"))
        for j in range(len(cols_)):
            v = vals[i][j] if i < len(vals) and j < len(vals[i]) else None
            x = lab_w + cw * j
            if v is None:
                d.add(Rect(x + 1, y + 1, cw - 2, rh - 2, rx=2, ry=2, fillColor=hexc("#F3F4F6"), strokeColor=None))
                d.add(String(x + cw / 2, y + 4.5, "—", fontName=FONT, fontSize=TICK, fillColor=hexc(MUTED), textAnchor="middle"))
                continue
            step = min(len(BLUE_RAMP) - 1, max(0, int(round(float(v) / mx * (len(BLUE_RAMP) - 1)))))
            d.add(Rect(x + 1, y + 1, cw - 2, rh - 2, rx=2, ry=2, fillColor=hexc(BLUE_RAMP[step]), strokeColor=None))
            d.add(String(x + cw / 2, y + 4.5, fmt(v, "num"), fontName=BOLD_FONT, fontSize=TICK + 0.2,
                         fillColor=colors.white if step >= 6 else hexc(INK), textAnchor="middle"))
    return d


def draw(spec: dict, width: float, height: float = 140) -> Drawing:
    t = spec.get("type")
    if t == "hbar":
        return hbar(spec, width)
    if t == "bridge":
        return bridge(spec, width, height)
    if t == "donut":
        return segmented(spec, width)
    if t == "meters":
        return meters(spec, width)
    if t == "heat":
        return heat(spec, width)
    return cartesian(spec, width, height)
