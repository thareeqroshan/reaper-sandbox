"""Render a GIF of a real Claude Code run from its stream-json transcript: the request, each tool call with
the start of its output, Claude's replies, then optionally a screenshot the run saved. Needs Pillow.

    claude -p "..." --output-format stream-json --verbose > claude.jsonl
    python tools/agent_gif.py --transcript claude.jsonl --prompt "..." --shot shot.png --out docs/media/claude.gif

Nothing is invented: every line comes from the transcript. Long commands and tool output are cut to their first lines, and Markdown
marks are dropped from Claude's replies.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import demo_gif as g  # noqa: E402

ACCENT = (217, 119, 87)
OUT_LINES = 4
CMD_LINES = 4


def rows_from(transcript: Path, chars: int) -> list[tuple[str, list[tuple[str, tuple, bool]]]]:
    """Groups of rows; each group appears at once (one step of the run)."""
    groups = []
    for raw in transcript.read_text().splitlines():
        try:
            ev = json.loads(raw)
        except json.JSONDecodeError:
            continue
        content = (ev.get("message") or {}).get("content") or []
        if ev.get("type") == "assistant":
            for c in content:
                if c.get("type") == "text" and c["text"].strip():
                    grp = []
                    text = c["text"].strip().replace("**", "").replace("`", "")  # show Markdown as plain text
                    for para in text.splitlines():
                        for w in g.wrap(para, chars - 2):
                            grp.append(("  " + w if grp else "● " + w, g.FG, False))
                    groups.append(("text", grp))
                elif c.get("type") == "tool_use":
                    inp = c.get("input") or {}
                    arg = inp.get("command") or inp.get("file_path") or inp.get("pattern") or json.dumps(inp)
                    src = f"{c['name']}({arg.strip()})".splitlines()
                    lines = [w for ln in src[:CMD_LINES] for w in g.wrap(ln.expandtabs(4), chars - 2)]
                    if len(src) > CMD_LINES:
                        lines.append(f"… +{len(src) - CMD_LINES} lines")
                    groups.append(("tool", [(("● " if i == 0 else "  ") + w, ACCENT, False) for i, w in enumerate(lines)]))
        elif ev.get("type") == "user":
            for c in content:
                if c.get("type") != "tool_result":
                    continue
                body = c.get("content")
                if isinstance(body, list):
                    body = "\n".join(b.get("text", "") for b in body if isinstance(b, dict))
                lines = [ln.rstrip().expandtabs(4) for ln in str(body or "").splitlines() if ln.strip()]
                shown = lines[:OUT_LINES]
                grp = [("  └ " + ln[: chars - 6] if i == 0 else "    " + ln[: chars - 6], g.DIM, False)
                       for i, ln in enumerate(shown)]
                if len(lines) > OUT_LINES:
                    grp.append((f"    … +{len(lines) - OUT_LINES} lines", g.DIM, False))
                groups.append(("result", grp))
    return groups


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--transcript", required=True)
    p.add_argument("--prompt", required=True, help="the request, exactly as given to claude -p")
    p.add_argument("--title", default="Claude Code")
    p.add_argument("--shot", default="")
    p.add_argument("--caption", default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    chars = (g.W - 2 * g.PAD) // int(g.MONO.getlength("m"))
    frames, durs, rows = [], [], []
    prompt_rows = g.wrap(a.prompt, chars - 2)
    step = max(4, len(a.prompt) // 20)
    for k in list(range(0, len(a.prompt), step)) + [len(a.prompt)]:  # the request, typed
        typed = g.wrap(a.prompt[:k] + "_", chars - 2)
        frames.append(g.terminal([("> " + t if i == 0 else "  " + t, g.FG, False) for i, t in enumerate(typed)], a.title))
        durs.append(35)
    rows = [("> " + t if i == 0 else "  " + t, g.FG, False) for i, t in enumerate(prompt_rows)] + [("", g.FG, False)]
    frames.append(g.terminal(rows, a.title))
    durs.append(800)
    for kind, grp in rows_from(Path(a.transcript), chars):
        if kind == "result" and rows and rows[-1][0] == "":
            rows.pop()  # a tool's output sits right under its call
        rows += grp + [("", g.FG, False)]
        frames.append(g.terminal(rows, a.title))
        durs.append(1600 if kind == "text" else 800)
    durs[-1] = 5000
    if a.shot and Path(a.shot).exists():
        frames.append(g.shot_frame(Path(a.shot), a.caption))
        durs.append(4000)

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pal = [f.quantize(colors=128, method=g.Image.Quantize.MEDIANCUT, dither=g.Image.Dither.NONE) for f in frames]
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=durs, loop=0, optimize=True, disposal=1)
    print(f"{a.out}: {len(frames)} frames, {Path(a.out).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
