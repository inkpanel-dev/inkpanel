#!/usr/bin/env python3
"""Build a ~12 second demo video from nothing but generated colour blocks and sine beeps.

    python examples/make_demo.py [output_dir]      (default: ./demo-output)

No image or sound files are read; everything is drawn or synthesised here.
Writes demo.mp4 and preview.png into the output folder.
"""
import json
import math
import struct
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw

from comicpage.config import load_config
from comicpage.layout import Measurer, build_plan, check_plan
from comicpage.render import draw_state, render, states
from comicpage.timing import Clock, write_timing

SENTENCES = ["Every page starts with a plan.", "Boxes hold the pictures.", "Words arrive when they are spoken.",
             "Arrows show the next step.", "Then the page turns."]
BEEPS = [330, 392, 440, 523, 587]          # Hz, one tone per sentence
LENGTHS = [2.2, 2.0, 2.6, 2.4, 2.0]        # seconds


def make_beep(path, hz, secs, rate=22050):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        n = int(secs * rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * hz * i / rate) *
                                                      min(1, i / 800, (n - i) / 800))) for i in range(n)))


def make_block(path, color, shape, size=(900, 700)):
    im = Image.new("RGB", size, color); d = ImageDraw.Draw(im); w, h = size
    box = [w * .25, h * .25, w * .75, h * .75]
    if shape == "circle": d.ellipse(box, fill="#FFFFFF")
    elif shape == "square": d.rectangle(box, fill="#FFFFFF")
    else: d.polygon([(w * .5, h * .2), (w * .78, h * .78), (w * .22, h * .78)], fill="#FFFFFF")
    im.save(path)


def main(out="demo-output"):
    out = Path(out); (out / "images").mkdir(parents=True, exist_ok=True); (out / "audio").mkdir(exist_ok=True)
    for key, col, shape in [("A1", "#6C8EAD", "circle"), ("A2", "#C98B5B", "square"), ("B1", "#7FA37F", "tri"),
                            ("C1", "#B5788C", "circle"), ("C2", "#8C8CC9", "square"), ("C3", "#C9B458", "tri")]:
        make_block(out / "images" / f"{key}.png", col, shape)
    wavs = []
    for i, (hz, secs) in enumerate(zip(BEEPS, LENGTHS)):
        p = out / "audio" / f"s{i + 1}.wav"; make_beep(p, hz, secs); wavs.append(p)
    (out / "script.json").write_text(json.dumps([{"text": t} for t in SENTENCES]))
    write_timing(out / "script.json", wavs, out)
    cfg = load_config(None)
    spec = {"pages": [
        {"name": "intro", "layout": "big_cell_text", "start": "1", "cells": [{"key": "A1"}],
         "texts": [{"text": "A plan"}, {"text": "first", "at": "2:Boxes"}]},
        {"name": "boxes", "layout": "two_cells", "start": "2", "cells": [{"key": "A2"}, {"key": "B1", "at": "3:Words"}],
         "texts": ["Boxes", {"text": "Words", "at": "3:Words"}]},
        {"name": "steps", "layout": "flow_steps", "start": "4", "cells": [{"key": "C1"}, {"key": "C2"}, {"key": "C3"}],
         "texts": ["one", "two", "three"]},
        {"name": "end", "layout": "centered_text", "start": "5", "texts": ["The end"]}]}
    plan = build_plan(spec, Clock.load(out / "timing.json"), cfg, audio="narration.wav", image_dir="images")
    bad = check_plan(plan)
    if bad:
        raise SystemExit("layout problems:\n" + "\n".join(bad))
    (out / "plan.json").write_text(json.dumps(plan, indent=1))
    render(plan, out / "demo.mp4", base=out, work=out / "frames")
    st = [s for s in states(plan) if s[0] <= 6.6 < s[1]][0]
    draw_state(plan, plan["pages"][st[2]], st[0], st[3], out, Measurer(None)).save(out / "preview.png")
    print("wrote", out / "demo.mp4", "and", out / "preview.png")


if __name__ == "__main__":
    main(*sys.argv[1:2])
