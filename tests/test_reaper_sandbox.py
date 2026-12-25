"""Tests for reaper-sandbox that run without REAPER.

Unit tests cover the pure parts. The end-to-end tests run the real orchestration (Xvfb, the generated harnesses,
the Lua helper library, the suite runner, result collection) against tests/fake_reaper, a small Lua stand-in for
REAPER's API. They are skipped when Xvfb or lua5.4 is missing. CI also runs the examples against real REAPER.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from reaper_sandbox import audio, cli, dialogs, runners, sandbox, setup_env  # noqa: E402

FAKE = ROOT / "tests" / "fake_reaper"
EX = ROOT / "examples"
HAVE_LUAC = shutil.which("luac5.4") is not None
HAVE_E2E = all(shutil.which(t) for t in ("Xvfb", "lua5.4", "wmctrl"))


def luac_ok(code: str) -> tuple[bool, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as f:
        f.write(code)
    res = subprocess.run(["luac5.4", "-p", f.name], capture_output=True, text=True)
    Path(f.name).unlink()
    return res.returncode == 0, res.stderr


class TestDialogs(unittest.TestCase):
    def test_main_and_fx_windows_are_skipped(self):
        for t in ("REAPER v7.24 - [unsaved project]", "JS: Tiny Gain", "FX: Track 1", "Scanning plug-ins"):
            self.assertEqual(dialogs.decide(t, 99, None).kind, "skip", t)

    def test_evaluation_reminder_with_version_in_title(self):
        title = "About REAPER v7.86/linux-x86_64 rev f6d046 (Nov 13 2026)"
        self.assertEqual(dialogs.decide(title, 1.0, None).kind, "wait")
        self.assertEqual(dialogs.decide(title, 6.0, None).keys, ("Return",))
        self.assertEqual(dialogs.decide("[unsaved project] - REAPER v7.86 - EVALUATION LICENSE", 9, None).kind, "skip")

    def test_evaluation_reminder_waits_for_countdown(self):
        self.assertEqual(dialogs.decide("About REAPER", 1.0, None).kind, "wait")
        self.assertEqual(dialogs.decide("About REAPER", 6.0, None).keys, ("Return",))

    def test_answers(self):
        self.assertEqual(dialogs.decide("Rename", 0, "button:cancel").keys, ("Escape",))
        self.assertEqual(dialogs.decide("Rename", 0, "button:ok").keys, ("Return",))
        a = dialogs.decide("Rename", 0, "Kick_01")
        self.assertEqual((a.kind, a.text), ("type", "Kick_01"))

    def test_unanswered_dialog_gets_escape_after_grace(self):
        self.assertEqual(dialogs.decide("Script error", 2, None).kind, "wait")
        self.assertEqual(dialogs.decide("Script error", 9, None).keys, ("Escape",))

    def test_known_safe_prompt_is_accepted(self):
        self.assertEqual(dialogs.decide("Portable installation", 0, None).keys, ("Return",))

    def test_first_device_question_does_not_open_preferences(self):
        self.assertEqual(dialogs.decide("You have not yet selected an audio device.", 0, None).keys, ("No",))

    def test_parse_answers(self):
        self.assertEqual(dialogs.parse_answers("Rename\tKick\nbad line\n\tx\n"), [("Rename", "Kick")])


class TestHelpers(unittest.TestCase):
    def test_parse_install(self):
        i = sandbox.parse_install("Effects/My Plugin:Effects/tRoshan/My Plugin/")
        self.assertEqual((i.src, i.dest), (Path("Effects") / "My Plugin", "Effects/tRoshan/My Plugin"))
        self.assertEqual(sandbox.parse_install("a.jsfx").dest, "")

    def test_install_drive_colon_and_destination_are_distinct(self):
        source = Path(r"D:\My plug-ins\guitar.jsfx")
        self.assertEqual(sandbox.parse_install(str(source)), sandbox.Install(source, ""))
        self.assertEqual(sandbox.parse_install(str(source) + r":Effects\My FX"), sandbox.Install(source, "Effects/My FX"))

    def test_default_dest(self):
        self.assertEqual(sandbox.default_dest(EX / "jsfx"), "Effects/jsfx")
        self.assertEqual(sandbox.default_dest(EX / "scripts" / "make_tracks.lua"), "Scripts/Sandbox")
        self.assertEqual(sandbox.default_dest(EX / "jsfx" / "tiny_gain.jsfx"), "Effects/Sandbox")

    def test_reaper_ini_uses_dummy_audio(self):
        ini = sandbox.reaper_ini(48000, 256, now=1)
        mode = "mode=4" if os.name == "nt" else "linux_audio_mode=2"
        for line in (mode, "audiocloseinactive=0", "dummy_srate=48000", "dummy_blocksize=256", "verchk=0"):
            self.assertIn(line, ini)

    def test_reaper_window_fills_screen(self):
        ini = sandbox.reaper_ini(48000, 256, now=1, screen="1280x720x24")
        self.assertIn("wnd_w=1280", ini)
        self.assertIn("wnd_h=720", ini)

    def test_caption_filter(self):
        with tempfile.TemporaryDirectory() as d:
            f = sandbox.caption_filter([(0.0, 1.5, "Create tracks"), (1.5, 3.0, "100% done")], Path(d), None)
            self.assertEqual(f.count("drawtext="), 2)
            self.assertIn("between(t,1.50,3.00)", f)
            self.assertEqual((Path(d) / "caption_1.txt").read_text(), "100% done")

    def test_slider_count(self):
        self.assertEqual(sandbox.jsfx_slider_count(EX / "jsfx" / "tiny_gain.jsfx"), 2)

    def test_probe_source(self):
        src = (EX / "jsfx" / "tiny_gain.jsfx").read_text()
        probe, sections = sandbox.jsfx_probe_source(src)
        self.assertTrue(probe.startswith("options:gmem=reaper_sandbox_probe\n"))
        self.assertIn("@slider\ngmem[1] = 7413;", probe)
        self.assertIn("@sample\ngmem[3] = 7413;", probe)
        self.assertRegex(probe, r"@gfx 320 120\ngmem\[4\] = 7413;")
        self.assertEqual(sections, [n for n in sandbox.PROBE_SECTIONS if "@" + n in src])
        # a JSFX with its own gmem namespace, or no code at all, is left alone
        self.assertIsNone(sandbox.jsfx_probe_source("desc:x\noptions:gmem=mine\n@init\n"))
        self.assertIsNone(sandbox.jsfx_probe_source("desc:x\nslider1:0<0,1>a\n"))

    def test_shard_round_robin(self):
        self.assertEqual(cli.shard([1, 2, 3, 4, 5], 2), [[1, 3, 5], [2, 4]])
        self.assertEqual(cli.shard([1], 4), [[1]])

    def test_collect_tests(self):
        with tempfile.TemporaryDirectory() as root:
            for name in ("t_tracks.lua", "extra.lua", "t_gain.lua"):
                (Path(root) / name).touch()
            self.assertEqual([p.name for p in cli.collect_tests([root])], ["t_gain.lua", "t_tracks.lua"])
            self.assertEqual([p.name for p in cli.collect_tests([root], "track")], ["t_tracks.lua"])

    def test_params_and_env(self):
        self.assertEqual(cli.parse_params(["0=6", "3=-1.5"]), [(0, 6.0), (3, -1.5)])
        self.assertEqual(cli.parse_env(["A=b=c"]), {"A": "b=c"})
        with self.assertRaises(cli.cli_session.CliError):
            cli.parse_params(["6"])

    def test_copy_install_brings_imports_and_scripts(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d) / "src" / "My FX"
            pkg.mkdir(parents=True)
            (pkg / "fx.jsfx").write_text("desc:x\n")
            (pkg / "kit.jsfx-inc").write_text("@init\n")
            (pkg / "helper.lua").write_text("-- x\n")
            app = Path(d) / "app"
            sandbox.copy_install(app, sandbox.Install(pkg / "fx.jsfx", "Effects/T"))
            self.assertTrue((app / "Effects/T/kit.jsfx-inc").exists())
            written = sandbox.copy_install(app, sandbox.Install(pkg, ""))
            self.assertEqual(written, ["Effects/My FX", "Scripts/My FX"])
            self.assertTrue((app / "Scripts/My FX/helper.lua").exists())
            self.assertFalse((app / "Scripts/My FX/fx.jsfx").exists())


class TestFetch(unittest.TestCase):
    def test_checksum_verified(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "blob"
            src.write_bytes(b"reaper")
            good = hashlib.sha256(b"reaper").hexdigest()
            setup_env.fetch(src.as_uri(), Path(d) / "out" / "ok", good)
            self.assertEqual((Path(d) / "out" / "ok").read_bytes(), b"reaper")
            with self.assertRaises(ValueError):
                setup_env.fetch(src.as_uri(), Path(d) / "out" / "bad", "0" * 64)
            self.assertFalse((Path(d) / "out" / "bad").exists())
            self.assertEqual([p.name for p in (Path(d) / "out").iterdir()], ["ok"])  # no temp files left

    def test_reaper_url(self):
        suffix = "x64-install.exe" if os.name == "nt" else "linux_x86_64.tar.xz"
        self.assertEqual(setup_env.reaper_url("786"), f"https://www.reaper.fm/files/7.x/reaper786_{suffix}")


@unittest.skipUnless(HAVE_LUAC, "luac5.4 not installed")
class TestGeneratedLua(unittest.TestCase):
    lib = sandbox.LUA_DIR / "sandbox.lua"
    odd = Path("/tmp/odd ]] path/with ]=] brackets.lua")  # must not break the long strings

    def test_library_and_suite_compile(self):
        for f in ("sandbox.lua", "suite.lua"):
            ok, err = luac_ok((sandbox.LUA_DIR / f).read_text())
            self.assertTrue(ok, err)

    def test_harnesses_compile(self):
        cases = [
            runners.jsfx_harness(lib_path=self.lib, jsfx_name='a"b.jsfx', params=[(0, 1.5)], duration=0.5,
                                 shot_name="ui", eval_lua=self.odd, probe_name="p.jsfx", probe_sections=["init", "sample"]),
            runners.jsfx_harness(lib_path=self.lib, jsfx_name="x.jsfx", params=[], duration=0.1),
            runners.reascript_harness(lib_path=self.lib, script_path=self.odd, setup_path=self.odd, wait_sec=1,
                                      shot_name="gui", shot_title="My Window"),
            runners.script_harness(lib_path=self.lib, script_path=self.odd),
            runners.suite_harness(suite_lua=sandbox.LUA_DIR / "suite.lua"),
        ]
        for code in cases:
            ok, err = luac_ok(code)
            self.assertTrue(ok, err + "\n" + code)

    def test_long_string_escapes(self):
        self.assertEqual(runners.lua_long_string("a]]b"), "[=[a]]b]=]")


class TestAudio(unittest.TestCase):
    def test_sine_loudness_and_peaks(self):
        r = audio.analyze(audio.signal("sine", 3, 48000, -20, 1000), 48000)
        self.assertAlmostEqual(r["integrated_lufs"], -23.0, delta=0.1)
        self.assertAlmostEqual(r["peak_dbfs"], -20.0, delta=0.01)
        self.assertEqual(r["dominant_hz"], 1000.0)
        self.assertFalse(r["silent"])

    def test_silence_and_clipping(self):
        self.assertTrue(audio.analyze(audio.signal("silence", 1), 48000)["silent"])
        self.assertGreater(audio.analyze(audio.signal("sine", 1, level_db=3), 48000)["clipped_samples"], 0)

    def test_wav_roundtrip_and_null(self):
        x = audio.signal("noise", 0.5, 44100, -6, channels=2)
        with tempfile.TemporaryDirectory() as d:
            for bits, floor in ((16, -80), (24, -130), (32, -140)):
                p = audio.write_wav(Path(d) / f"{bits}.wav", x, 44100, bits)
                y, sr = audio.read_wav(p)
                self.assertEqual((sr, y.shape), (44100, x.shape))
                self.assertTrue(audio.null_test(x, y, floor)["passed"], bits)
        self.assertFalse(audio.null_test(x, x * 0.5)["passed"])

    def test_signals(self):
        for kind in ("sine", "sweep", "impulse", "noise", "pink"):
            x = audio.signal(kind, 0.2, 48000, -6)
            self.assertAlmostEqual(float(abs(x).max()), 10 ** (-6 / 20), places=3, msg=kind)


@unittest.skipUnless(HAVE_E2E, "needs Xvfb, wmctrl and lua5.4")
class TestEndToEnd(unittest.TestCase):
    def run_cli(self, *args: str) -> tuple[int, str, dict]:
        with tempfile.TemporaryDirectory() as d:
            out_json = Path(d) / "r.json"
            buf = io.StringIO()
            cwd = os.getcwd()
            os.chdir(d)  # the test command writes test-results/ and .reaper-sandbox/ here
            self.addCleanup(os.chdir, cwd)
            with redirect_stdout(buf), redirect_stderr(buf):
                rc = cli.main([*args, "--reaper-dir", str(FAKE), "--plugins-dir", "/nonexistent",
                               "--shots-dir", str(Path(d) / "shots"), "--json", str(out_json), "--timeout", "30"])
            data = json.loads(out_json.read_text()) if out_json.exists() else {}
        return rc, buf.getvalue(), data

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_record_with_captions(self):
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / "h.lua"
            harness.write_text('return function(S) os.execute("sleep 1") S.record_start() S.caption("one") os.execute("sleep 1") S.caption("two") '
                               'os.execute("sleep 1") S.check("ran", true) end')
            video = Path(d) / "v.mp4"
            rc, out, _ = self.run_cli("script", str(harness), "--record", str(video))
            self.assertEqual(rc, 0, out)
            self.assertIn("2 caption(s)", out)
            self.assertTrue(video.exists() and video.stat().st_size > 0, out)

    def test_audio_render_passthrough_nulls(self):
        with tempfile.TemporaryDirectory() as d:
            src = audio.write_wav(Path(d) / "in.wav", audio.signal("sweep", 0.5, 48000), 48000)
            out = Path(d) / "out.wav"
            rc, text, _ = self.run_cli("audio", "render", "--input", str(src), "--out", str(out), "--reference", str(src))
            self.assertEqual(rc, 0, text)
            self.assertIn('"passed": true', text)

    def test_jsfx_mode(self):
        rc, out, data = self.run_cli("jsfx", str(EX / "jsfx" / "tiny_gain.jsfx"), "--param", "0=6")
        self.assertEqual(rc, 0, out)
        self.assertIn("0:Gain (dB)=6", out)
        self.assertIn("1:Invert=0", out)
        self.assertIn("PASS JSFX exposes its 2 slider(s)", out)
        self.assertIn("PASS JSFX compiled (every code section ran)", out)

    def test_jsfx_compile_error_fails(self):
        rc, out, _ = self.run_cli("jsfx", str(ROOT / "tests" / "fixtures" / "broken_compile.jsfx"))
        self.assertEqual(rc, 1, out)
        self.assertIn("PASS JSFX exposes its 1 slider(s)", out)
        self.assertIn("FAIL JSFX compiled (every code section ran)", out)
        self.assertIn("never ran: @sample", out)

    def test_reascript_mode_catches_errors(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.lua"
            bad.write_text("reaper.defer(function() error('boom in defer') end)\n")
            rc, out, _ = self.run_cli("reascript", str(bad), "--wait", "0.3")
            self.assertEqual(rc, 5, out)  # a Lua error
            self.assertIn("boom in defer", out)

    def test_suite_runs_sharded_with_installs_and_env(self):
        rc, out, data = self.run_cli("test", str(EX / "tests"), "-j", "2", "--install", f"{EX / 'jsfx'}:Effects/tiny",
                                     "--env", f"EXAMPLES={EX}")
        self.assertEqual(rc, 0, out)
        self.assertEqual((data["passed"], data["failed"], len(data["runs"])), (6, 0, 2))

    def test_failing_and_crashing_tests_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t_fail.lua").write_text("return function(S) S.check('one is two', 1 == 2, 'nope') end\n")
            (Path(d) / "t_crash.lua").write_text("return function(S) S.sleep(0.1); error('kaboom') end\n")
            (Path(d) / "t_notfn.lua").write_text("return 42\n")
            rc, out, data = self.run_cli("test", d)
            self.assertEqual(rc, 1, out)
            self.assertIn("FAIL t_fail: one is two", out)
            self.assertIn("kaboom", out)
            self.assertIn("FAIL t_notfn: returns function(S)", out)

    def test_custom_harness_returning_function(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.lua"
            h.write_text("local S = ...\nreturn function(S) S.sleep(0.2); S.check('slept', reaper.time_precise() > 0.2) end\n")
            rc, out, _ = self.run_cli("script", str(h))
            self.assertEqual(rc, 0, out)

    def test_hung_run_times_out(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.lua"
            h.write_text("local S = ...\nlocal function spin() S.defer(spin) end\nspin()\n")  # never finishes
            with redirect_stdout(io.StringIO()) as buf:
                rc = cli.main(["script", str(h), "--reaper-dir", str(FAKE), "--plugins-dir", "/x", "--timeout", "3",
                               "--env", "FAKE_REAPER_REALTIME=1"])
            self.assertEqual(rc, 4)  # timeout


if __name__ == "__main__":
    unittest.main()
