"""The exit-code and --json contract for the one-shot commands (jsfx, reascript, script, test, audio)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import audio, cli  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
EX = ROOT / "examples"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))
FAKE_ARGS = ["--reaper-dir", str(FAKE), "--plugins-dir", "/nonexistent", "--license", ""]


def rs(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    return subprocess.run([sys.executable, "-m", "reaper_sandbox", *args], capture_output=True, text=True,
                          env=env, cwd=cwd, timeout=120)


class JsonFlagTest(unittest.TestCase):
    def test_bare_json_means_stdout(self):
        self.assertEqual(cli.fix_json_flag(["jsfx", "--json", "fx.jsfx"]), ["jsfx", "--json", "-", "fx.jsfx"])
        self.assertEqual(cli.fix_json_flag(["jsfx", "fx.jsfx", "--json"]), ["jsfx", "fx.jsfx", "--json", "-"])
        self.assertEqual(cli.fix_json_flag(["test", "--json", "-j", "2", "t"]), ["test", "--json", "-", "-j", "2", "t"])

    def test_json_file_still_works(self):
        for argv in (["jsfx", "--json", "out.json", "fx.jsfx"], ["jsfx", "--json=out.json", "fx.jsfx"]):
            self.assertEqual(cli.fix_json_flag(argv), argv)

    def test_session_commands_are_untouched(self):
        argv = ["lua", "--json", "reaper.CountTracks(0)"]
        self.assertEqual(cli.fix_json_flag(argv), argv)


class UsageErrorTest(unittest.TestCase):
    def test_missing_input_is_2(self):
        r = rs("jsfx", "/nonexistent/fx.jsfx", *FAKE_ARGS)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("file not found", r.stderr)

    def test_missing_install_is_2(self):
        r = rs("script", str(EX / "tests" / "t_tracks.lua"), "--install", "/nonexistent/x", *FAKE_ARGS)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_bad_param_is_2(self):
        r = rs("jsfx", str(EX / "jsfx" / "tiny_gain.jsfx"), "--param", "six", *FAKE_ARGS)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("IDX=VALUE", r.stderr)

    def test_no_tests_is_2(self):
        with tempfile.TemporaryDirectory() as d:
            r = rs("test", d, *FAKE_ARGS)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("hint:", r.stderr)

    def test_reaper_not_installed_is_3(self):
        with tempfile.TemporaryDirectory() as d:
            r = rs("script", str(EX / "tests" / "t_tracks.lua"), "--reaper-dir", d)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("reaper-sandbox setup", r.stderr)


class AudioTest(unittest.TestCase):
    def test_analyze_has_a_schema_and_missing_file_is_2(self):
        with tempfile.TemporaryDirectory() as d:
            wav = audio.write_wav(Path(d) / "s.wav", audio.signal("sine", 0.2, 48000), 48000)
            r = rs("audio", "analyze", str(wav), "--json")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["schema"], "reaper-sandbox/audio-analyze/v1")
            r = rs("audio", "analyze", str(Path(d) / "nope.wav"))
            self.assertEqual(r.returncode, 2, r.stderr)
            (Path(d) / "bad.wav").write_text("not audio")
            self.assertEqual(rs("audio", "analyze", str(Path(d) / "bad.wav")).returncode, 2)

    def test_null_failure_is_1(self):
        with tempfile.TemporaryDirectory() as d:
            a = audio.write_wav(Path(d) / "a.wav", audio.signal("sine", 0.2, 48000), 48000)
            b = audio.write_wav(Path(d) / "b.wav", audio.signal("noise", 0.2, 48000), 48000)
            r = rs("audio", "null", str(a), str(b))
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertFalse(json.loads(r.stdout)["passed"])

    def test_unknown_signal_is_2(self):
        with tempfile.TemporaryDirectory() as d:
            r = rs("audio", "signal", "squarewave", str(Path(d) / "x.wav"))
        self.assertEqual(r.returncode, 2, r.stderr)


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, lua5.4 and wmctrl")
class RunJsonTest(unittest.TestCase):
    def test_json_on_stdout_report_on_stderr(self):
        r = rs("jsfx", "--json", str(EX / "jsfx" / "tiny_gain.jsfx"), *FAKE_ARGS, "--shots-dir", "")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)  # nothing but JSON on stdout
        self.assertEqual(data["schema"], "reaper-sandbox/run/v1")
        self.assertEqual((data["command"], data["ok"], data["exit_code"], data["failed"]), ("jsfx", True, 0, 0))
        self.assertGreater(data["passed"], 0)
        self.assertIn("seconds", data)
        self.assertIn("PASS JSFX loaded", r.stderr)

    def test_json_file_keeps_the_old_fields(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            r = rs("script", str(EX / "tests" / "t_tracks.lua"), "--json", str(out), *FAKE_ARGS, "--shots-dir", "",
                   "--env", f"EXAMPLES={EX}")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("PASS", r.stdout)  # readable report stays on stdout
            data = json.loads(out.read_text())
        for key in ("passed", "failed", "runs"):
            self.assertIn(key, data)

    def test_lua_error_is_5_and_failed_check_is_1(self):
        with tempfile.TemporaryDirectory() as d:
            boom = Path(d) / "boom.lua"
            boom.write_text("return function(S) error('boom') end\n")
            self.assertEqual(rs("script", str(boom), *FAKE_ARGS, "--shots-dir", "").returncode, 5)
            fail = Path(d) / "fail.lua"
            fail.write_text("return function(S) S.check('one is two', 1 == 2) end\n")
            self.assertEqual(rs("script", str(fail), *FAKE_ARGS, "--shots-dir", "").returncode, 1)
            empty = Path(d) / "empty.lua"
            empty.write_text("return function(S) end\n")
            r = rs("script", str(empty), *FAKE_ARGS, "--shots-dir", "")
            self.assertEqual(r.returncode, 1)
            self.assertIn("no checks ran", r.stdout)


if __name__ == "__main__":
    unittest.main()
