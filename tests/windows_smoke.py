"""Run after setup on Windows. The visible desktop test is restricted to GitHub-hosted runners."""

import ctypes as C
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import wintypes as W
from pathlib import Path

from PIL import Image, ImageStat

from reaper_sandbox import Session, backend as win, setup_env
from reaper_sandbox.session import sessions_dir

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def cli(*args, as_json=True):
    command = ["reaper-sandbox", *args] + (["--json"] if as_json else [])
    p = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=120)
    assert p.returncode == 0, (args[:2], p.stderr, p.stdout)
    assert "did not quit" not in p.stderr, p.stderr
    return json.loads(p.stdout) if as_json else p.stdout.strip()


def check_image(path):
    with Image.open(path) as im:
        assert im.format == "PNG" and im.width >= 240 and im.height >= 120, im.size
        # Ignore the window frame: a black client area with a title bar isn't a screenshot.
        client = im.crop((20, 50, im.width - 20, im.height - 20)).convert("RGB")
        deviation = max(ImageStat.Stat(client).stddev)
        assert deviation > 5, deviation
        print(f"{path.name}: {im.width}x{im.height}, client deviation {deviation:.1f}")


def job_pids(record):
    class Members(C.Structure):
        _fields_ = [("total", W.DWORD), ("listed", W.DWORD), ("pids", C.c_size_t * 64)]

    job = win._k.OpenJobObjectW(win._JOB_QUERY, False, "Local\\" + record["display"])
    if not job:
        assert C.get_last_error() == 2  # the job just closed
        return [record["pids"]["reaper"]]
    try:
        info = Members()
        win._check(win._k.QueryInformationJobObject(job, 3, C.byref(info), C.sizeof(info), None))
        assert info.total == info.listed
        return info.pids[:info.listed]
    finally:
        win._k.CloseHandle(job)


def watch_default(desktop, done):
    """Check only PIDs from this test's session records, including during startup and shutdown."""
    samples = 0
    while not done.wait(0.05):
        for path in sessions_dir().glob("*/session.json"):
            try:
                record = json.loads(win.retry_io(path.read_text, encoding="utf-8"))
            except FileNotFoundError:  # stopped during enumeration
                continue
            for pid in job_pids(record):
                assert not win._handles(desktop, pid), f"hidden REAPER job member {pid} appeared on Default"
                samples += 1
    assert samples > 0, "no session was observed"
    print(f"Default desktop: {samples} hidden-session checks, no visible REAPER windows")


@contextmanager
def session(name, show=False):
    start = cli("session", "start", name, "--no-use", *(["--show"] if show else []))
    assert start["schema"] == "reaper-sandbox/session/v1" and start["version"].endswith("/x64")
    s = Session.attach(name)
    try:
        with win.windows(s._env, s.record["pids"]["reaper"], s.out) as windows:
            assert any(win._class(h) == "REAPERwnd" for h, _, _ in windows)
        yield s
    finally:
        # Keep handles so an empty session list alone cannot pass the cleanup test.
        with win._session_handles(s.record) as handles:
            stopped = cli("session", "stop", name)
            assert stopped["stopped"] == [name] and handles
            job, process = handles
            code = W.DWORD()
            assert win._exited(process, 0) and win._k.GetExitCodeProcess(process, C.byref(code))
            assert code.value == 0 and not win._active(job), (code.value, win._active(job))
        assert not s.root.exists() and not s.alive
        print(f"{name}: clean REAPER exit, no job members or session folder left")


def check_hidden(work):
    with session("music") as s:
        info = cli("lua", "-s", s.name, """
          local _,mode = reaper.GetAudioDeviceInfo('MODE','')
          local S = ...
          local tr = S.new_track('Signal')
          local item = reaper.CreateNewMIDIItemInProj(tr,0,2)
          reaper.MIDI_InsertNote(reaper.GetActiveTake(item),false,false,0,3500,0,60,100,false)
          local fx = reaper.TrackFX_AddByName(tr,'ReaSynth',false,-1)
          reaper.TrackList_AdjustWindows(false)
          return {mode=mode,running=reaper.Audio_IsRunning(),fx=fx,resource=reaper.GetResourcePath(),
                  ini=reaper.get_ini_file(),sws=reaper.CF_GetSWSVersion~=nil,js=reaper.JS_Window_Find~=nil,
                  imgui=reaper.ImGui_CreateContext~=nil}
        """)["result"]
        assert info["mode"] == "Dummy Audio" and info["running"] == 1 and info["fx"] >= 0, info
        assert all(info[k] for k in ("sws", "js", "imgui"))
        assert Path(info["resource"]) == s.resource_path and Path(info["ini"]) == s.resource_path / "reaper.ini"
        assert cli("state", "-s", s.name)["tracks"][0]["name"] == "Signal"
        shot = work / "arrange.png"
        cli("session", "screenshot", "-s", s.name, shot, as_json=False)
        check_image(shot)
        project = work / "song \u00e9.rpp"
        saved = Path(cli("session", "save", "-s", s.name, project)["file"])
        assert saved.samefile(project)
        assert "Signal" in project.read_text(encoding="utf-8")
        with session("other") as other:
            assert s.record["display"] != other.record["display"]
            assert other.eval("reaper.CountTracks(0)") == 0 and s.eval("reaper.CountTracks(0)") == 1
            assert len(cli("session", "list")["sessions"]) == 2
            # This bounded, windowless child should be stopped with its parent, not by name.
            child = subprocess.list2cmdline([str(Path(sys.executable).with_name("pythonw.exe")),
                                             "-I", "-S", "-c", "import time; time.sleep(60)"])
            with win._session_handles(other.record) as (job, _):
                before = win._active(job)
                other.eval(f"reaper.ExecProcess({json.dumps(child, ensure_ascii=False)}, -1)")
                time.sleep(0.25)
                assert win._active(job) > before
        tracks = subprocess.check_output('cmd.exe /d /c reaper-sandbox lua -s music "reaper.CountTracks(0)"')
        assert tracks.strip() == b"1"
        # Exercise the Unicode Lua -> Python bridge, including characters cmd.exe would interpret.
        tone = work / "tone %TEMP% & \u97f3.wav"
        assert s.eval("local S=... local path=" + json.dumps(str(tone), ensure_ascii=False) +
                      " S.cli('audio','signal','sine',path,'--seconds','1') return S.analyze(path).silent") is False
        assert tone.is_file()
    assert not Session.list()
    mix = cli("render", project, "--out", work / "mix")["files"]
    assert len(mix) == 1
    audio = cli("audio", "analyze", mix[0]["path"])
    assert not audio["silent"] and audio["peak_dbfs"] > -60, audio
    print("ReaSynth mix peak:", audio["peak_dbfs"], "dBFS")
    assert not Session.list()


def main():
    assert os.environ.get("REAPER_SANDBOX_HOME") and setup_env.installed_version() == setup_env.REAPER_VERSION
    quick = subprocess.run(["reaper-sandbox-quick", "doctor"], capture_output=True, encoding="utf-8", timeout=60)
    assert quick.returncode == 0 and str(setup_env.REAPER_DIR) in quick.stdout, quick.stderr
    with tempfile.TemporaryDirectory(prefix="REAPER \u97f3 ") as directory:
        work = Path(directory).resolve()  # the runner's TEMP may use a short (8.3) alias
        os.environ["REAPER_SANDBOX_SESSIONS"] = str(work / "sessions")
        desktop = win._check(win._u.OpenDesktopW("Default", 0, False, 0x41))
        try:
            done = threading.Event()
            with ThreadPoolExecutor(1) as pool:
                watch = pool.submit(watch_default, desktop, done)
                try:
                    check_hidden(work)
                finally:
                    done.set()
                watch.result()
            if "--hosted-show" in sys.argv:
                assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and os.environ.get("GITHUB_ACTIONS") == "true"
                with session("shown", show=True) as s:
                    assert win._handles(desktop, s.record["pids"]["reaper"])
                    assert Path(s.eval("reaper.GetResourcePath()")) == s.resource_path
                    check_image(s.screenshot(work / "shown.png"))
                    print("--show: only the private instance was requested on Default")
        finally:
            win._u.CloseDesktop(desktop)

        gain = EXAMPLES / "jsfx" / "tiny_gain.jsfx"
        assert cli("jsfx", gain, "--param", "0=6", "--shot", "gain", "--shots-dir", work)["ok"]
        check_image(work / "gain.png")
        assert cli("reascript", EXAMPLES / "scripts" / "make_tracks.lua", "--shots-dir", work)["ok"]
        result = cli("test", EXAMPLES / "tests", "-j", "2", "--install", str(gain.parent) + ":Effects/tiny",
                     "--env", f"EXAMPLES={EXAMPLES}", "--trace-dir", work / "results", "--shots-dir", work)
        assert result["summary"] == {"passed": 3}, result["summary"]
        render = cli("audio", "render", "--signal", "sine", "--jsfx", gain, "--param", "0:0=6", "--out", work / "gain.wav")
        assert abs(render["output"]["peak_dbfs"]) < 0.1 and not render["output"]["silent"]
        print("JSFX, ReaScript, parallel Lua tests and audio render passed")


if __name__ == "__main__":
    main()
