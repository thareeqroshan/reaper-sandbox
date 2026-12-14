"""Live sessions against the fake REAPER: start, attach from another process, Lua, state, save, stop."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import session as sess  # noqa: E402
from reaper_sandbox.session import LuaError, Session, SessionError, SessionNotFound  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))


def start(**kw) -> Session:
    return Session.start(reaper_dir=FAKE, plugins_dir=Path("/nonexistent"), license_path=Path("/nonexistent"),
                         env={"FAKE_REAPER_REALTIME": "1"}, startup_timeout=20, log=lambda m: None, **kw)


class SessionUnitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = mock.patch.dict(os.environ, {"REAPER_SANDBOX_SESSIONS": str(self.tmp)})
        p.start()
        self.addCleanup(p.stop)

    def test_no_current_session(self):
        with self.assertRaises(SessionNotFound) as cm:
            Session.attach()
        self.assertIn("session start", str(cm.exception))

    def test_unknown_name(self):
        with self.assertRaises(SessionNotFound):
            Session.attach("nope")

    def test_bad_names(self):
        for bad in ("", "a/b", "..", ".hidden", "current", "has space"):
            with self.assertRaises(SessionError, msg=bad):
                sess._check_name(bad)

    def test_dead_session_is_listed_and_refused(self):
        d = self.tmp / "old"
        d.mkdir()
        rec = {"name": "old", "root": str(d), "out": str(d / "out"), "app": str(d / "REAPER"), "display": ":99",
               "pids": {"reaper": 999999, "wm": None, "xvfb": 999998}, "starts": {"reaper": "1", "wm": None, "xvfb": "1"}}
        (d / "session.json").write_text(json.dumps(rec))
        self.assertEqual([(r["name"], r["running"]) for r in Session.list()], [("old", False)])
        with self.assertRaises(SessionError) as cm:
            Session.attach("old")
        self.assertIn("not running", str(cm.exception))
        Session._load("old").stop()
        self.assertFalse(d.exists())


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, lua5.4 and wmctrl")
class SessionEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = mock.patch.dict(os.environ, {"REAPER_SANDBOX_SESSIONS": str(self.tmp / "sessions")})
        p.start()
        self.addCleanup(p.stop)

    def test_lifecycle_across_processes(self):
        s = start(name="t1", current=True)
        try:
            self.assertTrue(s.alive)
            self.assertIn("fake", s.version)
            self.assertEqual(sess.current_name(), "t1")
            self.assertEqual(s.eval("reaper.CountTracks(0)"), 0)

            # another process attaches to the current session and changes the project
            code = ("import sys; sys.path.insert(0, %r)\n"
                    "from reaper_sandbox import Session\n"
                    "s = Session.attach()\n"
                    "print(s.eval('reaper.InsertTrackAtIndex(0, true) reaper.GetSetMediaTrackInfo_String("
                    "reaper.GetTrack(0, 0), \"P_NAME\", \"Drums\", true) return reaper.CountTracks(0)'))\n") % str(ROOT / "src")
            out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env=os.environ)
            self.assertEqual(out.stdout.strip(), "1", out.stderr)

            st = s.state()
            self.assertEqual([t["name"] for t in st["tracks"]], ["Drums"])

            reply = s.lua("error('boom')")
            self.assertFalse(reply["ok"])
            self.assertIn("boom", reply["error"])
            with self.assertRaises(LuaError) as cm:
                s.eval("local x = nil; return x.y")
            self.assertIn("traceback", cm.exception.traceback)

            # a function result runs as a coroutine, so S.sleep works
            self.assertEqual(s.eval("return function(S) S.sleep(0.1) S.log('slept') return 7 end"), 7)

            saved = s.save(self.tmp / "out" / "song.rpp")
            self.assertIn('NAME "Drums"', saved.read_text())
            self.assertEqual(Session.list()[0]["name"], "t1")
        finally:
            s.stop()
        self.assertFalse(s.alive)
        self.assertIsNone(sess.current_name())
        self.assertEqual(Session.list(), [])

    def test_open_project_and_context_manager(self):
        rpp = self.tmp / "in.rpp"
        rpp.write_text('<REAPER_PROJECT\n  <TRACK\n    NAME "Bass"\n  >\n  <TRACK\n    NAME "Keys"\n  >\n>\n')
        with start(open=rpp) as s:
            self.assertEqual([t["name"] for t in s.state()["tracks"]], ["Bass", "Keys"])
            self.assertEqual(s.state()["project"], str(rpp))
            name = s.name
        self.assertFalse(s.alive)
        with self.assertRaises(SessionNotFound):
            Session.attach(name)

    def test_stop_from_another_process(self):
        s = start(name="t3")
        Session.attach("t3").stop()  # a separate Session object, as `session stop` would use
        self.assertFalse(s.alive)
        s._inst.stop()  # reap the child processes this test process started

    def test_name_in_use(self):
        s = start(name="dup")
        try:
            with self.assertRaises(SessionError):
                start(name="dup")
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
