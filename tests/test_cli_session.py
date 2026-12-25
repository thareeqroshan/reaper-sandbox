"""The session, lua and state commands, run as a user would: separate processes against the fake REAPER."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fake_reaper"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))


class CliBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        home = self.tmp / "home"
        if os.name == "nt":
            # The CLI argument checks need a cache entry, not a runnable Linux fixture or symlink privileges.
            app = home / "reaper_windows_x64" / "REAPER"
            app.mkdir(parents=True)
            (app / "reaper.exe").touch()
        else:
            (home / "reaper_linux_x86_64").mkdir(parents=True)
            (home / "reaper_linux_x86_64" / "REAPER").symlink_to(FAKE)
        self.env = {**os.environ, "REAPER_SANDBOX_HOME": str(home), "REAPER_SANDBOX_SESSIONS": str(self.tmp / "sessions"),
                    "PYTHONPATH": str(ROOT / "src"), "NO_COLOR": "1",
                    "FAKE_REAPER_REALTIME": "1"}  # REAPER inherits this; the fake one then runs in real time
        self.env.pop("REAPER_SANDBOX_SESSION", None)
        self.addCleanup(lambda: self.rs("session", "stop", "--all"))

    def rs(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "reaper_sandbox", *args], env=self.env, input=stdin,
                              capture_output=True, encoding="utf-8", timeout=120, cwd=self.tmp)

    def start(self, *args: str) -> subprocess.CompletedProcess:
        r = self.rs("session", "start", *args, "--env", "FAKE_REAPER_REALTIME=1", "--timeout", "20")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r


class CliUnitTest(CliBase):
    def test_help_lists_exit_codes_and_is_fast(self):
        t = time.monotonic()
        r = self.rs("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("130  interrupted", r.stdout)
        self.assertLess(time.monotonic() - t, 3.0)  # generous for CI; the budget is checked properly later

    def test_examples_come_first_in_help(self):
        out = self.rs("lua", "--help").stdout
        self.assertLess(out.index("examples:"), out.index("options:"))

    def test_no_session_is_an_environment_error_with_a_hint(self):
        r = self.rs("lua", "1+1")
        self.assertEqual(r.returncode, 3)
        self.assertIn("error: no current session\n", r.stderr)
        self.assertIn("hint: start one with: reaper-sandbox session start", r.stderr)

    def test_unknown_session_name(self):
        r = self.rs("lua", "-s", "nope", "1")
        self.assertEqual(r.returncode, 3)
        self.assertIn("no session named 'nope'", r.stderr)
        self.assertIn("session list", r.stderr)

    def test_usage_errors(self):
        self.assertEqual(self.rs("lua").returncode, 2)
        self.assertEqual(self.rs("lua", "--file", "missing.lua").returncode, 2)
        self.assertEqual(self.rs("session", "start", "--open", "missing.rpp").returncode, 2)
        self.assertEqual(self.rs("session", "frobnicate").returncode, 2)

    def test_reaper_missing(self):
        self.env["REAPER_SANDBOX_HOME"] = str(self.tmp / "empty")
        r = self.rs("session", "start")
        self.assertEqual(r.returncode, 3)
        self.assertIn("reaper-sandbox setup", r.stderr)

    def test_empty_list(self):
        r = self.rs("session", "list", "--json")
        self.assertEqual(json.loads(r.stdout), {"schema": "reaper-sandbox/sessions/v1", "sessions": []})


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, lua5.4 and wmctrl")
class CliEndToEndTest(CliBase):
    def test_tour(self):
        rpp = self.tmp / "song.rpp"
        rpp.write_text('<REAPER_PROJECT\n  <TRACK\n    NAME "Drums"\n  >\n>\n')
        r = self.start("--open", str(rpp))
        self.assertEqual(r.stdout.strip(), "default")
        self.assertIn("now the current session", r.stderr)

        r = self.rs("lua", "reaper.CountTracks(0)")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "1"), r.stderr)

        lua = self.tmp / "add.lua"
        lua.write_text('reaper.InsertTrackAtIndex(1, true)\n'
                       'reaper.GetSetMediaTrackInfo_String(reaper.GetTrack(0, 1), "P_NAME", "Bass", true)\n'
                       'return reaper.CountTracks(0)\n')
        self.assertEqual(self.rs("lua", "--file", str(lua)).stdout.strip(), "2")
        self.assertEqual(self.rs("lua", "-", stdin="return 'from stdin'").stdout.strip(), "from stdin")

        r = self.rs("lua", "--json", "return {a = 1}")
        data = json.loads(r.stdout)
        self.assertEqual((data["schema"], data["ok"], data["result"]), ("reaper-sandbox/lua/v1", True, {"a": 1}))

        r = self.rs("lua", "error('boom')")
        self.assertEqual(r.returncode, 5)
        self.assertIn("lua:1: boom", r.stderr)
        self.assertNotIn("server.lua", r.stderr)  # only the user's frames

        r = self.rs("lua", "local S = ... S.check('fails', false, 'expected 1, got 2') return 0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL fails  -- expected 1, got 2", r.stderr)

        r = self.rs("state")
        self.assertIn("Drums", r.stdout)
        self.assertIn("Bass", r.stdout)
        st = json.loads(self.rs("state", "--json").stdout)
        self.assertEqual([t["name"] for t in st["tracks"]], ["Drums", "Bass"])

        r = self.rs("session", "save", "out/mixed.rpp")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('NAME "Bass"', (self.tmp / "out" / "mixed.rpp").read_text())

        r = self.rs("session", "list")
        self.assertRegex(r.stdout, r"\* default\s+running")

        r = self.rs("session", "stop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.rs("lua", "1").returncode, 3)

    def test_named_sessions_and_use(self):
        self.start("a")
        self.start("b", "--no-use")
        self.assertEqual(self.rs("lua", "-s", "b", "'b'").stdout.strip(), "b")
        r = self.rs("session", "use", "b")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = {x["name"]: x for x in json.loads(self.rs("session", "list", "--json").stdout)["sessions"]}
        self.assertTrue(rows["b"]["current"])
        self.assertFalse(rows["a"]["current"])
        self.env["REAPER_SANDBOX_SESSION"] = "a"
        self.assertEqual(self.rs("lua", "1+1").stdout.strip(), "2")
        r = self.rs("session", "stop", "--all", "--json")
        self.assertEqual(sorted(json.loads(r.stdout)["stopped"]), ["a", "b"])

    def test_render_one_shot(self):
        rpp = self.tmp / "song.rpp"
        rpp.write_text('<REAPER_PROJECT\n  <TRACK\n    NAME "Drums"\n  >\n  <TRACK\n    NAME "Bass"\n  >\n>\n')
        r = self.rs("render", str(rpp), "--out", "mix")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "mix/song.wav")
        self.assertTrue((self.tmp / "mix" / "song.wav").exists())
        r = self.rs("render", str(rpp), "--stems", "--format", "flac", "--out", "stems", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        files = sorted(Path(f["path"]).name for f in json.loads(r.stdout)["files"])
        self.assertEqual(files, ["Bass.flac", "Drums.flac"])
        r = self.rs("render", str(rpp), "--out", "mix")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--force", r.stderr)
        self.assertEqual(self.rs("render", str(rpp), "--out", "mix", "--force").returncode, 0)
        self.assertEqual(json.loads(self.rs("session", "list", "--json").stdout)["sessions"], [])

    def test_render_session_project(self):
        self.start()
        self.rs("lua", 'reaper.InsertTrackAtIndex(0, true) reaper.GetSetMediaTrackInfo_String(reaper.GetTrack(0, 0), "P_NAME", "Keys", true)')
        r = self.rs("render", "--stems", "--regions", "--out", "out")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Path(r.stdout.strip()).name, "Verse-Keys.wav")

    def test_start_twice_is_refused(self):
        self.start()
        r = self.rs("session", "start", "--env", "FAKE_REAPER_REALTIME=1")
        self.assertEqual(r.returncode, 3)
        self.assertIn("already running", r.stderr)


if __name__ == "__main__":
    unittest.main()
