"""Render a short terminal-style GIF from real reaper-sandbox runs: each command, its output line by line, then
optionally a screenshot the run took. Used by .github/workflows/demo-media.yml; needs Pillow.

One command and its log:

    python tools/demo_gif.py --cmd "reaper-sandbox jsfx broken.jsfx --shot broken" --log run.log \
        --shot shots/broken.png --caption "..." --out docs/media/broken-jsfx.gif

Several commands, recorded by tools/record_tape.py:

    python tools/demo_gif.py --tape tape.json --title "..." --shot shot.png --caption "..." --out demo.gif
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 540
BG, FG, DIM = (22, 24, 28), (220, 223, 228), (130, 136, 146)
GREEN, RED, YELLOW = (110, 200, 130), (240, 100, 100), (230, 190, 100)
PAD, LINE = 28, 22
MAX_LINES = (H - 2 * PAD - 40) // LINE


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = ["DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"]
    dirs = ["/usr/share/fonts/truetype/dejavu/", ""]
    for d in dirs:
        for n in names:
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                pass
    return ImageFont.load_default(size)


MONO, MONO_B = font(15), font(15, True)


def colour(line: str):
    if re.search(r"\bFAIL\b|error|never ran", line):
        return RED
    if re.search(r"\bPASS\b|correctly failed", line):
        return GREEN
    if line.startswith("[summary]"):
        return YELLOW
    if line.startswith("["):
        return DIM
    return FG


def wrap(line: str, width: int) -> list[str]:
    out = []
    while len(line) > width:
        cut = line.rfind(" ", 0, width)
        cut = cut if cut > width // 2 else width
        out.append(line[:cut])
        line = "    " + line[cut:].lstrip()
    out.append(line)
    return out


def terminal(rows: list[tuple[str, tuple, bool]], title: str = "") -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for i, c in enumerate([(240, 95, 87), (250, 190, 70), (90, 200, 90)]):
        d.ellipse((PAD + i * 20, 14, PAD + i * 20 + 11, 25), fill=c)
    if title:
        d.text((PAD + 72, 11), title, font=MONO, fill=DIM)
    y = 44
    for text, c, bold in rows[-MAX_LINES:]:
        if bold:  # a command line: green prompt, bright command
            d.text((PAD, y), "$ ", font=MONO_B, fill=GREEN)
            d.text((PAD + 20, y), text, font=MONO_B, fill=FG)
        else:
            d.text((PAD, y), text, font=MONO, fill=c)
        y += LINE
    return img


def shot_frame(shot: Path, caption: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    s = Image.open(shot).convert("RGB")
    scale = min((W - 2 * PAD) / s.width, (H - 2 * PAD - 48) / s.height, 1.4)
    s = s.resize((round(s.width * scale), round(s.height * scale)), Image.Resampling.LANCZOS)
    x, y = (W - s.width) // 2, (H - s.height - 40) // 2
    d.rectangle((x - 2, y - 2, x + s.width + 1, y + s.height + 1), outline=RED, width=2)
    img.paste(s, (x, y))
    tw = d.textlength(caption, font=MONO_B)
    d.text(((W - tw) // 2, y + s.height + 20), caption, font=MONO_B, fill=FG)
    return img


def play(steps: list[tuple[str, str]], title: str) -> tuple[list[Image.Image], list[int]]:
    chars = (W - 2 * PAD) // int(MONO.getlength("m"))
    frames, durs, rows = [], [], []
    for n, (cmd, out) in enumerate(steps):
        cmd_rows = wrap(cmd, chars - 2)
        for k in range(0, len(cmd) + 1, 3):  # type the command
            typed = wrap(cmd[:k] + "_", chars - 2)
            frames.append(terminal(rows + [(t, FG, True) for t in typed], title))
            durs.append(40)
        rows += [(t, FG, True) for t in cmd_rows]
        frames.append(terminal(rows, title))
        durs.append(500)
        raw = [re.sub(r"\x1b\[[0-9;]*m", "", ln.rstrip()).expandtabs(4) for ln in out.splitlines()]
        for ln in raw:  # output, one line at a time
            for w in wrap(ln, chars):
                rows.append((w, colour(ln.strip()), False))
                frames.append(terminal(rows, title))
                durs.append(900 if rows[-1][1] == RED and not w.startswith("    ") else 120)
        durs[-1] = 1800 if n < len(steps) - 1 else 3000
        if n < len(steps) - 1:
            rows.append(("", FG, False))
    return frames, durs


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--cmd", default="")
    p.add_argument("--log", default="")
    p.add_argument("--tape", default="", help="JSON list of {cmd, output} from tools/record_tape.py")
    p.add_argument("--title", default="", help="text in the window's title bar")
    p.add_argument("--shot", default="")
    p.add_argument("--caption", default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    if a.tape:
        steps = [(s["cmd"], s["output"]) for s in json.loads(Path(a.tape).read_text())]
    else:
        steps = [(a.cmd, Path(a.log).read_text(errors="replace"))]
    frames, durs = play(steps, a.title)
    if a.shot and Path(a.shot).exists():
        frames.append(shot_frame(Path(a.shot), a.caption))
        durs.append(4000)

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=durs, loop=0, optimize=True, disposal=1)
    print(f"{a.out}: {len(frames)} frames, {Path(a.out).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
