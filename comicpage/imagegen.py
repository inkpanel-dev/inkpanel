"""Batch image generation through any command-line tool, with resume.

The tool is described in the config as an argument list with placeholders
{prompt} {out} {size} {id}. Re-running the same command only does the missing work.
Create a file named STOP in the output folder to stop starting new jobs.
"""
import hashlib
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image


class ImageGenError(ValueError):
    pass


def _valid(path):
    try:
        with Image.open(path) as im:
            im.verify()
        return Path(path).stat().st_size > 0
    except Exception:
        return False


def run_jobs(jobs, out_dir, cfg, runner=subprocess.run, sleep=time.sleep):
    """jobs: [{"id","prompt","size":"1920x1080"}]. Returns {"done":[], "failed":{id:err}, "skipped":[]}."""
    cmd = cfg["image_command"]
    if not cmd:
        raise ImageGenError("config key image_command is empty; set it to your image tool's command line")
    if not any("{out}" in a for a in cmd):
        raise ImageGenError("image_command must contain the {out} placeholder")
    ids = [j.get("id") for j in jobs]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ImageGenError("every job needs a unique non-empty id")
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    state_f = out_dir / "state.json"
    state = json.loads(state_f.read_text()) if state_f.is_file() else {}
    lock = threading.Lock()
    res = {"done": [], "failed": {}, "skipped": []}

    def save():
        tmp = state_f.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1)); os.replace(tmp, state_f)

    def work(job):
        jid, out = job["id"], out_dir / (job["id"] + ".png")
        if out.is_file() and _valid(out):
            with lock:
                state.setdefault(jid, {})["status"] = "done"; save()
            res["done"].append(jid); return
        prompt = cfg["image_prompt_prefix"] + job["prompt"] + cfg["image_prompt_suffix"]
        argv = [a.format(prompt=prompt, out=str(out), size=job.get("size", "%dx%d" % tuple(cfg["canvas"])), id=jid) for a in cmd]
        attempts, waits, err = 0, 0, ""      # attempts count per run, so a re-run retries failures
        while attempts < cfg["image_max_attempts"]:
            if (out_dir / "STOP").exists():
                res["skipped"].append(jid); return
            try:
                r = runner(argv, capture_output=True, text=True, timeout=cfg["image_timeout_seconds"])
                code, err = r.returncode, (r.stderr or "")[-300:]
            except FileNotFoundError:
                raise ImageGenError(f"image tool not found: {argv[0]}")
            except subprocess.TimeoutExpired:
                code, err = -1, "timed out"
            if code == cfg["image_rate_limit_exit_code"] and waits < 3:
                waits += 1; sleep(30); continue            # rate limit: wait, does not use an attempt
            attempts += 1
            if code == 0 and out.is_file() and _valid(out):
                with lock:
                    state[jid] = {"status": "done", "attempts": attempts,
                                  "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}; save()
                res["done"].append(jid); return
            err = err or "tool exited %s without writing a valid image" % code
            with lock:
                state[jid] = {"status": "failed", "attempts": attempts, "error": err}; save()
        res["failed"][jid] = err

    with ThreadPoolExecutor(max_workers=max(1, cfg["image_parallel"])) as ex:
        list(ex.map(work, jobs))
    (out_dir / "manifest.json").write_text(json.dumps(
        {i: {"file": i + ".png"} for i in res["done"]}, indent=1, sort_keys=True))
    return res
