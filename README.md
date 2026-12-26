# inkpanel

The Python module inside is called `comicpage`.

Turn a storyboard (image slots) and narration audio into a comic-page style video: tilted picture panels, big words that appear exactly when they are spoken, subtitles at the bottom.

![sample page](docs/sample.png)

*One frame from the bundled demo, which is built from generated colour blocks and sine beeps only.*

## What it does

- **Timing** – joins one WAV file per sentence, records each sentence's start and end, and lets you anchor things to a sentence (`3`) or a word in it (`3:word`). Word times inside a sentence are spread evenly, so they are approximate.
- **Layouts** – six page layouts (`big_cell_text`, `two_cells`, `three_cells`, `full_bleed`, `centered_text`, `flow_steps`) written as plain JSON. Small seeded variations keep pages from looking identical.
- **Plan check** – flags anything outside the canvas, inside the subtitle zone, or text overlapping text, before you render.
- **Batch image generation** – calls any command-line image tool in parallel, skips images that already exist, retries failures, waits on rate limits, stops when a `STOP` file appears, and can be re-run to continue.
- **Render** – draws frames with Pillow and encodes with ffmpeg (H.264 + AAC).
- **Covers** – puts text on base images at several aspect ratios, reports text that is cut off or overlapping, writes an overview sheet.
- **Vertical short** – builds a 1080x1920 clip from whole sentences (it never starts mid-sentence), with a length limit and a limit on how long a cover may be held.
- **Verify** – checks size, frame rate, duration, audio and black frames of a finished video.

It does not generate pictures or speech itself. You bring an image tool (any command that writes an image file) and your own narration.

## Install

Needs Python 3.9+, [Pillow](https://pypi.org/project/Pillow/) 10.1+ and `ffmpeg`/`ffprobe` on your PATH.

```bash
pip install -r requirements.txt
```

No packaging step; run from the repository folder with `python -m comicpage`.

## Try it (about 12 seconds of video, no input files)

```bash
python examples/make_demo.py demo-output
python -m comicpage verify demo-output/demo.mp4 demo-output/plan.json
```

This draws six colour-block images, synthesises five beeps, lays out four pages, and writes `demo-output/demo.mp4` (1920x1080, 25 fps, about 12 seconds) plus `preview.png`.

## Use it on your own material

1. Copy `config.example.json`, edit it (canvas, colours, font file, image command) and pass it with `-c`. Unknown keys are rejected so typos show up.
2. Write `script.json`: `[{"text": "First sentence."}, ...]` and record one WAV per sentence (same format for all).
3. `python -m comicpage timing script.json s1.wav s2.wav ... -o work` writes `work/timing.json` and `work/narration.wav`.
4. Write a layout spec, for example:
   ```json
   {"pages": [
     {"name": "intro", "layout": "big_cell_text", "start": "1",
      "cells": [{"key": "A1"}],
      "texts": ["Big line", {"text": "late line", "at": "2:Second"}]}
   ]}
   ```
   `python -m comicpage plan spec.json work/timing.json -o work/plan.json --image-dir images`
5. List image jobs (`[{"id": "A1", "prompt": "...", "size": "1920x1080"}]`) and run `python -m comicpage -c config.json gen jobs.json -o images`. Images are saved as `images/<id>.png`; a cell with key `A1` uses `A1.png`.
6. `python -m comicpage render work/plan.json -o out.mp4 --base .` (use `--allow-missing` to draw empty slots while images are still coming).
7. Optional: `cover`, `short --segments 1-2,10-18`, `verify`.

`python -m comicpage --help` lists every command.

## Limits

- Tested only on macOS with Python 3.12, Pillow 13 and a recent ffmpeg. Linux and Windows are untested.
- The built-in font covers Latin text only; for other scripts set `"font"` to a font file you are allowed to use.
- Things appear with a hard cut; there are no fades or motion.
- The vertical short shows the first picture of each page in a square and a caption below; it is deliberately simple.
- Image generation is only as good as the command you plug in; the tool never inspects picture content.

## Tests

```bash
python -m unittest discover -s tests
```

## License

MIT. See `LICENSE`.
