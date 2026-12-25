"""Linux portable REAPER and X11 support."""

from __future__ import annotations

import os
import platform
import shutil
import signal
import subprocess
import tarfile
import time
from contextlib import contextmanager
from pathlib import Path

PLATFORM = "linux x86_64"
REAPER_PATH = Path("reaper_linux_x86_64") / "REAPER"
EXE = "reaper"
INSTALLER = "reaper{version}_linux_x86_64.tar.xz"
REAPER_SHA256 = "c2f9d8616bd1dc6175993b82451e1c6e352c6761e7ae6d72400a3f3dfb03bedb"
EXTENSIONS = {
    "SWS": ("reaper_sws-x86_64.so", "4cf0629aeeff346c1ed9a355ce826febfacf9775bd6f49f09b1b4f9f053b8644"),
    "js_ReaScriptAPI": ("reaper_js_ReaScriptAPI64.so", "5b06fd605ebcfed82cea39dabec180fa9905edc58a0d08c629d0672eba5f49ae"),
    "ReaImGui": ("reaper_imgui-x86_64.so", "b967a30b356f1c689ab457f2ce393b936267e4287939ece616e10d74399e2997"),
}
TOOLS = {"Xvfb": "xvfb", "xdotool": "xdotool", "wmctrl": "wmctrl", "import": "imagemagick"}
EXCLUDE = ()
QUIT_GRACE = 3.0
Process = subprocess.Popen
Recorder = subprocess.Popen
CAPTION_FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def supported() -> bool:
    return platform.system() == "Linux" and platform.machine() == "x86_64"


def lock_setup(file) -> None:
    import fcntl

    fcntl.flock(file, fcntl.LOCK_EX)


def install(archive: Path, cache: Path, sha256: str) -> None:
    with tarfile.open(archive) as tar:
        tar.extractall(cache, filter="tar")


def plugins(folder: Path):
    return folder.glob("*.so")


def settings(sample_rate: int, block_size: int, app: Path | None) -> list[str]:
    return [
        "vstpath=", "clap_path_linux=", "lv2path_linux=;",
        "linux_audio_mode=2", f"linux_audio_srate={sample_rate}", f"linux_audio_bsize={block_size}",
    ]


def start_xvfb(screen: str, detach: bool = False) -> tuple[subprocess.Popen, str]:
    """Start Xvfb on a free display; it reports the display number through a pipe."""
    r_fd, w_fd = os.pipe()
    proc = subprocess.Popen(
        ["Xvfb", "-displayfd", str(w_fd), "-screen", "0", screen, "-nolisten", "tcp"],
        pass_fds=(w_fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=detach,
    )
    os.close(w_fd)
    data = b""
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and b"\n" not in data:
        chunk = os.read(r_fd, 64)
        if not chunk:
            break
        data += chunk
    os.close(r_fd)
    disp = data.decode().strip()
    if not disp:
        proc.kill()
        raise RuntimeError("Xvfb did not report a display number")
    return proc, f":{disp}"


def launch(app: Path, out: Path, home: Path, env: dict, screen: str, detach: bool, show: bool,
           procs: list[Process]) -> tuple[Process, str]:
    if show:
        raise ValueError("--show is only available on Windows")
    xvfb, display = start_xvfb(screen, detach)
    procs.append(xvfb)
    env.setdefault("DISPLAY", display)
    env.setdefault("XDG_CONFIG_HOME", str(home / ".config"))
    env.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    if shutil.which("openbox"):
        procs.append(subprocess.Popen(["openbox"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      start_new_session=detach))
        time.sleep(0.3)
    with open(out / "reaper.log", "wb") as rlog:
        reaper = subprocess.Popen([str(app / EXE), "-newinst", "-nosplash", "-ignoreerrors", "-new"],
                                  env=env, cwd=str(app), stdout=rlog, stderr=subprocess.STDOUT, start_new_session=True)
    procs.append(reaper)
    return reaper, display


def _proc_start(pid: int) -> str | None:
    """A process's start time, or None if it is gone or a zombie."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    fields = stat[stat.rindex(")") + 2:].split()
    if fields[0] == "Z":
        return None
    return fields[19]


def process_info(procs: list[Process]) -> dict:
    pids = {"reaper": procs[-1].pid, "wm": procs[1].pid if len(procs) == 3 else None, "xvfb": procs[0].pid}
    return {"pids": pids, "starts": {k: _proc_start(v) if v else None for k, v in pids.items()}}


def _alive(pid: int | None, start: str | None) -> bool:
    return bool(pid) and start is not None and _proc_start(pid) == start


def alive(record: dict) -> bool:
    return _alive(record["pids"]["reaper"], record["starts"]["reaper"])


def _wait_gone(pid: int, start: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while _alive(pid, start) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not _alive(pid, start)


def _signal_group(pid: int, sig: int) -> None:
    """Signal a process and, when it leads a process group, everything it started."""
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, sig)
        else:
            os.kill(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def stop_session(record: dict, request_quit) -> None:
    if alive(record):
        request_quit(lambda timeout: _wait_gone(record["pids"]["reaper"], record["starts"]["reaper"], timeout))
    for key in ("reaper", "wm", "xvfb"):
        pid, start = record["pids"].get(key), record["starts"].get(key)
        if not _alive(pid, start):
            continue
        _signal_group(pid, signal.SIGTERM)
        if not _wait_gone(pid, start, 3):
            _signal_group(pid, signal.SIGKILL)


def remove_tree(root: Path) -> None:
    shutil.rmtree(root, ignore_errors=True)


def retry_io(operation, *args, **kwargs):
    return operation(*args, **kwargs)


def terminate(proc: Process) -> str:
    _signal_group(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=3)
        return "terminated"
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        _signal_group(proc.pid, signal.SIGKILL)
        proc.wait()
        return "killed"


def kill(procs: list[Process]) -> None:
    for proc in procs:
        if proc.poll() is None:
            _signal_group(proc.pid, signal.SIGKILL)


def close(procs: list[Process]) -> None:
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=3)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                p.kill()
                p.wait(timeout=3)
    procs.clear()


@contextmanager
def windows(env: dict[str, str], pid: int, out: Path):
    """(window id, pid, title) for every window on the display."""
    try:
        res = subprocess.run(["wmctrl", "-lp"], env=env, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        yield []
        return
    wins = []
    for line in res.stdout.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 5:
            try:
                wins.append((parts[0], int(parts[2]), parts[4]))
            except ValueError:
                pass
    yield wins


def _xdotool(env: dict[str, str], *args: str) -> None:
    try:
        subprocess.run(["xdotool", *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass


def press(env: dict, pid: int, wid: str, key: str) -> None:
    if key == "Close":
        subprocess.run(["wmctrl", "-i", "-c", wid], env=env, capture_output=True, timeout=3)
    else:
        _xdotool(env, "windowactivate", "--sync", wid, "key", key)


def type_text(env: dict, pid: int, wid: str, text: str) -> None:
    _xdotool(env, "windowactivate", "--sync", wid, "key", "ctrl+a", "type", "--clearmodifiers", "--delay", "10", text)


def capture_window(env: dict, pid: int, wid: str, out_png: Path) -> str:
    try:
        res = subprocess.run(["import", "-window", wid, str(out_png)], env=env, capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and out_png.exists():
            ident = subprocess.run(["identify", "-format", "%wx%h", str(out_png)], capture_output=True, text=True, timeout=3)
            return f"ok {ident.stdout.strip() or '?'}"
        return f"import failed: {res.stderr.strip()}"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"error: {exc}"


def start_recording(env: dict, pid: int, size: tuple[int, int], fps: int, dest: Path) -> Recorder:
    """Record the whole virtual display with ffmpeg (x11grab) until stop_recording()."""
    w, h = size
    return subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(fps),
         "-video_size", f"{w}x{h}", "-i", env["DISPLAY"], "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", str(dest)],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )


def stop_recording(proc: Recorder) -> str:
    """Ask ffmpeg to finish the file ('q' on stdin), so the MP4 gets its index."""
    try:
        proc.communicate(b"q", timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return "ffmpeg did not stop in time"
    return "ok" if proc.returncode == 0 else f"ffmpeg exited {proc.returncode}"


def contact_sheet(pngs: list[Path], dest: Path, cols: int = 3, width: int = 490) -> str:
    if not pngs or shutil.which("montage") is None:
        return "skipped"
    res = subprocess.run(
        ["montage", "-label", "%t", "-pointsize", "13", "-fill", "#dddddd", "-background", "#16181c",
         "-geometry", f"{width}x+6+6", "-tile", f"{cols}x", *map(str, pngs), str(dest)],
        capture_output=True, text=True, timeout=60,
    )
    return "ok" if res.returncode == 0 else f"failed: {res.stderr.strip()[:200]}"
