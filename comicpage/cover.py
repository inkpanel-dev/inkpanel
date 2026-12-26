"""Cover composer: put lines of text on base images at several aspect ratios and check nothing is cut off.

cover.json:
{"lines": ["First line", "Second line"], "accent_lines": [2], "logo": null,
 "images": [{"base": "base.png", "size": [1920, 1080], "out": "cover-16x9.png",
             "font_sizes": [100, 90], "x": 72, "y": 250, "line_spacing": 1.18}]}
Relative paths are relative to the folder that holds cover.json.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .config import hex_rgb
from .layout import Measurer


class CoverError(ValueError):
    pass


def compose(spec_path, cfg):
    spec_path = Path(spec_path)
    if not spec_path.is_file():
        raise CoverError(f"cover spec not found: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8")); base = spec_path.parent
    rel = lambda p: Path(p) if Path(p).is_absolute() else base / p
    m, ink, acc = Measurer(cfg["font"]), hex_rgb(cfg["ink"]), hex_rgb(cfg["accent"])
    results, tiles = [], []
    for g in spec["images"]:
        src = rel(g["base"])
        if not src.is_file():
            raise CoverError(f"cover base image not found: {src}")
        W, H = g["size"]
        im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS); d = ImageDraw.Draw(im)
        problems, y, last = [], g["y"], 0
        if spec.get("logo"):
            lg = Image.open(rel(spec["logo"])).convert("RGBA"); lw = g.get("logo_width", 300)
            lg = lg.resize((lw, round(lg.height * lw / lg.width))); ly = int(H * .05)
            im.paste(lg, (g["x"], ly), lg); last = ly + lg.height
        for i, line in enumerate(g.get("lines", spec["lines"])):
            size = g["font_sizes"][min(i, len(g["font_sizes"]) - 1)]
            red = (i + 1) in spec.get("accent_lines", [])
            f = m.font(size); box = d.textbbox((g["x"], y), line, font=f)
            if box[0] < 8 or box[2] > W - 8 or box[3] > H - 8:
                problems.append(f"line {i + 1} {line!r} runs outside the image (right {box[2]}/{W}, bottom {box[3]}/{H})")
            if box[1] < last - 4:
                problems.append(f"line {i + 1} {line!r} overlaps the line above by {last - box[1]:.0f}px")
            d.text((g["x"], y), line, font=f, fill=acc if red else ink); last = box[3]
            y += int(size * g.get("line_spacing", 1.18))
        out = rel(g["out"]); out.parent.mkdir(parents=True, exist_ok=True); im.save(out)
        results.append((out, problems)); tiles.append(im)
    h = 480
    t = [i.resize((round(i.width * h / i.height), h)) for i in tiles]
    sheet = Image.new("RGB", (sum(i.width for i in t) + 12 * (len(t) + 1), h + 24), (90, 90, 90)); x = 12
    for i in t:
        sheet.paste(i, (x, 12)); x += i.width + 12
    sheet_path = base / "cover-overview.jpg"; sheet.save(sheet_path, quality=88)
    return results, sheet_path
