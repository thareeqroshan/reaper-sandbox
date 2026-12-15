"""Make the closing frame for a recorded GIF: a screenshot, centred, with a caption, as a one-frame GIF the size
of the recording. Join them with gifsicle (it keeps the recording's frames as they are). Needs Pillow.

    python tools/append_shot.py --gif claude-tui.gif --shot shot.png --caption "..." --out end.gif
    gifsicle --merge claude-tui.gif end.gif -O2 -o docs/media/claude.gif
"""

from __future__ import annotations

import argparse

from PIL import Image, ImageDraw, ImageFont


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--gif", required=True, help="the recording (only its size and background are read)")
    p.add_argument("--shot", required=True)
    p.add_argument("--caption", default="")
    p.add_argument("--hold", type=int, default=5000, help="ms to show the screenshot")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    src = Image.open(a.gif)
    w, h = src.size
    bg = src.convert("RGB").getpixel((4, h - 4))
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
    end.quantize(colors=256).save(a.out, duration=a.hold)
    print(f"{a.out}: closing frame {w}x{h}")


if __name__ == "__main__":
    main()
