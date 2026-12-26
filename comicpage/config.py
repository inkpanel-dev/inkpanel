"""Configuration loading. Everything that varies between users lives in one JSON file."""
import json
from pathlib import Path

DEFAULTS = {
    "canvas": [1920, 1080],
    "fps": 25,
    "background": "#F6F1E7",
    "ink": "#253B39",
    "accent": "#B53828",
    "font": None,                 # path to a .ttf/.otf; null uses Pillow's built-in font
    "subtitle_top": 870,          # nothing but subtitles may be drawn below this y
    "subtitle_size": 44,
    "image_command": [],          # e.g. ["my-image-cli", "--prompt", "{prompt}", "--out", "{out}", "--size", "{size}"]
    "image_parallel": 4,
    "image_max_attempts": 2,
    "image_timeout_seconds": 600,
    "image_rate_limit_exit_code": 75,
    "image_prompt_prefix": "",
    "image_prompt_suffix": "",
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffprobe",
    "short_max_seconds": 179,
    "short_cover_hold_max_seconds": 2.0,
}


class ConfigError(ValueError):
    pass


def load_config(path=None):
    """Load a config file on top of DEFAULTS. Unknown keys are rejected so typos are noticed."""
    cfg = dict(DEFAULTS)
    if path:
        p = Path(path)
        if not p.is_file():
            raise ConfigError(f"config file not found: {p}")
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ConfigError(f"config file is not valid JSON ({p}): {e}")
        unknown = sorted(k for k in user if k not in DEFAULTS and not k.startswith("_"))
        if unknown:
            raise ConfigError("unknown config keys: " + ", ".join(unknown))
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
    w, h = cfg["canvas"]
    if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
        raise ConfigError("canvas must be [width, height] in pixels")
    if not 0 < cfg["subtitle_top"] < h:
        raise ConfigError("subtitle_top must be inside the canvas height")
    return cfg


def hex_rgb(s):
    s = s.lstrip("#")
    if len(s) != 6:
        raise ConfigError(f"colour must look like #RRGGBB, got {s!r}")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
