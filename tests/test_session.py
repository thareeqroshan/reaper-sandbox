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

from reaper_sandbox import backend, sandbox, session as sess  # noqa: E402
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

    @unittest.skipUnless(os.name == "nt", "Windows private sessions")
    def test_windows_refuses_foreign_install_or_replaced_session(self):
        with self.assertRaisesRegex(PermissionError, "private REAPER"):
            Session.start("test", reaper_dir=self.tmp / "other")
        root = self.tmp / "test"
        root.mkdir()
        record = {"name": "test", "root": str(root), "out": str(root / "out"),
                  "app": str(root / "REAPER"), "display": "reaper-sandbox-" + "1" * 32}
        stale = Session(record)
        (root / "session.json").write_text(json.dumps({**record, "display": "reaper-sandbox-" + "2" * 32}))
        with self.assertRaisesRegex(SessionError, "replaced"):
            stale.stop()
        self.assertTrue((root / "session.json").exists())


@unittest.skipUnless(os.name == "nt", "Win32 process and desktop APIs")
class WindowsSessionTest(unittest.TestCase):
    def test_new_desktop_without_windows_is_not_a_startup_failure(self):
        import secrets

        name = "reaper-sandbox-" + secrets.token_hex(16)
        desktop = backend._check(backend._u.CreateDesktopW(name, None, None, 0, backend._GENERIC_ALL, None))
        self.addCleanup(backend._u.CloseDesktop, desktop)
        with tempfile.TemporaryDirectory() as d, backend.windows({"DISPLAY": name}, os.getpid(), Path(d)) as wins:
            self.assertEqual(wins, [])

    def test_physical_desktop_is_not_a_capture_target(self):
        with mock.patch.object(backend._u, "OpenDesktopW") as open_desktop:
            with self.assertRaisesRegex(OSError, "private"):
                backend._capture({"DISPLAY": "Default"}, os.getpid(), "root")
            open_desktop.assert_not_called()

    def test_newest_ignores_foreign_windows_and_topmost_pins(self):
        from contextlib import nullcontext

        def enumerate_windows(desk, visit, data):
            for h in (11, 12, 13, 14):
                visit(h, data)
            return True

        titles = {13: "JS: Newest", 14: "VST: Older"}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(backend, "_desktop", return_value=nullcontext(1)), \
                mock.patch.object(backend._u, "EnumDesktopWindows", side_effect=enumerate_windows), \
                mock.patch.object(backend._u, "IsWindowVisible", return_value=True), \
                mock.patch.object(backend, "_owned", side_effect=lambda h, p: h != 11), \
                mock.patch.object(backend, "_class", side_effect=lambda h: "RPTopmostButton" if h == 12 else "#32770"), \
                mock.patch.object(backend, "_title", side_effect=titles.__getitem__), \
                mock.patch.object(backend, "capture_window", return_value="ok") as capture:
            out = Path(d)
            (out / "shotreq_1.txt").write_text("test\n*\n")
            env = {"DISPLAY": "test"}
            with backend.windows(env, 42, out) as wins:
                sandbox.handle_shots(env, 42, wins, out)
            capture.assert_called_once_with(env, 42, 13, out / "test.png")

    def test_hung_capture_returns_without_a_late_write(self):
        import threading

        import numpy as np

        release = threading.Event()
        finished = threading.Event()

        def stuck(*args):
            release.wait(3)
            finished.set()
            return np.arange(12, dtype=np.uint8).reshape(2, 2, 3)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(backend, "_capture", side_effect=stuck), \
                mock.patch.object(backend, "_CAPTURE_TIMEOUT", 0.1):
            path = Path(d) / "shot.png"
            try:
                message = backend.capture_window({}, 1, 2, path)
                self.assertIn("timed out", message)
                self.assertFalse(finished.is_set())
            finally:
                release.set()
            self.assertTrue(finished.wait(2))
            self.assertFalse(path.exists())

    def test_pid_reuse_never_sends_quit_or_ends_a_job(self):
        record = {"display": "reaper-sandbox-" + "a" * 32, "pids": {"reaper": 42}, "starts": {"reaper": "1"}}
        quit_request = mock.Mock()
        with mock.patch.object(backend, "_k") as kernel, mock.patch.object(backend, "_created", return_value="2"), \
                mock.patch.object(backend, "_active", return_value=1):
            kernel.WaitForSingleObject.return_value = backend._WAIT_TIMEOUT
            self.assertFalse(backend.alive(record))
            with self.assertRaisesRegex(OSError, "identity changed"):
                backend.stop_session(record, quit_request)
            quit_request.assert_not_called()
            kernel.TerminateJobObject.assert_not_called()
            kernel.TerminateProcess.assert_not_called()

    def test_external_fx_cannot_seed_the_shared_index(self):
        with tempfile.TemporaryDirectory() as d:
            app, base = Path(d) / "instance", Path(d) / "base"
            fx = base / "Plugins" / "FX"
            fx.mkdir(parents=True)
            for name in ("reaeq.dll", "reasynth.dll"):
                (fx / name).touch()
            app.mkdir()
            index = app / "reaper-vstplugins64.ini"
            index.write_text("[vstcache]\nreaeq.dll=1\nreasynth.dll=2\noutside.dll=3\n")
            with self.assertRaisesRegex(OSError, "unexpected plug-ins"):
                backend.cache_fx(app, base)
            self.assertFalse((base / index.name).exists())

    def test_lua_reply_survives_a_sharing_violation(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "inbox").mkdir()
            s = Session({"name": "test", "root": d, "out": d, "display": "private"})

            def respond(path, text):
                (out / f"resp_{path.stem}.json").write_text('{"ok":true,"result":42}')

            read = Path.read_text
            busy = True

            def read_once_unlocked(path, **kwargs):
                nonlocal busy
                if busy:
                    busy = False
                    raise PermissionError(13, "busy")
                return read(path, **kwargs)

            with mock.patch.object(backend, "alive", return_value=True), \
                    mock.patch.object(sess.sandbox, "write_atomic", side_effect=respond), \
                    mock.patch.object(Path, "read_text", read_once_unlocked):
                self.assertEqual(s.eval("6*7"), 42)
            self.assertFalse(list(out.glob("resp_*.json")))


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
