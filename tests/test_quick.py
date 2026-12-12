from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reaper_sandbox import quick, setup_env


class QuickStart(unittest.TestCase):
    def test_explicit_apt(self):
        with patch.object(setup_env, "missing_tools", return_value=["xvfb"]), \
                patch.object(setup_env, "setup") as setup:
            with self.assertRaises(SystemExit):
                quick.main(["doctor"])
            setup.assert_not_called()

    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup_env, "CACHE", Path(d)), \
                patch.object(setup_env, "missing_tools", return_value=[]), \
                patch.object(setup_env, "setup", return_value=0) as setup, \
                patch.object(quick.cli, "main", return_value=1) as run:
            self.assertEqual(quick.main(["--apt", "jsfx", "gain.jsfx", "--shot", "ui"]), 1)
            setup.assert_called_once_with(apt=True)
            run.assert_called_once_with(["jsfx", "gain.jsfx", "--shot", "ui"])
