"""Render a plan to frames with Pillow and encode with ffmpeg.

Only the distinct "states" of the video are drawn (a state changes when something appears
or a subtitle changes); ffmpeg's concat demuxer holds each one for the right number of frames.
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from .config import hex_rgb
from .layout import Measurer


class RenderError(RuntimeError):
    pass


def find_image(image_dir, key):
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        p = Path(image_dir) / (key + ext)
        if p.is_file():
            return p
    return None


def missing_images(plan, base=Path(".")):
    d = Path(base) / plan["image_dir"]
    keys = sorted({op["key"] for p in plan["pages"] for op in p["ops"] if op["op"] == "cell"})
    return [k for k in keys if find_image(d, k) is None]


def _fit(img, w, h, focus):
    s = max(w / img.width, h / img.height)
    im = img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x = round((im.width - w) * focus[0]); y = round((im.height - h) * focus[1])
    return im.crop((x, y, x + w, y + h))


def _draw_cell(canvas, op, plan, base, m):
    w, h, b = op["w"], op["h"], 8
    tile = Image.new("RGB", (w, h), "white")
    p = find_image(Path(base) / plan["image_dir"], op["key"])
    if p:
        tile.paste(_fit(Image.open(p).convert("RGB"), w - 2 * b, h - 2 * b, op["focus"]), (b, b))
    else:                                    # empty slot: shows where an image will go
        d = ImageDraw.Draw(tile)
        d.rectangle([b, b, w - b, h - b], fill="#E8E2D6", outline="#9A9285", width=3)
        d.text((b + 16, b + 16), op["key"] + ("  " + op["note"] if op["note"] else ""), fill="#6B655A", font=m.font(28))
    rgba = tile.convert("RGBA")
    if op["angle"]:
        rgba = rgba.rotate(op["angle"], expand=True, resample=Image.BICUBIC)
    cx, cy = op["x"] + w / 2, op["y"] + h / 2
    canvas.paste(rgba, (round(cx - rgba.width / 2), round(cy - rgba.height / 2)), rgba)


def _wrap(text, width, size, m):
    words, lines, cur = (text.split(" ") if " " in text else list(text)), [], ""
    sep = " " if " " in text else ""
    for w in words:
        t = (cur + sep + w) if cur else w
        if m.width(t, size) <= width or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    return lines + [cur] if cur else lines


def draw_state(plan, page, t, sub, base, m):
    W, H = plan["canvas"]
    colors = {"ink": plan["ink"], "accent": plan["accent"]}
    im = Image.new("RGBA", (W, H), plan["background"])
    d = ImageDraw.Draw(im)
    for op in page["ops"]:
        if op["at"] > t + 1e-6:
            continue
        k = op["op"]
        if k == "cell":
            _draw_cell(im, op, plan, base, m)
        elif k == "text":
            d.text((op["x"], op["y"]), op["text"], font=m.font(op["size"]), fill=colors.get(op["color"], op["color"]), anchor="mm",
                   stroke_width=op["stroke"], stroke_fill="white")
        elif k == "line":
            d.line([(op["x1"], op["y1"]), (op["x2"], op["y2"])], fill=colors["accent"], width=7)
        elif k == "arrow":
            x1, y1, x2, y2 = op["x1"], op["y1"], op["x2"], op["y2"]
            d.line([(x1, y1), (x2, y2)], fill=colors["accent"], width=7)
            d.polygon([(x2, y2), (x2 - 22, y2 - 14), (x2 - 22, y2 + 14)] if x2 >= x1 else [(x2, y2), (x2 + 22, y2 - 14), (x2 + 22, y2 + 14)], fill=colors["accent"])
    if sub:
        size = plan["subtitle_size"]
        lines = _wrap(sub, W - 200, size, m)[:3]
        y = plan["subtitle_top"] + (H - plan["subtitle_top"]) / 2 - (len(lines) - 1) * size * .6
        for ln in lines:
            d.text((W / 2, y), ln, font=m.font(size), fill=colors["ink"], anchor="mm", stroke_width=4, stroke_fill="white")
            y += size * 1.2
    return im.convert("RGB")


def states(plan):
    """[(start, end, page_index, subtitle_text_or_None)] covering the whole duration."""
    out = []
    for pi, p in enumerate(plan["pages"]):
        cuts = {p["start"]} | {op["at"] for op in p["ops"] if p["start"] <= op["at"] < p["end"]}
        cuts |= {s["start"] for s in plan["subtitles"] if p["start"] <= s["start"] < p["end"]}
        cuts |= {s["end"] for s in plan["subtitles"] if p["start"] < s["end"] < p["end"]}
        cuts = sorted(cuts) + [p["end"]]
        for a, b in zip(cuts, cuts[1:]):
            sub = next((s["text"] for s in plan["subtitles"] if s["start"] <= a < s["end"]), None)
            out.append((a, b, pi, sub))
    return out


def render(plan, out_path, base=".", allow_missing=False, ffmpeg="ffmpeg", work=None):
    miss = missing_images(plan, base)
    if miss and not allow_missing:
        raise RenderError("missing image(s) in %s: %s (generate them, or pass --allow-missing to draw empty slots)"
                          % (Path(base) / plan["image_dir"], ", ".join(miss)))
    fps = plan["fps"]
    audio = Path(base) / plan["audio"] if plan.get("audio") else None
    if audio and not audio.is_file():
        raise RenderError(f"audio file not found: {audio}")
    m = Measurer(plan.get("font"))
    work = Path(work).resolve() if work else Path(tempfile.mkdtemp(prefix="comicpage-"))
    work.mkdir(parents=True, exist_ok=True)
    lines, prev_f, n = [], 0, 0
    for a, b, pi, sub in states(plan):
        fa, fb = round(a * fps), round(b * fps)
        if fb <= fa:
            continue
        f = work / f"s{n:05d}.png"; n += 1
        draw_state(plan, plan["pages"][pi], a, sub, base, m).save(f)
        lines.append(f"file '{f}'\nduration {(fb - fa) / fps:.6f}\n")
        prev_f = f
    if not lines:
        raise RenderError("nothing to render (plan has no pages)")
    lines.append(f"file '{prev_f}'\n")
    lst = work / "list.txt"; lst.write_text("".join(lines))
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-r", str(fps), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", f"{plan['duration']:.3f}"]
    cmd += ["-c:a", "aac", "-b:a", "160k"] if audio else ["-an"]
    cmd += [str(out_path)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise RenderError(f"ffmpeg not found ({ffmpeg}); install it or set \"ffmpeg\" in the config")
    if r.returncode:
        raise RenderError("ffmpeg failed: " + r.stderr.strip()[-400:])
    return Path(out_path)
