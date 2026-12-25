import sys
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reaper_sandbox import cli, sandbox


class Isolation(unittest.TestCase):
    def test_isolate_has_one_run_and_destination_per_file(self):
        def fake(cfg):
            tests = [{"name": Path(f).stem, "file": f, "status": "passed", "check_from": 1, "check_to": 1}
                     for f in cfg.env["REAPER_SANDBOX_TESTS"].splitlines()]
            return {"status": "done", "tag": cfg.tag, "result": {"checks": [{"ok": True}], "tests": tests}}

        with tempfile.TemporaryDirectory() as root, patch.object(sandbox, "run", side_effect=fake) as run:
            for n in range(3):
                (Path(root) / f"t_{n}.lua").touch()
            cwd = os.getcwd()
            try:
                os.chdir(root)
                rc = cli.main(["test", root, "-j", "2", "--isolate", "--record", "run.mp4", "--timeout", "11",
                               "--reaper-dir", str(Path(__file__).parent / "fake_reaper")])
            finally:
                os.chdir(cwd)
            self.assertEqual(rc, 0)
            configs = [call.args[0] for call in run.call_args_list]
            self.assertEqual(len(configs), 3)
            self.assertEqual(len({c.shots_dir for c in configs}), 3)
            self.assertEqual(len({c.record[0] for c in configs}), 3)
            for c in configs:
                self.assertEqual(len(c.env["REAPER_SANDBOX_TESTS"].splitlines()), 1)
                self.assertEqual(c.timeout, 11)

    def test_stuck_dialog_does_not_repeat_confirmation(self):
        state = dict(done=set(), seen={}, logged=set(), used=set())
        with tempfile.TemporaryDirectory() as root, patch.object(sandbox.backend, "press") as send, \
                patch.object(sandbox.time, "monotonic") as clock:
            (Path(root) / "answers.txt").write_text("Prompt\tbutton:ok\n")
            for clock.return_value in (0, 1, 3, 6, 9):
                sandbox.handle_dialogs({}, 7, [("x", 7, "Prompt"), ("y", 8, "Prompt")],
                                       Path(root), state, lambda _: None)
            self.assertEqual([c.args[-1] for c in send.call_args_list], ["Return", "Escape", "Escape"])
