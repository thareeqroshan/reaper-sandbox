"""What to do with a window REAPER opens while a test runs.

Headless runs have no one to click dialogs, so each window gets a decision: skip it (it is REAPER's main window,
an FX window or a known non-dialog), answer it from the answers file, press Enter on known-safe prompts, or press
Escape after a grace period so a forgotten MessageBox can't hang the run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# REAPER's main window, FX windows and scanning progress are not dialogs
NOT_A_DIALOG = re.compile(r"REAPER v\d|unsaved project|^REAPER \(loading\)|^JS:|^FX:|^VST|^CLAP|^Actions$|^Scanning |^Render|^Rendering")
# prompts that are always safe to accept
AUTO_ACCEPT = ("portable installation", "audio device")
# prompts REAPER shows while loading a project with missing media or plug-ins: Escape leaves the media offline
# and the plug-in out, which is what an unattended run wants, so they are dismissed at once instead of after a wait
LOAD_PROMPTS = ("replace missing file", "project load warning")
# REAPER's evaluation reminder: it only accepts input after a short countdown
EVALUATION = ("about reaper", "evaluating")

EVALUATION_DELAY = 5.5
UNANSWERED_DELAY = 8.0


@dataclass
class Action:
    kind: str  # "skip", "wait", "keys", "type"
    keys: tuple[str, ...] = ()
    text: str = ""
    note: str = ""


def parse_answers(text: str) -> list[tuple[str, str]]:
    """answers.txt lines: <title substring><TAB><answer>. Answer is text to type, or button:ok|yes|cancel|no."""
    out = []
    for line in text.splitlines():
        if "\t" in line:
            pat, val = line.split("\t", 1)
            if pat.strip():
                out.append((pat, val))
    return out


def is_evaluation(title: str) -> bool:
    """REAPER's evaluation reminder. Its title ("About REAPER v7.86/...") also looks like the main window's."""
    low = title.lower()
    return any(k in low for k in EVALUATION) and "project" not in low


def is_dialog(title: str) -> bool:
    return is_evaluation(title) or not NOT_A_DIALOG.search(title)


def decide(title: str, waited: float, answer: str | None) -> Action:
    """Decide for one dialog window. `waited` = seconds since we first saw it; `answer` from answers.txt."""
    low = title.lower()
    if not is_dialog(title):
        return Action("skip")
    if is_evaluation(title):
        if waited < EVALUATION_DELAY:
            return Action("wait", note="evaluation reminder countdown")
        return Action("keys", ("Return",), note="closed evaluation reminder")
    if answer is not None:
        if answer.startswith("button:"):
            btn = answer[7:].strip().lower()
            return Action("keys", ("Escape",) if btn in ("cancel", "no") else ("Return",), note=f"pressed {btn}")
        return Action("type", ("Return",), text=answer, note=f"typed '{answer}'")
    if any(k in low for k in LOAD_PROMPTS):
        return Action("keys", ("Escape",), note="dismissed (media or plug-in missing)")
    if low.startswith("you have not yet selected an audio device"):
        return Action("keys", ("No",), note="declined audio device configuration")
    if any(k in low for k in AUTO_ACCEPT):
        return Action("keys", ("Return",), note="auto-accepted")
    if waited < UNANSWERED_DELAY:
        return Action("wait", note="unanswered dialog")
    return Action("keys", ("Escape",), note=f"unanswered for {UNANSWERED_DELAY:.0f}s: pressed Escape")
