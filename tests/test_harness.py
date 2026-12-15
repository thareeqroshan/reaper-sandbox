"""The test runner: per-test status, skip/xfail, -x, --lf, failure traces and JUnit XML."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import cli, harness  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))

TESTS = {
    "t_a_pass.lua": "return function(S) S.check('ok', true) end\n",
    "t_b_fail.lua": ("return function(S) reaper.InsertTrackAtIndex(0, true) S.log('made a track') "
                     "S.check('one is two', 1 == 2, 'expected 2, got 1') end\n"),
    "t_c_skip.lua": "return function(S) S.skip('needs SWS') S.check('never', false) end\n",
    "t_d_xfail.lua": "return function(S) S.xfail('known bug') S.check('broken', false) end\n",
    "t_e_xpass.lua": "return function(S) S.xfail('was broken') S.check('fixed', true) end\n",
    "t_f_crash.lua": "return function(S) error('kaboom') end\n",
}


class UnitTest(unittest.TestCase):
    def test_summary(self):
        tests = [{"status": s} for s in ("passed", "passed", "failed", "skipped", "error", "xfailed")]
        self.assertEqual(harness.summary(tests, 3.14),
                         "6 tests: 2 passed, 1 failed, 1 error, 1 skipped, 1 xfailed in 3.1 s")

    def test_unfinished_shard_turns_its_tests_into_errors(self):
        out = {"tag": "shard-1", "status": "timeout", "files": ["/t/t_a.lua", "/t/t_b.lua"],
               "result": {"checks": [{"name": "t_a: ok", "ok": True}], "log": [],
                          "tests": [{"name": "t_a", "file": "/t/t_a.lua", "status": "passed", "check_from": 1, "check_to": 1}]}}
        tests = harness.tests_of([out])
        self.assertEqual([(t["name"], t["status"]) for t in tests], [("t_a", "passed"), ("t_b", "error")])
        self.assertEqual(tests[1]["reason"], "timeout")

    def test_lastfailed_keeps_old_failures_until_they_pass(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / ".reaper-sandbox" / "lastfailed.json"
            harness.write_lastfailed([{"file": "a", "status": "failed"}, {"file": "b", "status": "passed"}], path)
            self.assertEqual(harness.read_lastfailed(path), {"a"})
            harness.write_lastfailed([{"file": "b", "status": "failed"}], path)  # a not run: still remembered
            self.assertEqual(harness.read_lastfailed(path), {"a", "b"})
            harness.write_lastfailed([{"file": "a", "status": "passed"}, {"file": "b", "status": "passed"}], path)
            self.assertEqual(harness.read_lastfailed(path), set())
            self.assertTrue((path.parent / ".gitignore").exists())

    def test_jobs_auto(self):
        self.assertEqual(cli.jobs_arg("auto"), os.cpu_count() or 1)
        self.assertEqual(cli.jobs_arg("3"), 3)


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, lua5.4 and wmctrl")
class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.suite = self.tmp / "tests"
        self.suite.mkdir()
        for name, code in TESTS.items():
            (self.suite / name).write_text(code)
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)

    def run_test(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = cli.main(["test", *args, "--reaper-dir", str(FAKE), "--plugins-dir", "/nonexistent", "--license", "",
                           "--shots-dir", str(self.tmp / "shots"), "--timeout", "60"])
        return rc, buf.getvalue()

    def test_statuses_traces_junit_and_json(self):
        rc, out = self.run_test(str(self.suite), "--junit", "report.xml", "--json", "run.json")
        self.assertEqual(rc, 1, out)
        data = json.loads((self.tmp / "run.json").read_text())
        status = {t["name"]: t["status"] for t in data["tests"]}
        self.assertEqual(status, {"t_a_pass": "passed", "t_b_fail": "failed", "t_c_skip": "skipped",
                                  "t_d_xfail": "xfailed", "t_e_xpass": "xpassed", "t_f_crash": "failed"})
        self.assertIn("SKIP  t_c_skip: needs SWS", out)
        self.assertIn("FAIL t_b_fail: one is two  -- expected 2, got 1", out)
        self.assertIn("kaboom", out)
        self.assertIn("6 tests: 1 passed, 2 failed, 1 skipped, 1 xfailed, 1 xpassed", out)
        self.assertIn("--lf", out)

        trace = self.tmp / "test-results" / "t_b_fail"
        self.assertIn('NAME', (trace / "project.rpp").read_text())  # the project as it was when the test failed
        self.assertIn("FAIL t_b_fail: one is two", (trace / "log.txt").read_text())
        self.assertIn("[log] made a track", (trace / "log.txt").read_text())
        self.assertIn("reaper-sandbox test", (trace / "rerun.txt").read_text())
        self.assertFalse((self.tmp / "test-results" / "t_a_pass").exists())

        suite = ET.parse(self.tmp / "report.xml").getroot()
        self.assertEqual((suite.get("tests"), suite.get("failures"), suite.get("skipped")), ("6", "2", "2"))
        case = suite.find("testcase[@name='t_b_fail']")
        self.assertEqual(case.find("failure").get("message"), "t_b_fail: one is two")

    def test_last_failed_then_exitfirst(self):
        self.run_test(str(self.suite), "--no-trace")
        self.assertFalse((self.tmp / "test-results").exists())
        rc, out = self.run_test(str(self.suite), "--lf", "--no-trace")
        self.assertIn("--lf: 2 test(s) failed last time", out)
        self.assertNotIn("t_a_pass", out)
        self.assertEqual(rc, 1, out)
        rc, out = self.run_test(str(self.suite), "-x", "--no-trace")
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL  t_b_fail", out)
        self.assertNotIn("SKIP  t_c_skip", out)  # stopped at the first failure
        self.assertIn("4 test(s) not run", out)

    def test_all_good_is_0(self):
        for name in ("t_b_fail.lua", "t_f_crash.lua"):
            (self.suite / name).unlink()
        rc, out = self.run_test(str(self.suite), "-j", "2")
        self.assertEqual(rc, 0, out)
        self.assertIn("2 REAPER instances", out)


if __name__ == "__main__":
    unittest.main()
