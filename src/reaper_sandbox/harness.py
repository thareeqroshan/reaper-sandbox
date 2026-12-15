"""The `test` command's pieces that are not REAPER: per-test results, failure traces, the last-failed cache, JUnit XML
and the Markdown summary.

A suite run gives one output per REAPER instance (shard); lua/suite.lua puts a record for each test file in its
result under "tests". `tests_of()` flattens them into one list of dicts:
name, file, status (passed, failed, skipped, xfailed, xpassed, error), seconds, reason, checks, log.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

LASTFAILED = Path(".reaper-sandbox") / "lastfailed.json"
FAILED = ("failed", "error")


def tests_of(outputs: list[dict], exitfirst: bool = False) -> list[dict]:
    """Every test's record across the shards. A shard that did not finish turns its unreported tests into errors;
    with exitfirst, tests that never ran because of an earlier failure are left out."""
    tests = []
    for out in outputs:
        res = out["result"]
        checks, logs = res.get("checks") or [], res.get("log") or []
        recs = res.get("tests") or []
        for r in recs:
            a, b = int(r.get("check_from", 1)), int(r.get("check_to", 0))
            la, lb = int(r.get("log_from", 1)), int(r.get("log_to", 0))
            tests.append({"name": r["name"], "file": r.get("file", ""), "status": r.get("status", "error"),
                          "seconds": round(float(r.get("seconds") or 0), 3), "reason": r.get("reason", ""),
                          "checks": checks[a - 1:b], "log": logs[la - 1:lb]})
        done = {r.get("file") for r in recs}
        for f in out.get("files", []):
            if str(f) not in done and not (exitfirst and out["status"] == "done"):
                why = "REAPER stopped before this test ran" if out["status"] == "done" else out["status"]
                tests.append({"name": Path(f).stem, "file": str(f), "status": "error", "seconds": 0.0,
                              "reason": why, "checks": [], "log": logs if out["status"] != "done" else []})
    return tests


def counts(tests: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in tests:
        out[t["status"]] = out.get(t["status"], 0) + 1
    return out


def summary(tests: list[dict], seconds: float) -> str:
    """'4 tests: 2 passed, 1 failed, 1 skipped in 3.1 s' (pytest order)."""
    c = counts(tests)
    order = ("passed", "failed", "error", "skipped", "xfailed", "xpassed")
    parts = [f"{c[k]} {k if k != 'error' else 'errors' if c[k] > 1 else 'error'}" for k in order if c.get(k)]
    return f"{len(tests)} test{'s' if len(tests) != 1 else ''}: {', '.join(parts) or 'none ran'} in {seconds:.1f} s"


def save_traces(outputs: list[dict], tests: list[dict], trace_dir: Path, rerun: str) -> dict[str, Path]:
    """Gather each failed test's trace (project.rpp, screen.png, log.txt, saved by suite.lua into the run's
    trace folder, which sandbox.run copied to output["trace"]) under trace_dir/<test>/, add rerun.txt.
    Returns {test name: its folder}."""
    found: dict[str, Path] = {}
    failed = {t["name"]: t for t in tests if t["status"] in FAILED}
    for out in outputs:
        src = out.get("trace")
        if not src or not Path(src).is_dir():
            continue
        for d in Path(src).iterdir():
            if d.name in failed:
                dest = trace_dir / d.name  # may already hold the test's own files (renders)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(d, dest, dirs_exist_ok=True)
                found[d.name] = dest
        shutil.rmtree(src, ignore_errors=True)
    for name, t in failed.items():
        dest = trace_dir / name
        dest.mkdir(parents=True, exist_ok=True)
        if not (dest / "log.txt").exists():
            lines = [f"{name}: {t['status']}" + (f" ({t['reason']})" if t["reason"] else "")]
            lines += [f"{'PASS' if c.get('ok') else 'FAIL'} {c.get('name')}" + (f"  -- {c['detail']}" if c.get("detail") else "")
                      for c in t["checks"]]
            lines += [f"[log] {x}" for x in t["log"]]
            (dest / "log.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (dest / "rerun.txt").write_text(f"{rerun} {t['file']}\n", encoding="utf-8")
        found[name] = dest
    return found


def read_lastfailed(path: Path = LASTFAILED) -> set[str]:
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def write_lastfailed(tests: list[dict], path: Path = LASTFAILED) -> None:
    """Remember failures for --lf: earlier failures stay until they pass, this run's failures are added."""
    old = read_lastfailed(path)
    ran = {t["file"] for t in tests}
    now = {t["file"] for t in tests if t["status"] in FAILED}
    keep = sorted((old - ran) | now)
    if not keep and not path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    gi = path.parent / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n", encoding="utf-8")
    path.write_text(json.dumps(keep, indent=2), encoding="utf-8")


def junit_xml(tests: list[dict], seconds: float, name: str = "reaper-sandbox") -> str:
    """JUnit XML, as CI systems (GitHub, GitLab, Jenkins) read it: one testcase per test file."""
    c = counts(tests)
    suite = ET.Element("testsuite", name=name, tests=str(len(tests)), failures=str(c.get("failed", 0)),
                       errors=str(c.get("error", 0)), skipped=str(c.get("skipped", 0) + c.get("xfailed", 0)),
                       time=f"{seconds:.3f}")
    for t in tests:
        case = ET.SubElement(suite, "testcase", classname=Path(t["file"]).parent.name or "tests", name=t["name"],
                             file=t["file"], time=f"{t['seconds']:.3f}")
        failing = [ch for ch in t["checks"] if not ch.get("ok")]
        detail = "\n".join(f"FAIL {ch.get('name')}" + (f"\n{ch['detail']}" if ch.get("detail") else "") for ch in failing)
        if t["status"] == "failed":
            msg = failing[0].get("name", "failed") if failing else "failed"
            ET.SubElement(case, "failure", message=str(msg)).text = detail
        elif t["status"] == "error":
            ET.SubElement(case, "error", message=t["reason"] or "error").text = detail or t["reason"]
        elif t["status"] in ("skipped", "xfailed"):
            ET.SubElement(case, "skipped", message=(f"expected failure: {t['reason']}" if t["status"] == "xfailed"
                                                    else t["reason"]))
        if t["log"]:
            ET.SubElement(case, "system-out").text = "\n".join(t["log"])
    ET.indent(suite)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n"


def snapshot_counts(tests: list[dict]) -> dict[str, int]:
    """How the snapshot comparisons in a run came out: written, updated, changed, missing, unchanged
    (identical or within tolerance). Snapshot checks are the ones whose data came from `audio snapshot`."""
    out: dict[str, int] = {}
    for t in tests:
        for c in t["checks"]:
            d = c.get("data")
            if isinstance(d, dict) and "snapshot" in d and "status" in d:
                k = "unchanged" if d["status"] in ("identical", "within_tolerance") else d["status"]
                out[k] = out.get(k, 0) + 1
    return out


MARKS = {"passed": "✅", "failed": "❌", "error": "💥", "skipped": "⏭️", "xfailed": "➖", "xpassed": "⚠️"}


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _series(check: dict) -> str:
    """Before/after loudness lines for a check whose data has a "series" (as snapshot checks do)."""
    from . import fingerprint

    data = check.get("data") or {}
    s = data.get("series") if isinstance(data, dict) else None
    if not isinstance(s, dict) or not s.get("before") or not s.get("after"):
        return ""
    vals = [v for v in s["before"] + s["after"] if isinstance(v, (int, float)) and v > -70]
    if not vals:
        return ""
    lo, hi = min(vals) - 1, max(vals) + 1
    before = fingerprint.sparkline(s["before"], lo, hi)
    after = fingerprint.sparkline(s["after"], lo, hi)
    width, n = len(after), max(len(s["after"]), 1)
    win = float(s.get("window_s") or 1)
    marks = [" "] * width
    for c in data.get("changes") or []:
        a = int(c["start_s"] / win * width / n)
        b = max(a + 1, int(round(c["end_s"] / win * width / n)))
        for i in range(a, min(b, width)):
            marks[i] = "^"
    lines = [f"before {before}", f"after  {after}"]
    if "^" in marks:
        lines.append("       " + "".join(marks).rstrip())
    return f"**{_cell(check.get('name'))}**, loudness over time ({lo:.0f} to {hi:.0f} LUFS):\n\n```text\n" + "\n".join(lines) + "\n```\n"


def markdown(tests: list[dict], seconds: float, title: str = "reaper-sandbox test") -> str:
    """A Markdown report of a test run for a CI job summary or a pull request comment: the outcome, every failed
    check with its detail, then all checks in a collapsed section."""
    bad = [t for t in tests if t["status"] in FAILED]
    head = f"### {'❌' if bad else '✅'} {title}: {summary(tests, seconds)}"
    out = [head, ""]
    snaps = snapshot_counts(tests)
    if snaps:
        order = ("written", "updated", "changed", "missing", "unchanged")
        out += ["Snapshots: " + ", ".join(f"{snaps[k]} {k}" for k in order if snaps.get(k)), ""]
    failing = [(t, c) for t in tests for c in t["checks"] if not c.get("ok")]
    if failing:
        out += ["| Test | Check | Result |", "| --- | --- | --- |"]
        for t, c in failing:
            name = str(c.get("name", "")).removeprefix(t["name"] + ": ")
            out.append(f"| {_cell(t['name'])} | ❌ {_cell(name)} | {_cell(c.get('detail', ''))} |")
        for t in bad:
            if t["reason"] and not t["checks"]:
                out.append(f"| {_cell(t['name'])} | 💥 {t['status']} | {_cell(t['reason'])} |")
        for t, c in failing:
            block = _series(c)
            if block:
                out += ["", block.rstrip("\n")]
    elif bad:
        out += ["| Test | Result |", "| --- | --- |"] + [f"| {_cell(t['name'])} | 💥 {_cell(t['reason'] or t['status'])} |" for t in bad]
    rows = []
    for t in tests:
        rows.append(f"| {MARKS.get(t['status'], '')} {_cell(t['name'])} | | {t['status']}" +
                    (f": {_cell(t['reason'])}" if t["reason"] else "") + f" ({t['seconds']:.1f} s) |")
        for c in t["checks"]:
            name = str(c.get("name", "")).removeprefix(t["name"] + ": ")
            rows.append(f"| | {'✅' if c.get('ok') else '❌'} {_cell(name)} | {_cell(c.get('detail', ''))} |")
    out += ["", f"<details><summary>All {len(tests)} test(s)</summary>", "",
            "| Test | Check | Result |", "| --- | --- | --- |", *rows, "", "</details>", ""]
    return "\n".join(out)
