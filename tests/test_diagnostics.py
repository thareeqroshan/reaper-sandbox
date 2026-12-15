import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from reaper_sandbox import cli


@unittest.skipUnless(all(shutil.which(x) for x in ("lua5.4", "Xvfb", "wmctrl")), "requires X11 and Lua")
class Diagnostics(unittest.TestCase):
    def exercise(self, command, path, work, code=1):
        result = work / "checks.json"
        rc = cli.main([command, str(path), "--reaper-dir", str(ROOT / "tests/fake_reaper"),
                       "--plugins-dir", str(work), "--shots-dir", str(work), "--json", str(result)])
        self.assertEqual(rc, code)
        return json.loads(result.read_text())["runs"][0]["result"]

    def test_trace_and_console(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "oops.lua"
            script.write_text('reaper.ShowConsoleMsg("before")\nreaper.defer(function() error("boom") end)')
            data = self.exercise("reascript", script, Path(d), code=5)
            self.assertEqual(data["console"], ["before"])
            self.assertEqual(data["errors"][0]["line"], 2)
            self.assertIn("stack traceback", data["errors"][0]["traceback"])

    def test_section(self):
        with tempfile.TemporaryDirectory() as d:
            data = self.exercise("jsfx", ROOT / "tests/fixtures/broken_compile.jsfx", Path(d))
            self.assertIn("@sample", data["errors"][0]["sections"])
