from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reaper_sandbox import backend, theme


@unittest.skipUnless(shutil.which("ffmpeg" if os.name == "nt" else "compare"), "requires FFmpeg or ImageMagick")
class VisualDiff(unittest.TestCase):
    def test_pixel_budget_and_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, d = [Path(tmp) / (name + ".png") for name in "abd"]
            if os.name == "nt":
                import numpy as np
                pixels = np.full((2, 2, 3), (255, 0, 0), dtype=np.uint8)
                a.write_bytes(backend._png(pixels))
                pixels[0, 0] = (0, 0, 255)
                b.write_bytes(backend._png(pixels))
                self.assertFalse(theme.compare(a, Path(tmp) / "missing.png", d, 0)["passed"])
            else:
                subprocess.run(["convert", "-size", "2x2", "xc:red", str(a)], check=True)
                self.assertFalse(theme.compare(a, b, d, 0)["passed"])
                subprocess.run(["convert", str(a), "-fill", "blue", "-draw", "point 0,0", str(b)], check=True)
            self.assertTrue(theme.compare(a, a, d, 0)["passed"])
            self.assertEqual(theme.compare(a, b, d, 0)["changed_pixels"], 1)
            self.assertTrue(theme.compare(a, b, d, 1)["passed"])
            if os.name == "nt":
                b.write_bytes(backend._png(pixels.repeat(2, axis=0)))
            else:
                subprocess.run(["convert", "-size", "4x4", "xc:red", str(b)], check=True)
            self.assertFalse(theme.compare(a, b, d, 100)["passed"])
