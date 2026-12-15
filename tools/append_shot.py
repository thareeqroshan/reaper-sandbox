"""Add a final frame to a GIF: a screenshot, centred, with a caption. Needs Pillow.

    python tools/append_shot.py --gif claude-tui.gif --shot shot.png --caption "..." --out docs/media/claude.gif
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageSequence


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--gif", required=True)
    p.add_argument("--shot", required=True)
    p.add_argument("--caption", default="")
    p.add_argument("--hold", type=int, default=5000, help="ms to show the screenshot")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    src = Image.open(a.gif)
    frames, durs = [], []
    for f in ImageSequence.Iterator(src):
        frames.append(f.convert("RGB"))
        durs.append(f.info.get("duration", 80))
    w, h = frames[0].size
    bg = frames[-1].getpixel((4, h - 4))
    end = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(end)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
    except OSError:
        font = ImageFont.load_default(20)
    shot = Image.open(a.shot).convert("RGB")
    scale = min((w - 80) / shot.width, (h - 120) / shot.height)
    shot = shot.resize((round(shot.width * scale), round(shot.height * scale)), Image.Resampling.LANCZOS)
    x, y = (w - shot.width) // 2, (h - shot.height - 50) // 2
    end.paste(shot, (x, y))
    tw = d.textlength(a.caption, font=font)
    d.text(((w - tw) // 2, y + shot.height + 18), a.caption, font=font, fill=(230, 230, 230))
    frames.append(end)
    durs.append(a.hold)
    durs[-2] = max(durs[-2], 3000)
    pal = [f.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=durs, loop=0, optimize=True, disposal=1)
    print(f"{a.out}: {len(frames)} frames, {Path(a.out).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
