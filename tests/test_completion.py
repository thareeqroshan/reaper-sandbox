"""Shell completion scripts: generated from the parser, valid for each shell, and completing the right words."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import cli, completion  # noqa: E402


def script(shell: str) -> str:
    return completion.SHELLS[shell](cli.build_parser())


class BashTest(unittest.TestCase):
    def complete(self, *words: str) -> list[str]:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.bash"
            f.write_text(script("bash"))
            words_q = " ".join(f"'{w}'" for w in words)
            code = (f"source {f}; COMP_WORDS=(reaper-sandbox {words_q}); COMP_CWORD=$((${{#COMP_WORDS[@]}}-1)); "
                    "_reaper_sandbox; printf '%s\\n' \"${COMPREPLY[@]}\"")
            r = subprocess.run(["bash", "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=30,
                               env={**os.environ, "PATH": f"/nonexistent:{os.environ['PATH']}"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_commands_subcommands_options_and_choices(self):
        self.assertIn("render", self.complete(""))
        self.assertEqual(sorted(self.complete("session", "st")), ["start", "stop"])
        self.assertIn("--template", self.complete("session", "start", "--"))
        self.assertEqual(sorted(self.complete("render", "--format", "")), ["flac", "mp3", "ogg", "wav"])
        self.assertIn("--last-failed", self.complete("test", "--"))
        self.assertEqual(sorted(self.complete("completion", "")), ["bash", "fish", "zsh"])
        self.assertIn("examples", self.complete("test", "exam"))  # file names for arguments

    def test_syntax(self):
        r = subprocess.run(["bash", "-n"], input=script("bash"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class OtherShellsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("zsh"), "needs zsh")
    def test_zsh_syntax(self):
        r = subprocess.run(["zsh", "-n"], input=script("zsh"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(script("zsh").startswith("#compdef reaper-sandbox"))

    @unittest.skipUnless(shutil.which("fish"), "needs fish")
    def test_fish(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.fish"
            f.write_text(script("fish"))
            r = subprocess.run(["fish", "-c", f"source {f}; complete -C 'reaper-sandbox session st'"],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(line.split("\t")[0] for line in r.stdout.splitlines()), ["start", "stop"])

    def test_cli_prints_it(self):
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(["completion", "bash"]), 0)
        self.assertIn("complete -o filenames -F _reaper_sandbox reaper-sandbox", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
