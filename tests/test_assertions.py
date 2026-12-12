from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reaper_sandbox import assertions, audio


class Assertions(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.samples = audio.signal("sine", 1, 48000, -12, channels=2)
        self.wav = audio.write_wav(Path(self.work.name) / "one.wav", self.samples, 48000)

    def test_metrics(self):
        self.assertTrue(assertions.metric(self.wav, "peak_dbfs", -12, .1)[0])
        self.assertFalse(assertions.metric(self.wav, "peak_dbfs", -6, .1)[0])
        for key in ("missing", "dc_offset", "file"):
            with self.assertRaises(ValueError):
                assertions.metric(self.wav, key, 0)
        with self.assertRaises(ValueError):
            assertions.metric(self.wav, "peak_dbfs", 0, float("inf"))

    def test_reference(self):
        self.assertTrue(assertions.reference(self.wav, self.wav)[0])
        for samples, rate in [(self.samples[:-1], 48000), (self.samples, 44100),
                              (self.samples * .5, 48000), (self.samples[:, :1], 48000)]:
            other = audio.write_wav(Path(self.work.name) / "other.wav", samples, rate)
            self.assertFalse(assertions.reference(other, self.wav)[0])
