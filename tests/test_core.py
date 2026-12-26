import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image

from comicpage.config import load_config, ConfigError
from comicpage.imagegen import run_jobs, ImageGenError
from comicpage.layout import build_plan, check_plan, LayoutError
from comicpage.render import missing_images, render, RenderError, states
from comicpage.timing import Clock, TimingError, write_timing
from comicpage.vertical import build_short, parse_segments, ShortError
import wave


ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def beep(path, secs, rate=8000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"\x01\x00" * int(rate * secs))


def make_timing(tmp, texts=("Hello there world.", "Second sentence here."), secs=(2, 2)):
    tmp = Path(tmp)
    (tmp / "script.json").write_text(json.dumps([{"text": t} for t in texts]))
    wavs = []
    for i, s in enumerate(secs):
        p = tmp / f"{i}.wav"; beep(p, s); wavs.append(p)
    write_timing(tmp / "script.json", wavs, tmp)
    return Clock.load(tmp / "timing.json")


class TimingTests(unittest.TestCase):
    def test_times_match_audio_length(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_timing(d)
            self.assertEqual(c.spans[0], [0.0, 2.0])
            self.assertAlmostEqual(c.spans[1][0], 2.25, places=2)   # 2s + 0.25s gap
            self.assertAlmostEqual(c.duration, 4.25, places=2)
            self.assertGreater(c.when("1:world"), c.when("1:Hello"))
            self.assertEqual(c.when(2), c.spans[1][0])

    def test_bad_anchor_is_explained(self):
        with tempfile.TemporaryDirectory() as d:
            c = make_timing(d)
            with self.assertRaises(TimingError) as e:
                c.when("1:nothere")
            self.assertIn("not found in sentence 1", str(e.exception))
            with self.assertRaises(TimingError):
                c.when(9)

    def test_missing_audio_and_count_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "s.json").write_text('[{"text":"a"}]')
            with self.assertRaises(TimingError) as e:
                write_timing(Path(d) / "s.json", [Path(d) / "nope.wav"], d)
            self.assertIn("not found", str(e.exception))
            beep(Path(d) / "a.wav", 1)
            with self.assertRaises(TimingError):
                write_timing(Path(d) / "s.json", [Path(d) / "a.wav", Path(d) / "a.wav"], d)


class LayoutTests(unittest.TestCase):
    def plan(self, d, spec):
        return build_plan(spec, make_timing(d), load_config(None))

    def spec(self, layout="big_cell_text", **kw):
        p = {"name": "p1", "layout": layout, "start": "1", "cells": [{"key": "A"}, {"key": "B"}], "texts": ["Big", "small"]}
        p.update(kw)
        return {"pages": [p]}

    def test_all_layouts_stay_inside_canvas_and_above_subtitles(self):
        with tempfile.TemporaryDirectory() as d:
            for lay in ("big_cell_text", "two_cells", "full_bleed", "centered_text", "flow_steps"):
                for name in ("a", "b", "c", "d"):
                    s = self.spec(lay, name=name)
                    self.assertEqual(check_plan(self.plan(d, s)), [], (lay, name))
            s = self.spec("three_cells", cells=[{"key": "A"}, {"key": "B"}, {"key": "C"}])
            self.assertEqual(check_plan(self.plan(d, s)), [])

    def test_checker_flags_overflow_and_subtitle_zone(self):
        with tempfile.TemporaryDirectory() as d:
            plan = self.plan(d, self.spec())
            plan["pages"][0]["ops"][0]["x"] = 1800
            plan["pages"][0]["ops"][0]["y"] = 800
            msgs = " ".join(check_plan(plan))
            self.assertIn("outside the canvas", msgs)

    def test_too_much_text_and_unknown_layout(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(LayoutError) as e:
                self.plan(d, self.spec(texts=["x"] * 12))
            self.assertIn("too much text", str(e.exception))
            with self.assertRaises(LayoutError) as e:
                self.plan(d, self.spec("nope"))
            self.assertIn("available", str(e.exception))
            with self.assertRaises(LayoutError):
                self.plan(d, self.spec("two_cells", cells=[{"key": "A"}]))


class RenderTests(unittest.TestCase):
    def test_missing_images_reported_clearly(self):
        with tempfile.TemporaryDirectory() as d:
            clock = make_timing(d)
            plan = build_plan({"pages": [{"name": "p", "layout": "big_cell_text", "start": "1", "cells": [{"key": "Q9"}], "texts": ["x"]}]}, clock, load_config(None))
            self.assertEqual(missing_images(plan, d), ["Q9"])
            with self.assertRaises(RenderError) as e:
                render(plan, Path(d) / "o.mp4", d)
            self.assertIn("Q9", str(e.exception))

    def test_states_cover_whole_duration_without_gaps(self):
        with tempfile.TemporaryDirectory() as d:
            clock = make_timing(d)
            plan = build_plan({"pages": [{"name": "p", "layout": "big_cell_text", "start": "1", "cells": [{"key": "A"}], "texts": ["x", {"text": "y", "at": "2:Second"}]}]}, clock, load_config(None))
            st = states(plan)
            self.assertEqual(st[0][0], 0.0)
            self.assertAlmostEqual(st[-1][1], plan["duration"], places=2)
            for a, b in zip(st, st[1:]):
                self.assertAlmostEqual(a[1], b[0], places=3)


class ImageGenTests(unittest.TestCase):
    def tool(self, d, fail_ids=()):
        """A fake image tool: a tiny Python script that writes a PNG, or fails for chosen ids."""
        p = Path(d) / "fake_tool.py"
        p.write_text("import sys\nfrom PIL import Image\nout, jid = sys.argv[1], sys.argv[2]\n"
                     "if jid in %r: sys.exit(1)\nImage.new('RGB',(8,8),'red').save(out)\n" % (list(fail_ids),))
        return [sys.executable, str(p), "{out}", "{id}"]

    def test_resume_skips_finished_and_retries_failures(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "img"
            cfg = dict(load_config(None), image_command=self.tool(d, fail_ids=["b"]), image_parallel=2, image_max_attempts=2)
            jobs = [{"id": "a", "prompt": "x"}, {"id": "b", "prompt": "y"}]
            r = run_jobs(jobs, out, cfg)
            self.assertEqual(r["done"], ["a"]); self.assertIn("b", r["failed"])
            self.assertEqual(json.loads((out / "state.json").read_text())["b"]["attempts"], 2)
            mtime = (out / "a.png").stat().st_mtime_ns
            cfg["image_command"] = self.tool(d)               # tool is fixed; run the same command again
            r = run_jobs(jobs, out, cfg)
            self.assertEqual(sorted(r["done"]), ["a", "b"]); self.assertEqual(r["failed"], {})
            self.assertEqual((out / "a.png").stat().st_mtime_ns, mtime)   # a was not drawn again

    def test_stop_file_and_bad_config(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "img"; out.mkdir(); (out / "STOP").write_text("")
            cfg = dict(load_config(None), image_command=self.tool(d))
            r = run_jobs([{"id": "a", "prompt": "x"}], out, cfg)
            self.assertEqual(r["skipped"], ["a"]); self.assertFalse((out / "a.png").exists())
            with self.assertRaises(ImageGenError):
                run_jobs([{"id": "a", "prompt": "x"}], out, load_config(None))
            with self.assertRaises(ImageGenError):
                run_jobs([{"id": "a", "prompt": "x"}, {"id": "a", "prompt": "y"}], out, cfg)


class ShortTests(unittest.TestCase):
    def test_short_uses_whole_sentences_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            clock = make_timing(d)
            cfg = load_config(None)
            plan = build_plan({"pages": [{"name": "p", "layout": "big_cell_text", "start": "1", "cells": [{"key": "A"}], "texts": ["x"]}]}, clock, cfg)
            timing = json.loads((Path(d) / "timing.json").read_text())
            sp, cuts = build_short(plan, timing, parse_segments("2-2", 2), cfg)
            self.assertEqual(cuts[0][0], timing["sentences"][1][0])      # starts exactly at a sentence start
            self.assertEqual(sp["pages"][0]["start"], 0.0)
            self.assertEqual(sp["canvas"], [1080, 1920])
            with self.assertRaises(ShortError):
                parse_segments("3-4", 2)
            with self.assertRaises(ShortError):
                build_short(plan, timing, [(1, 2)], dict(cfg, short_max_seconds=1))
            with self.assertRaises(ShortError):
                build_short(plan, timing, [(1, 1)], cfg, cover_hold=5)


class ConfigTests(unittest.TestCase):
    def test_unknown_key_and_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"; p.write_text('{"fontt": 1}')
            with self.assertRaises(ConfigError) as e:
                load_config(p)
            self.assertIn("fontt", str(e.exception))
            with self.assertRaises(ConfigError):
                load_config(Path(d) / "none.json")

    def test_example_config_loads(self):
        load_config(Path(__file__).resolve().parent.parent / "config.example.json")


@unittest.skipUnless(subprocess.run(["which", "ffmpeg"], capture_output=True).returncode == 0, "ffmpeg not installed")
class EndToEnd(unittest.TestCase):
    def test_demo_makes_a_valid_video(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(__file__).resolve().parent.parent
            r = subprocess.run([sys.executable, str(root / "examples" / "make_demo.py"), d], capture_output=True, text=True, env=ENV)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([sys.executable, "-m", "comicpage", "verify", f"{d}/demo.mp4", f"{d}/plan.json"],
                               capture_output=True, text=True, cwd=root, env=ENV)
            self.assertIn("PASS", r.stdout, r.stdout)


if __name__ == "__main__":
    unittest.main()
