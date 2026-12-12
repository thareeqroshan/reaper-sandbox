"""Render a short terminal-style GIF from a reaper-sandbox run: the command, its output line by line, then the
REAPER window screenshot it took. Used by .github/workflows/demo-gif.yml; needs Pillow.

    python tools/demo_gif.py --cmd "reaper-sandbox jsfx broken.jsfx --shot broken" --log run.log \
        --shot shots/broken.png --caption "..." --out docs/media/broken-jsfx.gif
"""

from __future__ import annotations

import argparse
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


def terminal(cmd: str, lines: list[str], cursor: bool) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for i, c in enumerate([(240, 95, 87), (250, 190, 70), (90, 200, 90)]):
        d.ellipse((PAD + i * 20, 14, PAD + i * 20 + 11, 25), fill=c)
    y = 44
    d.text((PAD, y), "$ ", font=MONO_B, fill=GREEN)
    d.text((PAD + 20, y), cmd + ("_" if cursor and not lines else ""), font=MONO_B, fill=FG)
    y += LINE + 6
    for ln, c in lines[-MAX_LINES:]:
        d.text((PAD, y), ln, font=MONO, fill=c)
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


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--cmd", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--shot", default="")
    p.add_argument("--caption", default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    chars = (W - 2 * PAD) // int(MONO.getlength("m"))
    raw = [re.sub(r"\x1b\[[0-9;]*m", "", ln.rstrip()) for ln in Path(a.log).read_text(errors="replace").splitlines()]
    lines = [(w, colour(ln.strip())) for ln in raw for w in wrap(ln, chars)]

    frames, durs = [], []
    for n in range(0, len(a.cmd) + 1, 3):  # type the command
        frames.append(terminal(a.cmd[:n], [], True))
        durs.append(40)
    frames.append(terminal(a.cmd, [], True))
    durs.append(500)
    for i in range(1, len(lines) + 1):  # output, one line at a time
        frames.append(terminal(a.cmd, lines[:i], False))
        durs.append(900 if lines[i - 1][1] == RED and not lines[i - 1][0].startswith("    ") else 160)
    durs[-1] = 2500
    if a.shot and Path(a.shot).exists():
        frames.append(shot_frame(Path(a.shot), a.caption))
        durs.append(4000)

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=durs, loop=0, optimize=True, disposal=1)
    print(f"{a.out}: {len(frames)} frames, {Path(a.out).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
