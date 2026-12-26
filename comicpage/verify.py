"""Final video checks using ffprobe/ffmpeg: size, frame rate, duration, audio, black frames."""
import json
import re
import subprocess


class VerifyError(RuntimeError):
    pass


def probe(path, ffprobe="ffprobe"):
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                           capture_output=True, text=True)
    except FileNotFoundError:
        raise VerifyError(f"ffprobe not found ({ffprobe})")
    if r.returncode or not r.stdout.strip():
        raise VerifyError(f"cannot read video file: {path}")
    return json.loads(r.stdout)


def check_video(path, width, height, fps, duration, tol=0.3, ffmpeg="ffmpeg", ffprobe="ffprobe"):
    """Return a list of problems; empty means the file looks right."""
    info = probe(path, ffprobe); bad = []
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not v:
        return ["no video stream"]
    if (v["width"], v["height"]) != (width, height):
        bad.append(f"size is {v['width']}x{v['height']}, expected {width}x{height}")
    a, b = v["avg_frame_rate"].split("/")
    if b != "0" and abs(int(a) / int(b) - fps) > 0.05:
        bad.append(f"frame rate is {int(a) / int(b):.2f}, expected {fps}")
    d = float(info["format"]["duration"])
    if abs(d - duration) > tol:
        bad.append(f"duration is {d:.2f}s, expected {duration:.2f}s")
    if not any(s["codec_type"] == "audio" for s in info["streams"]):
        bad.append("no audio stream")
    r = subprocess.run([ffmpeg, "-i", str(path), "-vf", "blackdetect=d=0.04:pix_th=0.05", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    for m in re.finditer(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr):
        bad.append(f"black frames from {m[1]}s to {m[2]}s")
    return bad
