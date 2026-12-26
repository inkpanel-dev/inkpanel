# inkpanel

里面的 Python 模块叫 `comicpage`。

把分镜（图片格子）和配音拼成漫画页风格的视频：略微倾斜的图片格、念到哪个词才出现的大字、底部字幕。

![样例页面](docs/sample.png)

*上图取自自带的样例，样例只用程序画的色块和合成的提示音。*

## 能做什么

- **对时间**：把每句一个的 WAV 接起来，记下每句起止，可以把东西挂在某一句（`3`）或某句里的某个词（`3:word`）上。句内词的时间是平均分的，只是估计。
- **版式**：六种页面版式（`big_cell_text`、`two_cells`、`three_cells`、`full_bleed`、`centered_text`、`flow_steps`），用普通 JSON 描述。用页名做种子，页与页之间略有错落。
- **排版检查**：渲染前查出画布外、压到字幕区、字压字。
- **分批并行出图**：调用任意命令行出图工具，已有的图不重画、失败重试、遇到限流等一等、放一个 `STOP` 文件就不再开新的，重新运行即接着做。
- **渲染**：用 Pillow 画帧，用 ffmpeg 编码（H.264 + AAC）。
- **封面**：在底图上按多种画幅排字，字被切掉或叠在一起会报出来，并出一张总览。
- **竖版短片**：按整句剪出 1080x1920 短片（不会从半句话开始），有总长上限和封面停留上限。
- **成片检查**：查尺寸、帧率、时长、有无声音、有无黑帧。

它自己不生成图片和语音，出图工具（任何能写出图片文件的命令）和配音要自己准备。

## 安装

需要 Python 3.9 以上、[Pillow](https://pypi.org/project/Pillow/) 10.1 以上，以及 PATH 里有 `ffmpeg` / `ffprobe`。

```bash
pip install -r requirements.txt
```

不用打包，在仓库目录里 `python -m comicpage` 运行。

## 先跑样例（约 12 秒视频，不需要任何素材）

```bash
python examples/make_demo.py demo-output
python -m comicpage verify demo-output/demo.mp4 demo-output/plan.json
```

它会画六张色块图、合成五段提示音、排四页，写出 `demo-output/demo.mp4`（1920x1080、25 帧、约 12 秒）和 `preview.png`。

## 用在自己的素材上

1. 复制 `config.example.json` 改好（画布、颜色、字体文件、出图命令），用 `-c` 传入。写错的键名会被拒绝。
2. 写 `script.json`：`[{"text": "第一句。"}, ...]`，每句录一个 WAV（格式一致）。
3. `python -m comicpage timing script.json s1.wav s2.wav ... -o work` 生成 `work/timing.json` 和 `work/narration.wav`。
4. 写版式文件，例如：
   ```json
   {"pages": [
     {"name": "intro", "layout": "big_cell_text", "start": "1",
      "cells": [{"key": "A1"}],
      "texts": ["大字", {"text": "晚一点出现的字", "at": "2:词"}]}
   ]}
   ```
   `python -m comicpage plan spec.json work/timing.json -o work/plan.json --image-dir images`
5. 列出出图任务（`[{"id": "A1", "prompt": "...", "size": "1920x1080"}]`），运行 `python -m comicpage -c config.json gen jobs.json -o images`。图存成 `images/<id>.png`，键为 `A1` 的格子用 `A1.png`。
6. `python -m comicpage render work/plan.json -o out.mp4 --base .`（图还没齐时加 `--allow-missing`，会画空格子）。
7. 可选：`cover`、`short --segments 1-2,10-18`、`verify`。

`python -m comicpage --help` 列出全部命令。

## 限制

- 只在 macOS、Python 3.12、Pillow 13 和较新的 ffmpeg 上测过，Linux 和 Windows 没测。
- 自带字体只含拉丁字母；写中文等文字请把 `"font"` 设成你有权使用的字体文件。
- 东西是直接出现，没有淡入和运动。
- 竖版短片只是每页第一张图放在方框里、下面配字幕，做得很简单。
- 出图好坏取决于你接入的命令，本工具不检查图的内容。

## 测试

```bash
python -m unittest discover -s tests
```

## 许可证

MIT，见 `LICENSE`。
