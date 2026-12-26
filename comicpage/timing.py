"""Narration timing: join per-sentence WAV files and answer "when is this word spoken?".

Sentence times come from the real WAV lengths. Inside a sentence the characters are
spread evenly, which is an approximation; pass your own per-character times if you have them.
"""
import json
import wave
from pathlib import Path


class TimingError(ValueError):
    pass


def concat_wavs(files, out_path, gap=0.25):
    """Concatenate WAV files with `gap` seconds of silence between them.
    Returns [[start, end], ...] in seconds, one entry per input file."""
    files = [Path(f) for f in files]
    if not files:
        raise TimingError("no audio files given")
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        raise TimingError("audio file(s) not found: " + ", ".join(missing))
    spans, params, pos = [], None, 0.0
    with wave.open(str(out_path), "wb") as out:
        for i, f in enumerate(files):
            with wave.open(str(f), "rb") as w:
                p = (w.getnchannels(), w.getsampwidth(), w.getframerate())
                if params is None:
                    params = p
                    out.setnchannels(p[0]); out.setsampwidth(p[1]); out.setframerate(p[2])
                elif p != params:
                    raise TimingError(f"{f.name} has format {p}, expected {params}; convert all files to one format")
                if i:
                    out.writeframes(b"\x00" * (int(gap * params[2]) * params[0] * params[1]))
                    pos += int(gap * params[2]) / params[2]
                n = w.getnframes()
                out.writeframes(w.readframes(n))
                dur = n / params[2]
                spans.append([round(pos, 3), round(pos + dur, 3)])
                pos += dur
    return spans


def write_timing(script_path, wav_files, out_dir, gap=0.25):
    """script.json is a list of {"text": ...}; one WAV per sentence, same order."""
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    texts = [r["text"] if isinstance(r, dict) else str(r) for r in script]
    if len(texts) != len(wav_files):
        raise TimingError(f"script has {len(texts)} sentences but {len(wav_files)} audio files were given")
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    spans = concat_wavs(wav_files, out_dir / "narration.wav", gap)
    data = {"audio": "narration.wav", "duration": spans[-1][1], "sentences": spans, "texts": texts}
    (out_dir / "timing.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return data


class Clock:
    """Resolve anchors to seconds.

    anchor forms: 12.5 (seconds, float) | 3 (sentence 3 start) | "3" | "3:word" | (anchor, offset_seconds)
    """

    def __init__(self, timing):
        self.spans, self.texts, self.duration = timing["sentences"], timing["texts"], timing["duration"]

    @classmethod
    def load(cls, path):
        p = Path(path)
        if not p.is_file():
            raise TimingError(f"timing file not found: {p} (run the `timing` command first)")
        return cls(json.loads(p.read_text(encoding="utf-8")))

    def when(self, a):
        if isinstance(a, (tuple, list)):
            return round(self.when(a[0]) + float(a[1]), 3)
        if isinstance(a, float):
            return a
        if isinstance(a, int):
            return self._start(a)
        if isinstance(a, str):
            if ":" in a:
                n, word = a.split(":", 1)
                return self._word(int(n), word)
            return self._start(int(a))
        raise TimingError(f"cannot read anchor {a!r}")

    def _start(self, n):
        if not 1 <= n <= len(self.spans):
            raise TimingError(f"sentence {n} does not exist (1..{len(self.spans)})")
        return self.spans[n - 1][0]

    def _word(self, n, word):
        s, e = self.spans[n - 1] if 1 <= n <= len(self.spans) else self._start(n)
        text = "".join(self.texts[n - 1].split())
        w = "".join(word.split())
        i = text.find(w)
        if i < 0:
            raise TimingError(f"anchor {n}:{word!r} not found in sentence {n}: {self.texts[n - 1]!r}")
        return round(s + (e - s) * i / len(text), 3)
