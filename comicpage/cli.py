"""Command line: python -m comicpage <command> ..."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, load_config


def _j(p):
    p = Path(p)
    if not p.is_file():
        raise SystemExit(f"error: file not found: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"error: {p} is not valid JSON: {e}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="comicpage", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("-c", "--config", help="config JSON (see config.example.json)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("timing", help="join per-sentence WAVs, write timing.json")
    s.add_argument("script"); s.add_argument("wavs", nargs="+"); s.add_argument("-o", "--out", default="work")
    s = sp.add_parser("plan", help="layout spec + timing.json -> plan.json (and check it)")
    s.add_argument("spec"); s.add_argument("timing"); s.add_argument("-o", "--out", default="plan.json")
    s.add_argument("--image-dir", default="images")
    s = sp.add_parser("check", help="check a plan.json for layout problems")
    s.add_argument("plan")
    s = sp.add_parser("gen", help="generate images from jobs.json with the configured command (resumable)")
    s.add_argument("jobs"); s.add_argument("-o", "--out", default="images")
    s = sp.add_parser("cover", help="compose covers from cover.json")
    s.add_argument("spec")
    s = sp.add_parser("render", help="render plan.json to a video")
    s.add_argument("plan"); s.add_argument("-o", "--out", default="out.mp4")
    s.add_argument("--base", default=".", help="folder that plan paths are relative to")
    s.add_argument("--allow-missing", action="store_true")
    s = sp.add_parser("short", help="build a vertical short from whole sentences")
    s.add_argument("plan"); s.add_argument("timing"); s.add_argument("--segments", required=True)
    s.add_argument("--cover-hold", type=float, default=0.0); s.add_argument("-o", "--out", default="short")
    s.add_argument("--base", default=".")
    s = sp.add_parser("verify", help="check a rendered video")
    s.add_argument("video"); s.add_argument("plan")
    a = ap.parse_args(argv)
    try:
        cfg = load_config(a.config)
        return globals()["_" + a.cmd](a, cfg) or 0
    except (ConfigError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def _timing(a, cfg):
    from .timing import write_timing
    d = write_timing(a.script, a.wavs, a.out)
    print(f"{len(d['sentences'])} sentences, {d['duration']}s -> {a.out}/timing.json")


def _plan(a, cfg):
    from .layout import build_plan, check_plan
    from .timing import Clock
    clock = Clock.load(a.timing)
    plan = build_plan(_j(a.spec), clock, cfg, audio=str(Path(a.timing).parent.joinpath("narration.wav")), image_dir=a.image_dir)
    Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    bad = check_plan(plan)
    for b in bad:
        print("problem:", b, file=sys.stderr)
    print(f"{len(plan['pages'])} pages -> {a.out}")
    return 1 if bad else 0


def _check(a, cfg):
    from .layout import check_plan
    bad = check_plan(_j(a.plan))
    for b in bad:
        print("problem:", b)
    print("OK" if not bad else f"{len(bad)} problem(s)")
    return 1 if bad else 0


def _gen(a, cfg):
    from .imagegen import run_jobs
    r = run_jobs(_j(a.jobs), a.out, cfg)
    print(f"done {len(r['done'])}, failed {len(r['failed'])}, skipped {len(r['skipped'])}")
    for k, v in r["failed"].items():
        print(f"  failed {k}: {v}", file=sys.stderr)
    return 4 if r["failed"] else (7 if r["skipped"] else 0)


def _cover(a, cfg):
    from .cover import compose
    res, sheet = compose(a.spec, cfg)
    bad = 0
    for out, probs in res:
        print(("PROBLEM " if probs else "ok      ") + str(out) + ("  " + "; ".join(probs) if probs else "")); bad += bool(probs)
    print("overview:", sheet)
    return 1 if bad else 0


def _render(a, cfg):
    from .render import render
    out = render(_j(a.plan), a.out, a.base, a.allow_missing, cfg["ffmpeg"])
    print("wrote", out)


def _short(a, cfg):
    import subprocess
    from .render import render
    from .vertical import build_short, cut_audio, parse_segments
    plan, timing = _j(a.plan), _j(a.timing)
    segs = parse_segments(a.segments, len(timing["sentences"]))
    sp, cuts = build_short(plan, timing, segs, cfg, cover_hold=a.cover_hold)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    cut_audio(Path(a.base) / plan["audio"], cuts, out / "short.wav", a.cover_hold)
    sp["audio"] = "short.wav"
    (out / "short-plan.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1))
    silent = render(dict(sp, audio=None), out / "short-silent.mp4", a.base, False, cfg["ffmpeg"])
    subprocess.run([cfg["ffmpeg"], "-y", "-loglevel", "error", "-i", str(silent), "-i", str(out / "short.wav"),
                    "-c:v", "copy", "-c:a", "aac", "-shortest", str(out / "short.mp4")], check=True)
    print("wrote", out / "short.mp4", f"({sp['duration']}s)")


def _verify(a, cfg):
    from .verify import check_video
    plan = _j(a.plan); W, H = plan["canvas"]
    bad = check_video(a.video, W, H, plan["fps"], plan["duration"], ffmpeg=cfg["ffmpeg"], ffprobe=cfg["ffprobe"])
    for b in bad:
        print("problem:", b)
    print("PASS" if not bad else "FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
