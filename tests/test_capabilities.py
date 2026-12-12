import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reaper_sandbox import capabilities


class Capabilities(unittest.TestCase):
    def query(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = capabilities.main(args)
        return code, json.loads(buf.getvalue())

    @patch.object(capabilities.setup_env, "setup", side_effect=AssertionError)
    def test_inventory(self, setup):
        rc, data = self.query()
        self.assertEqual(rc, 0)
        self.assertIn("test", data["commands"])
        self.assertIn("cached_extensions", data["host"])
        self.assertEqual(data["schema"], 1)
        setup.assert_not_called()

    def test_require(self):
        rc, data = self.query("--require", "audio", "render")
        self.assertEqual(rc, 0)
        self.assertTrue(data["available"])
        fields = {a["name"]: a for a in data["arguments"]}
        self.assertTrue(fields["out"]["required"])
        self.assertTrue(fields["jsfx"]["repeatable"])
        self.assertEqual(self.query("--require", "audio", "unknown")[0], 1)
