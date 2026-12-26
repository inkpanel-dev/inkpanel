"""Vertical short (default 1080x1920) built from whole sentences of the long film.

Segments are sentence ranges like "1-2,10-18" (1-based, inclusive), so a short never starts
mid-sentence. The result is a new plan: every page that overlaps a segment contributes its first
image, shown in the upper square, with the current sentence as a large caption below.
"""
import wave
from pathlib import Path


class ShortError(ValueError):
    pass


def parse_segments(text, n_sentences):
    segs = []
    for part in text.split(","):
        a, _, b = part.strip().partition("-")
        try:
            a, b = int(a), int(b or a)
        except ValueError:
            raise ShortError(f"cannot read segment {part!r}; use e.g. 1-2,10-18")
        if not 1 <= a <= b <= n_sentences:
            raise ShortError(f"segment {part!r} is outside 1..{n_sentences}")
        segs.append((a, b))
    return segs


def build_short(plan, timing, segments, cfg, size=(1080, 1920), cover_hold=0.0):
    maxs, maxh = cfg["short_max_seconds"], cfg["short_cover_hold_max_seconds"]
    if cover_hold > maxh:
        raise ShortError(f"cover hold {cover_hold}s is longer than the allowed {maxh}s")
    spans, texts = timing["sentences"], timing["texts"]
    total = cover_hold + sum(spans[b - 1][1] - spans[a - 1][0] for a, b in segments)
    if total > maxs:
        raise ShortError(f"short would be {total:.1f}s, longer than the limit of {maxs}s")
    W, H = size
    pages, subs, cuts, t0 = [], [], [], cover_hold
    first_img = lambda p: next((o["key"] for o in p["ops"] if o["op"] == "cell"), None)
    for a, b in segments:
        s0, s1 = spans[a - 1][0], spans[b - 1][1]
        cuts.append((s0, s1))
        for p in plan["pages"]:
            lo, hi = max(p["start"], s0), min(p["end"], s1)
            key = first_img(p)
            if hi <= lo or key is None:
                continue
            st = round(t0 + lo - s0, 3)
            if pages and st <= pages[-1]["start"]:
                continue
            pages.append({"name": p["name"], "start": st, "end": round(t0 + hi - s0, 3), "ops": [
                {"op": "cell", "key": key, "x": 30, "y": 120, "w": W - 60, "h": W - 60, "at": st, "angle": 0, "note": "", "focus": [.5, .5]}]})
        for i in range(a, b + 1):
            subs.append({"start": round(t0 + spans[i - 1][0] - s0, 3), "end": round(t0 + spans[i - 1][1] - s0, 3), "text": texts[i - 1]})
        t0 += s1 - s0
    if not pages:
        raise ShortError("the chosen sentences contain no pages with images")
    pages[0]["start"] = 0.0
    for i in range(len(pages) - 1):
        pages[i]["end"] = pages[i + 1]["start"]
    pages[-1]["end"] = round(total, 3)
    out = dict(plan, canvas=[W, H], duration=round(total, 3), pages=pages, subtitles=subs,
               subtitle_top=W + 120, subtitle_size=54, audio="short.wav")
    return out, cuts


def cut_audio(src, cuts, out, lead_silence=0.0):
    """Write the chosen time ranges of a WAV file back to back."""
    with wave.open(str(src), "rb") as w, wave.open(str(out), "wb") as o:
        o.setparams(w.getparams()); rate = w.getframerate(); fs = w.getsampwidth() * w.getnchannels()
        if lead_silence:
            o.writeframes(b"\x00" * int(lead_silence * rate) * fs)
        for s, e in cuts:
            w.setpos(int(s * rate)); o.writeframes(w.readframes(int((e - s) * rate)))
