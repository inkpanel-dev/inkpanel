"""Page layouts and the plan checker.

A spec (JSON) lists pages; each page names a layout, image slots ("cells") and text lines.
`build_plan` turns it into a plan: absolute-time drawing operations on a fixed canvas.
"""
import json
import random
import zlib
from pathlib import Path

from PIL import ImageFont

from .config import hex_rgb
from .timing import Clock


class LayoutError(ValueError):
    pass


class Measurer:
    def __init__(self, font_path=None):
        self.font_path, self._c = font_path, {}

    def font(self, size):
        size = max(1, int(size))
        if size not in self._c:
            if self.font_path:
                if not Path(self.font_path).is_file():
                    raise LayoutError(f"font file not found: {self.font_path}")
                self._c[size] = ImageFont.truetype(self.font_path, size)
            else:
                self._c[size] = ImageFont.load_default(size=size)
        return self._c[size]

    def width(self, text, size):
        return self.font(size).getlength(text)


class Film:
    def __init__(self, clock, cfg):
        self.clock, self.cfg = clock, cfg
        self.W, self.H = cfg["canvas"]
        self.bottom = cfg["subtitle_top"]
        self.m = Measurer(cfg["font"])
        self.pages, self.cur = [], None

    # -- building blocks -------------------------------------------------
    def page(self, start, name):
        t = self.clock.when(start)
        if self.pages and t <= self.pages[-1]["start"]:
            raise LayoutError(f"page {name!r} starts at {t}s, not after the previous page ({self.pages[-1]['start']}s)")
        self.cur = {"name": name, "start": round(t, 3), "ops": []}
        self.pages.append(self.cur)

    def _at(self, a):
        return self.cur["start"] if a is None else round(max(self.clock.when(a), self.cur["start"]), 3)

    def cell(self, key, x, y, w, h, at=None, angle=0.0, note="", focus=(0.5, 0.5)):
        self.cur["ops"].append({"op": "cell", "key": key, "x": int(x), "y": int(y), "w": int(w), "h": int(h),
                                "at": self._at(at), "angle": round(angle, 2), "note": note, "focus": list(focus)})

    def text(self, text, cx, cy, max_w, max_h, at=None, color="ink", stroke=0):
        size = int(max_h)
        while size > 8 and self.m.width(text, size) > max_w:
            size -= 2
        w = self.m.width(text, size)
        self.cur["ops"].append({"op": "text", "text": text, "x": int(cx), "y": int(cy), "size": size, "w": int(w),
                                "color": color, "stroke": stroke, "at": self._at(at)})
        return size

    def underline(self, cx, y, w, at=None):
        self.cur["ops"].append({"op": "line", "x1": int(cx - w / 2), "y1": int(y), "x2": int(cx + w / 2), "y2": int(y - 6),
                                "at": self._at(at)})

    def arrow(self, x1, y1, x2, y2, at=None):
        self.cur["ops"].append({"op": "arrow", "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2), "at": self._at(at)})

    def plan(self, timing_audio=None, image_dir="images"):
        pages = self.pages
        for i, p in enumerate(pages):
            p["end"] = pages[i + 1]["start"] if i + 1 < len(pages) else round(self.clock.duration, 3)
        subs = []
        for i, (s, e) in enumerate(self.clock.spans):
            subs.append({"start": s, "end": e, "text": self.clock.texts[i]})
        return {"canvas": [self.W, self.H], "fps": self.cfg["fps"], "background": self.cfg["background"],
                "ink": self.cfg["ink"], "accent": self.cfg["accent"], "font": self.cfg["font"],
                "subtitle_top": self.bottom, "subtitle_size": self.cfg["subtitle_size"],
                "duration": round(self.clock.duration, 3), "audio": timing_audio, "image_dir": image_dir,
                "pages": pages, "subtitles": subs}


def _rng(name):
    return random.Random(zlib.crc32(name.encode("utf-8")))


def _col(page_spec, n):
    c = page_spec.get("cells", [])
    if len(c) < n:
        raise LayoutError(f"page {page_spec.get('name')!r}: layout {page_spec['layout']!r} needs {n} cell(s), got {len(c)}")
    return c


def _texts(spec):
    return [t if isinstance(t, dict) else {"text": t} for t in spec.get("texts", [])]


def _stack(F, texts, cx, top, bottom, width, first=160, rest=90):
    """Stack text lines from `top` downward inside [top, bottom]."""
    y = top
    for i, t in enumerate(texts):
        h = first if i == 0 else rest
        h = min(h, max(20, (bottom - y) / 1.3))
        y += h * 0.6
        if y + h * 0.6 > bottom:
            raise LayoutError(f"page {F.cur['name']!r}: too much text for the space (line {i + 1})")
        size = F.text(t["text"], cx, y, width, h, t.get("at"), "accent" if i == 0 else "ink")
        y += h * 0.6 + 24
    return y


def big_cell_text(F, s):
    """One large cell on one side, big text on the other. `mirror: true` swaps sides."""
    r, c, tx = _rng(s["name"]), _col(s, 1)[0], _texts(s)
    W, B = F.W, F.bottom
    w, h = int(W * r.uniform(.43, .48)), int(B * r.uniform(.74, .82))
    x = W - w - 40 if s.get("mirror") else 40
    y = r.randint(40, max(41, B - h - 60))
    F.cell(c["key"], x, y, w, h, c.get("at"), r.uniform(-3, 3), c.get("note", ""))
    lo, hi = (40, x - 40) if s.get("mirror") else (x + w + 40, W - 40)
    _stack(F, tx, (lo + hi) / 2, y + 40, B - 20, hi - lo - 20)


def two_cells(F, s):
    r, cs, tx = _rng(s["name"]), _col(s, 2), _texts(s)
    W, B = F.W, F.bottom
    h, wa = int(B * .6), int(W * r.uniform(.45, .5))
    wb = W - 120 - wa
    for i, (c, w, x) in enumerate(zip(cs, (wa, wb), (40, W - 40 - wb))):
        F.cell(c["key"], x, 60, w, h, c.get("at"), (3 if i == 0 else -3) * r.uniform(.4, 1), c.get("note", ""))
        if i < len(tx):
            F.text(tx[i]["text"], x + w / 2, 60 + h + 80, w - 60, 100, tx[i].get("at"), "accent" if i == 0 else "ink")


def three_cells(F, s):
    r, cs, tx = _rng(s["name"]), _col(s, 3), _texts(s)
    W, B = F.W, F.bottom
    w, h = int((W - 160) / 3), int(B * .55)
    for i, c in enumerate(cs[:3]):
        x = 40 + i * (w + 40)
        F.cell(c["key"], x, 50 + r.randint(0, 40), w, h, c.get("at"), r.uniform(-3, 3), c.get("note", ""))
        if i < len(tx):
            F.text(tx[i]["text"], x + w / 2, 50 + 40 + h + 80, w - 40, 90, tx[i].get("at"))


def full_bleed(F, s):
    """One image fills the page; a title sits on it (drawn with a white outline)."""
    c, tx = _col(s, 1)[0], _texts(s)
    F.cell(c["key"], 40, 20, F.W - 80, F.bottom - 40, c.get("at"), 0, c.get("note", ""))
    y = 140
    for i, t in enumerate(tx[:2]):
        F.text(t["text"], F.W * .3, y, F.W * .5, 150 if i == 0 else 90, t.get("at"), "accent" if i == 0 else "ink", stroke=7)
        y += 150


def centered_text(F, s):
    tx = _texts(s)
    if not tx:
        raise LayoutError(f"page {s.get('name')!r}: centered_text needs at least one text line")
    n = len(tx)
    hs = [260 if (n == 1 or i == n - 1) else 130 for i in range(n)]
    y = F.bottom / 2 - sum(h * 1.2 + 10 for h in hs) / 2
    for i, t in enumerate(tx):
        h = hs[i]
        y += h * .6
        F.text(t["text"], F.W / 2, y, F.W - 300, h, t.get("at"), "accent" if i == n - 1 else "ink")
        if i == n - 1:
            F.underline(F.W / 2, y + h * .6, min(F.W - 300, F.m.width(t["text"], h)), t.get("at"))
        y += h * .6 + 10


def flow_steps(F, s):
    """2 to 5 cells in a row with an arrow between each pair and one word under each."""
    cs, tx = _col(s, 2), _texts(s)
    n = min(len(cs), 5)
    gap, W, B = 70, F.W, F.bottom
    w = int((W - 80 - gap * (n - 1)) / n)
    h = int(B * .58)
    for i, c in enumerate(cs[:n]):
        x = 40 + i * (w + gap)
        F.cell(c["key"], x, 70, w, h, c.get("at"), 0, c.get("note", ""))
        if i:
            F.arrow(x - gap + 8, 70 + h // 2, x - 8, 70 + h // 2, c.get("at"))
        if i < len(tx):
            F.text(tx[i]["text"], x + w / 2, 70 + h + 90, w - 30, 100, tx[i].get("at"))


LAYOUTS = {f.__name__: f for f in (big_cell_text, two_cells, three_cells, full_bleed, centered_text, flow_steps)}


def build_plan(spec, clock, cfg, audio=None, image_dir="images"):
    F = Film(clock, cfg)
    for s in spec["pages"]:
        for k in ("name", "layout", "start"):
            if k not in s:
                raise LayoutError(f"a page is missing {k!r}: {json.dumps(s)[:80]}")
        if s["layout"] not in LAYOUTS:
            raise LayoutError(f"unknown layout {s['layout']!r}; available: {', '.join(LAYOUTS)}")
        F.page(s["start"], s["name"])
        LAYOUTS[s["layout"]](F, s)
    return F.plan(audio, image_dir)


def _bbox(op, m):
    if op["op"] == "cell":
        return op["x"], op["y"], op["x"] + op["w"], op["y"] + op["h"]
    if op["op"] == "text":
        w, h = op["w"], op["size"]
        return op["x"] - w / 2, op["y"] - h * .6, op["x"] + w / 2, op["y"] + h * .6
    xs, ys = (op["x1"], op["x2"]), (op["y1"], op["y2"])
    return min(xs), min(ys), max(xs), max(ys)


def check_plan(plan):
    """Return a list of problems (empty = fine): out of canvas, in the subtitle zone, text overlapping text."""
    W, H, B = plan["canvas"][0], plan["canvas"][1], plan["subtitle_top"]
    bad = []
    for p in plan["pages"]:
        texts = []
        for op in p["ops"]:
            x0, y0, x1, y1 = _bbox(op, None)
            tag = f"page {p['name']!r} {op['op']}" + (f" {op.get('text') or op.get('key')!r}" if op["op"] != "arrow" and op["op"] != "line" else "")
            if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                bad.append(f"{tag}: outside the canvas ({x0:.0f},{y0:.0f})-({x1:.0f},{y1:.0f})")
            elif y1 > B and op["op"] in ("cell", "text"):
                bad.append(f"{tag}: reaches into the subtitle zone (bottom {y1:.0f} > {B})")
            if op["op"] == "text":
                texts.append((tag, (x0, y0, x1, y1)))
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, b = texts[i][1], texts[j][1]
                if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    bad.append(f"{texts[i][0]} overlaps {texts[j][0]}")
    return bad
