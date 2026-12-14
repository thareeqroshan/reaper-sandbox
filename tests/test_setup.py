import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from reaper_sandbox import setup_env

ROOT = Path(__file__).resolve().parents[1]


class InstalledVersionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        reaper_dir = self.tmp / "reaper_linux_x86_64" / "REAPER"
        patches = [
            mock.patch.object(setup_env, "REAPER_DIR", reaper_dir),
            mock.patch.object(setup_env, "VERSION_FILE", reaper_dir.parent / ".reaper-version"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.reaper_dir = reaper_dir

    def test_nothing_installed(self):
        self.assertIsNone(setup_env.installed_version())

    def test_cache_without_marker_is_unknown(self):
        self.reaper_dir.mkdir(parents=True)
        (self.reaper_dir / "reaper").touch()
        self.assertEqual(setup_env.installed_version(), "unknown")

    def test_marker_is_read(self):
        self.reaper_dir.mkdir(parents=True)
        (self.reaper_dir / "reaper").touch()
        setup_env.VERSION_FILE.write_text("731\n")
        self.assertEqual(setup_env.installed_version(), "731")


class ActionArgsTest(unittest.TestCase):
    """action.yml's `run` input must be split into arguments, never evaluated by a shell."""

    def run_args(self, value: str) -> list[str]:
        bindir = Path(tempfile.mkdtemp())
        fake = bindir / "reaper-sandbox"
        fake.write_text("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        fake.chmod(0o755)
        env = {**os.environ, "RUN_ARGS": value, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "run_args.py")], env=env,
                             capture_output=True, text=True, check=True).stdout
        import json
        return json.loads(out)

    def test_quotes_split_like_a_shell(self):
        self.assertEqual(self.run_args('test "my tests" -j 2'), ["test", "my tests", "-j", "2"])

    def test_shell_syntax_is_not_run(self):
        self.assertEqual(self.run_args("doctor; echo pwned $(id) $HOME"),
                         ["doctor;", "echo", "pwned", "$(id)", "$HOME"])


if __name__ == "__main__":
    unittest.main()
