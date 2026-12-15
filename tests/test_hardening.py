"""Hardening: what REAPER inherits from the host, --env pass-through, and stopping REAPER cleanly."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import cli_session, sandbox  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))


class EnvTest(unittest.TestCase):
    def test_host_env_keeps_only_the_basics(self):
        host = {"PATH": "/bin", "LANG": "C.UTF-8", "LC_ALL": "C", "TZ": "UTC", "GITHUB_TOKEN": "secret",
                "AWS_SECRET_ACCESS_KEY": "x", "LD_PRELOAD": "/evil.so", "DBUS_SESSION_BUS_ADDRESS": "unix:x",
                "PULSE_SERVER": "x", "DISPLAY": ":0", "HOME": "/home/me"}
        with mock.patch.dict(os.environ, host, clear=True):
            self.assertEqual(sandbox.host_env(), {"PATH": "/bin", "LANG": "C.UTF-8", "LC_ALL": "C", "TZ": "UTC"})

    def test_env_flag_passes_a_host_value_by_name(self):
        with mock.patch.dict(os.environ, {"WORKSPACE": "/w"}):
            self.assertEqual(cli_session.parse_env(["WORKSPACE", "A=1", "B=x=y", "C="]),
                             {"WORKSPACE": "/w", "A": "1", "B": "x=y", "C": ""})

    def test_env_flag_unset_name_is_a_usage_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(cli_session.CliError) as cm:
                cli_session.parse_env(["NOPE"])
        self.assertEqual(cm.exception.code, cli_session.USAGE)
        self.assertIn("NOPE=VALUE", cm.exception.hint)

    def test_env_flag_empty_key(self):
        with self.assertRaises(cli_session.CliError):
            cli_session.parse_env(["=1"])


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, lua5.4 and wmctrl")
class StopTest(unittest.TestCase):
    def cfg(self, lua: str, **kw) -> sandbox.RunConfig:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        return sandbox.RunConfig(reaper_dir=FAKE, plugins_dir=Path("/nonexistent"), startup_lua=lua,
                                 root=root / "run", env={"FAKE_REAPER_REALTIME": "1"}, **kw)

    def lib(self) -> str:
        return f"local S = dofile({str(sandbox.LUA_DIR / 'sandbox.lua')!r})\n"

    def test_reaper_quits_when_asked_after_finishing(self):
        inst = sandbox.Instance(self.cfg(self.lib() + "S.run(function(S) S.check('ran', true) end)\n"))
        inst.log = lambda m: None
        inst.start()
        try:
            deadline = time.monotonic() + 15
            while not (inst.out / "result.json").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(inst.alive, "REAPER should stay open after writing its results")
            self.assertEqual(inst.quit(), "quit")
        finally:
            inst.stop()
        self.assertFalse(inst.root.exists())

    def test_every_harness_quits_cleanly(self):
        """The one-shot harnesses publish results through diagnostics.lua; they must still quit when asked."""
        import contextlib
        import io

        from reaper_sandbox import runners

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        script = tmp / "h.lua"
        script.write_text("return function(S) S.check('ran', true) end\n")
        # real REAPER stays open after the harness; the fake one exits when nothing is deferred, so keep it busy
        lua = ("local function idle() reaper.defer(idle) end idle()\n"
               + runners.script_harness(lib_path=sandbox.LUA_DIR / "sandbox.lua", script_path=script))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            out = sandbox.run(self.cfg(lua))
        self.assertEqual(out["status"], "done")
        self.assertNotIn("did not quit", buf.getvalue())

    def test_reaper_that_never_finishes_is_terminated(self):
        # no S.finish, so nothing listens for quit.txt; the loop keeps REAPER busy forever
        lua = "local function f() reaper.defer(f) end f()\n"
        inst = sandbox.Instance(self.cfg(lua))
        inst.log = lambda m: None
        inst.start()
        try:
            time.sleep(0.3)
            self.assertIn(inst.quit(grace=0.3), ("terminated", "killed"))
            self.assertFalse(inst.alive)
        finally:
            inst.stop()

    def test_stop_all_kills_running_instances(self):
        lua = "local function f() reaper.defer(f) end f()\n"
        inst = sandbox.Instance(self.cfg(lua))
        inst.log = lambda m: None
        inst.start()
        try:
            self.assertIn(inst, sandbox._live)
            sandbox.stop_all()
            inst.reaper.wait(timeout=5)
            self.assertFalse(inst.alive)
        finally:
            inst.stop()
        self.assertNotIn(inst, sandbox._live)

    def test_reaper_does_not_see_host_secrets(self):
        lua = (self.lib() + "S.run(function(S) S.log('token=' .. tostring(os.getenv('SECRET_TOKEN'))) "
               "S.log('passed=' .. tostring(os.getenv('PASSED'))) end)\n")
        cfg = self.cfg(lua)
        cfg.env["PASSED"] = "yes"
        with mock.patch.dict(os.environ, {"SECRET_TOKEN": "hunter2"}):
            out = sandbox.run(cfg)
        self.assertEqual(out["status"], "done")
        self.assertIn("token=nil", out["result"]["log"])
        self.assertIn("passed=yes", out["result"]["log"])


    def test_sigterm_cleans_up_like_ctrl_c(self):
        """A cancelled CI job sends SIGTERM: REAPER, its display and the temp folder must not outlive the CLI."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        script = tmp / "hang.lua"
        script.write_text("return function(S) S.sleep(600) end\n")
        run_tmp = tmp / "t"
        run_tmp.mkdir()
        env = {**os.environ, "TMPDIR": str(run_tmp), "PYTHONPATH": str(ROOT / "src")}
        proc = subprocess.Popen([sys.executable, "-m", "reaper_sandbox", "script", str(script), "--reaper-dir", str(FAKE),
                                 "--plugins-dir", "/nonexistent", "--license", "", "--env", "FAKE_REAPER_REALTIME=1"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.monotonic() + 20
        while not list(run_tmp.glob("reaper-sandbox-*/out/reaper.log")) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.5)
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 130, out)
        self.assertEqual(list(run_tmp.iterdir()), [], out)


if __name__ == "__main__":
    unittest.main()
