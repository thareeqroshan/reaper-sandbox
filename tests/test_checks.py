"""Audio snapshots, the bundled checks library and the test summary: checks of projects and renders."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import audio, fingerprint, harness  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))
SR = 48000


def rs(*args: str, cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    e = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_STEP_SUMMARY")}
    e.update({"PYTHONPATH": str(ROOT / "src"), **(env or {})})
    return subprocess.run([sys.executable, "-m", "reaper_sandbox", *args], capture_output=True, text=True,
                          env=e, cwd=cwd, timeout=120)


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.x = audio.signal("pink", 10, SR, -10, channels=2)
        self.fp = fingerprint.fingerprint(self.x, SR)

    def test_shape_and_roundtrip(self):
        self.assertEqual(len(self.fp["windows"]), 10)
        self.assertEqual(len(self.fp["windows"][0]), len(fingerprint.COLUMNS))
        text = fingerprint.dumps(self.fp)
        self.assertEqual(json.loads(text), self.fp)
        self.assertEqual(text.count("\n"), 13 + 10 + 2)  # one line per window

    def test_identical_and_small_changes(self):
        self.assertEqual(fingerprint.compare(self.fp, self.fp)["status"], "identical")
        r = fingerprint.compare(self.fp, fingerprint.fingerprint(self.x * 10 ** (0.2 / 20), SR))
        self.assertEqual((r["ok"], r["status"]), (True, "within_tolerance"))

    def test_change_is_located(self):
        y = self.x.copy()
        t = np.arange(len(y)) / SR
        y[3 * SR:5 * SR] += 0.3 * np.sin(2 * np.pi * 100 * t[3 * SR:5 * SR])[:, None]
        r = fingerprint.compare(self.fp, fingerprint.fingerprint(y, SR))
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["changes"]), 1)
        c = r["changes"][0]
        self.assertEqual((c["start_s"], c["end_s"], c["what"]), (3.0, 5.0, "low"))
        self.assertIn("0:03-0:05 low (60-250 Hz) +", r["summary"])

    def test_level_balance_and_length(self):
        r = fingerprint.compare(self.fp, fingerprint.fingerprint(self.x * 2, SR))
        self.assertRegex(r["summary"], r"loudness \+6\.\d dB")
        y = self.x.copy()
        y[:, 1] *= 0.5
        self.assertIn("toward the left", fingerprint.compare(self.fp, fingerprint.fingerprint(y, SR))["summary"])
        r = fingerprint.compare(self.fp, fingerprint.fingerprint(self.x[: 8 * SR], SR))
        self.assertIn("length 10.0 s -> 8.0 s", r["summary"])

    def test_quiet_parts_are_ignored(self):
        a = np.vstack([self.x, np.zeros((SR, 2))])
        b = np.vstack([self.x, np.full((SR, 2), 1e-5)])  # noise far below the floor
        self.assertTrue(fingerprint.compare(fingerprint.fingerprint(a, SR), fingerprint.fingerprint(b, SR))["ok"])

    def test_sparkline(self):
        self.assertEqual(fingerprint.sparkline([0, 1, 2, 3], 0, 3), "▁▃▅█")
        self.assertEqual(len(fingerprint.sparkline(list(range(500)), 0, 500, width=60)), 60)


class SnapshotCommandTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        audio.write_wav(self.d / "a.wav", audio.signal("pink", 3, SR, -10, channels=2), SR)
        audio.write_wav(self.d / "b.wav", audio.signal("pink", 3, SR, -4, channels=2), SR)

    def snap(self, wav: str, *extra: str, env: dict | None = None):
        r = rs("audio", "snapshot", wav, "snaps/a.json", *extra, cwd=self.d, env=env)
        return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else {}), r.stderr

    def test_write_compare_update(self):
        rc, d, _ = self.snap("a.wav")
        self.assertEqual((rc, d["status"]), (0, "written"))
        self.assertEqual(d["schema"], "reaper-sandbox/audio-compare/v1")
        rc, d, _ = self.snap("a.wav")
        self.assertEqual((rc, d["status"]), (0, "identical"))
        rc, d, err = self.snap("b.wav")
        self.assertEqual((rc, d["status"]), (1, "changed"))
        self.assertIn("loudness +6.0 dB", err)
        self.assertIn("--update", err)
        rc, d, _ = self.snap("b.wav", "-u")
        self.assertEqual((rc, d["status"]), (0, "updated"))
        self.assertEqual(self.snap("b.wav")[0], 0)
        self.assertEqual(self.snap("b.wav", "--tolerance", "0.5")[0], 0)

    def test_missing_snapshot_fails_under_ci(self):
        rc, d, err = self.snap("a.wav", env={"CI": "true"})
        self.assertEqual((rc, d["status"]), (1, "missing"))
        self.assertFalse((self.d / "snaps" / "a.json").exists())
        self.assertEqual(self.snap("a.wav", "-u", env={"CI": "true"})[0], 0)

    def test_usage_errors(self):
        self.assertEqual(self.snap("nope.wav")[0], 2)
        (self.d / "snaps").mkdir()
        (self.d / "snaps" / "a.json").write_text('{"schema": "other"}')
        self.assertEqual(self.snap("a.wav")[0], 2)


class MarkdownTest(unittest.TestCase):
    def test_failures_first_with_loudness_lines(self):
        data = {"changes": [{"start_s": 2, "end_s": 4}],
                "series": {"window_s": 1, "before": [-20] * 6, "after": [-20, -20, -12, -12, -20, -20]}}
        tests = [{"name": "t_mix", "file": "t_mix.lua", "status": "failed", "seconds": 1.0, "reason": "", "log": [],
                  "checks": [{"name": "t_mix: loudness song.wav", "ok": True, "detail": "-14 LUFS"},
                             {"name": "t_mix: snapshot song", "ok": False, "detail": "0:02-0:04 loudness +8.0 dB",
                              "data": data}]},
                 {"name": "t_ok", "file": "t_ok.lua", "status": "passed", "seconds": 1.0, "reason": "", "log": [],
                  "checks": [{"name": "t_ok: a | b", "ok": True, "detail": ""}]}]
        md = harness.markdown(tests, 2.0)
        self.assertTrue(md.startswith("### ❌ reaper-sandbox test: 2 tests: 1 passed, 1 failed"))
        self.assertIn("| t_mix | ❌ snapshot song | 0:02-0:04 loudness +8.0 dB |", md)
        self.assertIn("after  ▁▁▇▇▁▁", md)
        self.assertIn("         ^^", md)
        self.assertIn("a \\| b", md)
        self.assertIn("<details><summary>All 2 test(s)", md)
        self.assertNotIn("\n\n\n", md)

    def test_all_passed_is_short(self):
        tests = [{"name": "t", "file": "t.lua", "status": "passed", "seconds": 0.1, "reason": "", "log": [],
                  "checks": [{"name": "t: x", "ok": True, "detail": ""}]}]
        md = harness.markdown(tests, 0.1)
        self.assertTrue(md.startswith("### ✅"))
        self.assertNotIn("| --- | --- | --- |\n| t |", md.split("<details>")[0])


class PrCommentTest(unittest.TestCase):
    """tools/pr_comment.py: one comment per workflow job, posted once and then updated."""

    def setUp(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("pr_comment", ROOT / "tools" / "pr_comment.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        (self.d / "summary.md").write_text("### ✅ reaper-sandbox test: 1 test: 1 passed in 1.0 s\n", encoding="utf-8")
        self.calls, self.comments = [], []

        def api(method, url, token, body=None):
            self.calls.append((method, url))
            if method == "GET" and "/pulls?" in url:
                return [{"number": 7}]
            if method == "GET":
                return list(self.comments)
            if method == "POST":
                self.comments.append({"id": 1, "body": body["body"], "html_url": "u"})
                return self.comments[-1]
            self.comments[0]["body"] = body["body"]
            return self.comments[0]

        self.mod.api = api

    def run_with(self, event: dict, **env):
        (self.d / "event.json").write_text(json.dumps(event))
        base = {"SUMMARY_FILE": str(self.d / "summary.md"), "GITHUB_EVENT_PATH": str(self.d / "event.json"),
                "GITHUB_REPOSITORY": "o/r", "GITHUB_WORKFLOW": "checks", "GITHUB_JOB": "checks", "GITHUB_RUN_ID": "9",
                "GITHUB_TOKEN": "t", "ARTIFACT_URL": "https://example.invalid/a"}
        old = dict(os.environ)
        os.environ.update({**base, **env})
        try:
            from contextlib import redirect_stdout
            import io

            with redirect_stdout(io.StringIO()):
                return self.mod.main()
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_posts_then_updates(self):
        event = {"pull_request": {"number": 7, "head": {"sha": "abcdef123"}}}
        self.assertEqual(self.run_with(event), 0)
        self.assertEqual(self.run_with(event), 0)
        self.assertEqual([m for m, _ in self.calls], ["GET", "POST", "GET", "PATCH"])
        body = self.comments[0]["body"]
        self.assertIn("<!-- reaper-sandbox: checks / checks -->", body)
        self.assertIn("Commit abcdef1", body)
        self.assertIn("[renders and traces](https://example.invalid/a)", body)

    def test_manual_run_finds_the_branch_pull_request(self):
        self.assertEqual(self.run_with({}, GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="fix"), 0)
        self.assertIn("head=o:fix", self.calls[0][1])
        self.assertEqual(self.calls[-1][0], "POST")


RPP = """<REAPER_PROJECT 0.1 "7.0" 0
  <TRACK
    NAME "Bass"
    <ITEM
      <SOURCE WAVE
        FILE "media.wav"
      >
    >
  >
>
"""


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, wmctrl and lua5.4")
class ChecksEndToEndTest(unittest.TestCase):
    """The bundled checks against the fake REAPER, which renders a project as a copy of its media file."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d)
        (self.d / "checks").mkdir()
        (self.d / "song.rpp").write_text(RPP)
        self.media(-14)

    def media(self, level: float):
        audio.write_wav(self.d / "media.wav", audio.signal("sine", 3, SR, level, channels=2), SR)

    def run_test(self, *extra: str, env: dict | None = None):
        r = rs("test", "checks", "--reaper-dir", str(FAKE), "--plugins-dir", "/nonexistent", "--license", "",
               "--timeout", "60", *extra, cwd=self.d, env=env)
        return r.returncode, r.stdout + r.stderr

    def test_mix_snapshot_change_and_accept(self):
        (self.d / "checks" / "t_mix.lua").write_text(
            'return function(S) S.use("checks").mix{project = "../song.rpp", stems = true, '
            'loudness = {-20, -10}, snapshot = true} end')
        rc, out = self.run_test()
        self.assertEqual(rc, 0, out)
        snaps = self.d / "checks" / "snapshots" / "t_mix"
        self.assertTrue((snaps / "song.json").exists(), out)
        self.assertTrue((snaps / "stems" / "Bass.json").exists(), out)
        self.assertTrue((self.d / "test-results" / "t_mix" / "renders" / "song.wav").exists(), out)
        self.media(-11)
        summary = self.d / "gh-summary.md"
        rc, out = self.run_test("--json", "out.json", env={"GITHUB_STEP_SUMMARY": str(summary)})
        self.assertEqual(rc, 1, out)
        self.assertIn("snapshot song  -- 0:00-0:03 loudness +3.0 dB", out)
        self.assertIn("snapshots: 2 changed, 0 unchanged", out)
        self.assertIn("accept intended changes: reaper-sandbox test checks -u", out)
        md = (self.d / "test-results" / "summary.md").read_text()
        self.assertIn("❌ snapshot song", md)
        self.assertIn("Snapshots: 2 changed", md)
        self.assertEqual(summary.read_text().strip(), md.strip())
        checks = json.loads((self.d / "out.json").read_text())["tests"][0]["checks"]
        loud = next(c for c in checks if c["name"] == "t_mix: loudness song.wav")
        self.assertEqual((loud["data"]["unit"], loud["data"]["min"], loud["data"]["max"]), ("LUFS", -20, -10))
        snap = next(c for c in checks if c["name"] == "t_mix: snapshot song")
        self.assertEqual(snap["data"]["status"], "changed")
        rc, out = self.run_test("-u")
        self.assertEqual(rc, 0, out)
        self.assertIn("snapshots: 2 updated, 0 unchanged", out)
        self.assertEqual(self.run_test()[0], 0)

    def test_limits_fail_and_ci_needs_snapshots(self):
        (self.d / "checks" / "t_loud.lua").write_text(
            'return function(S) local C = S.use("checks") S.open("../song.rpp") local f = S.render()[1] '
            'C.loudness(f, {max = -16}) C.true_peak(f, {max = -20}) C.snapshot(f) end')
        rc, out = self.run_test(env={"CI": "true"})
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL t_loud: loudness media  -- -14.0 LUFS (allowed any to -16.0)".replace("media", "song.wav"), out)
        self.assertIn("FAIL t_loud: true peak song.wav", out)
        self.assertIn("no snapshot yet", out)

    def test_cli_and_json_from_lua(self):
        (self.d / "checks" / "t_cli.lua").write_text(
            'return function(S) '
            'local d, code = S.cli("audio", "analyze", S.here("../media.wav")) '
            'S.check("analyze", code == 0 and d.peak_dbfs < -13 and d.channels == 2, d and d.peak_dbfs) '
            'local _, bad = S.cli("audio", "analyze", "/nonexistent.wav") '
            'S.check("exit code", bad == 2, bad) '
            'S.check("json", S.json(\'{"a": [1, {"b": "c\\\\u00e9"}], "n": null}\').a[2].b == "c\\195\\169") '
            'end')
        rc, out = self.run_test("-v")
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
