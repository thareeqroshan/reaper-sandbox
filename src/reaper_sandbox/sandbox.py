"""Run one throwaway REAPER instance on its own virtual display and collect the results.

Each run gets a fresh portable REAPER copied into a temp folder, its own Xvfb display and window manager, Dummy Audio,
the cached native extensions, and whatever you asked to install. REAPER runs the generated __startup.lua; the Lua
side writes result.json; this side answers dialogs and takes screenshots while it waits.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import dialogs

LUA_DIR = Path(__file__).parent / "lua"


@dataclass
class Install:
    """Copy `src` (file or folder) into the REAPER resource folder at `dest` (e.g. Effects/MyPlugin)."""

    src: Path
    dest: str


@dataclass
class RunConfig:
    reaper_dir: Path
    plugins_dir: Path
    startup_lua: str
    installs: list[Install] = field(default_factory=list)
    license_path: Path | None = None
    sample_rate: int = 44100
    block_size: int = 1024
    timeout: float = 90
    screen: str = "1280x900x24"
    shots_dir: Path | None = None
    sheet_name: str = ""
    keep: bool = False
    env: dict[str, str] = field(default_factory=dict)
    tag: str = "sandbox"
    label: str = ""
    answers: Path | None = None
    record: list[Path] = field(default_factory=list)
    record_fps: int = 15
    root: Path | None = None  # where the REAPER copy and run files go (default: a new temp folder)
    detach: bool = False  # start REAPER and its display in their own session so they outlive this process


# The only host variables REAPER sees, besides the ones the sandbox sets and the ones passed with --env.
# Nothing else gets in: no tokens or keys, no LD_PRELOAD, no session bus, no audio server.
PASS_ENV = ("PATH", "LANG", "LANGUAGE", "TZ", "TMPDIR", "USER", "LOGNAME")


def host_env() -> dict[str, str]:
    """The part of this process's environment that REAPER inherits: PATH, locale (LANG, LC_*), TZ, TMPDIR, user."""
    return {k: v for k, v in os.environ.items() if k in PASS_ENV or k.startswith("LC_")}


def parse_install(spec: str) -> Install:
    """SRC[:DEST]. Without DEST: .jsfx/.jsfx-inc files go to Effects/Sandbox, .lua to Scripts/Sandbox,
    a folder to Effects/<folder name> (and Scripts/<folder name> for its .lua files)."""
    if ":" in spec and not re.match(r"^[A-Za-z]:[\\/]", spec):
        src, dest = spec.split(":", 1)
    else:
        src, dest = spec, ""
    return Install(Path(src), dest.strip("/\\"))


def default_dest(path: Path) -> str:
    if path.is_dir():
        return f"Effects/{path.name}"
    if path.suffix == ".lua":
        return "Scripts/Sandbox"
    return "Effects/Sandbox"


def screen_size(screen: str) -> tuple[int, int]:
    """'1280x900x24' -> (1280, 900)."""
    w, h = screen.split("x")[:2]
    return int(w), int(h)


def reaper_ini(sample_rate: int, block_size: int, now: int | None = None, screen: str = "1280x900x24") -> str:
    """Settings for a quiet headless REAPER: Dummy Audio that keeps running unfocused, no update check, no plugin scan.
    The main window fills the virtual screen, so screen recordings show all of it."""
    now = int(time.time()) if now is None else now
    sw, sh = screen_size(screen)
    return "\n".join(
        [
            "[REAPER]",
            "mixwnd_vis=0",
            "wnd_x=0",
            "wnd_y=0",
            f"wnd_w={sw}",
            f"wnd_h={sh}",
            "wnd_state=0",
            "vstpath=",
            "clap_path_linux=",
            "lv2path_linux=;",
            "verchk=0",
            "audiocloseinactive=0",
            "linux_audio_mode=2",
            f"linux_audio_srate={sample_rate}",
            f"linux_audio_bsize={block_size}",
            "[audioconfig]",
            "mode=4",
            f"dummy_srate={sample_rate}",
            f"dummy_blocksize={block_size}",
            "[verchk]",
            f"lastt={now}",
            "",
        ]
    )


PROBE_GMEM = "reaper_sandbox_probe"
PROBE_VALUE = 7413
# Each code section gets its own gmem slot. REAPER compiles sections separately: a syntax error in
# @sample leaves @init running, so every section has to prove it ran.
PROBE_SECTIONS = ("init", "slider", "block", "sample", "gfx", "serialize")


def jsfx_probe_source(text: str) -> tuple[str, list[str]] | None:
    """A copy of a JSFX whose code sections each write a marker to shared memory.

    REAPER loads a JSFX that fails to compile and still lists its sliders, so the only reliable sign
    that a section compiled is that it ran. Returns the copy and the sections it marks, or None if the
    JSFX already picks its own gmem namespace (we can't add ours without changing what it does).
    """
    if re.search(r"^options:.*\bgmem=", text, re.M):
        return None
    found: list[str] = []

    def mark(m: re.Match) -> str:
        name = m.group(2)
        if name not in found:
            found.append(name)
        return f"{m.group(1)}\ngmem[{PROBE_SECTIONS.index(name)}] = {PROBE_VALUE};"

    names = "|".join(PROBE_SECTIONS)
    body = re.sub(rf"^(@({names})\b[^\n]*)$", mark, text, flags=re.M)
    if not found:
        return None
    return f"options:gmem={PROBE_GMEM}\n" + body, [n for n in PROBE_SECTIONS if n in found]


def jsfx_slider_count(path: Path) -> int:
    """Number of `sliderN:` lines the JSFX declares."""
    try:
        return len(re.findall(r"^slider\d+:", path.read_text(encoding="utf-8", errors="replace"), re.M))
    except OSError:
        return 0


def copy_install(app: Path, inst: Install) -> list[str]:
    """Copy one install into the REAPER resource folder. Returns the destinations written."""
    src = inst.src.resolve()
    dest = inst.dest or default_dest(src)
    written = []
    if src.is_dir():
        target = app / dest
        shutil.copytree(src, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        written.append(dest)
        # a package folder's scripts also go where ReaScripts live, like ReaPack does for mixed packages
        if dest.startswith("Effects/") and any(src.rglob("*.lua")):
            sc = app / "Scripts" / dest[len("Effects/"):]
            shutil.copytree(src, sc, dirs_exist_ok=True,
                            ignore=lambda d, names: [n for n in names if not (n.endswith(".lua") or (Path(d) / n).is_dir())])
            written.append(f"Scripts/{dest[len('Effects/'):]}")
    else:
        target = app / dest
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target / src.name)
        written.append(f"{dest}/{src.name}")
        if src.suffix == ".jsfx":
            # imports next to it travel with it, as ReaPack installs them side by side
            for inc in src.parent.glob("*.jsfx-inc"):
                shutil.copy2(inc, target / inc.name)
    return written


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


def list_windows(env: dict[str, str]) -> list[tuple[str, int, str]]:
    """(window id, pid, title) for every window on the display."""
    try:
        res = subprocess.run(["wmctrl", "-lp"], env=env, capture_output=True, text=True, timeout=2)
    except Exception:
        return []
    wins = []
    for line in res.stdout.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 5:
            try:
                wins.append((parts[0], int(parts[2]), parts[4]))
            except ValueError:
                pass
    return wins


def xdotool(env: dict[str, str], *args: str) -> None:
    try:
        subprocess.run(["xdotool", *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except Exception:
        pass


def start_recording(env: dict[str, str], screen: str, fps: int, dest: Path) -> subprocess.Popen:
    """Record the whole virtual display with ffmpeg (x11grab) until stop_recording()."""
    w, h = screen_size(screen)
    return subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(fps),
         "-video_size", f"{w}x{h}", "-i", env["DISPLAY"], "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", str(dest)],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )


def stop_recording(proc: subprocess.Popen) -> str:
    """Ask ffmpeg to finish the file ('q' on stdin), so the MP4 gets its index."""
    try:
        proc.communicate(b"q", timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        return "ffmpeg did not stop in time"
    return "ok" if proc.returncode == 0 else f"ffmpeg exited {proc.returncode}"


def caption_filter(captions: list[tuple[float, float, str]], workdir: Path, font: str | None) -> str:
    """An ffmpeg drawtext chain that shows each caption between its start and end time (seconds)."""
    parts = []
    for i, (a, b, text) in enumerate(captions):
        tf = workdir / f"caption_{i}.txt"
        tf.write_text(text, encoding="utf-8")
        opts = [
            f"textfile='{tf}'", "fontsize=26", "fontcolor=white", "box=1", "boxcolor=black@0.72", "boxborderw=14",
            "expansion=none", "x=(w-text_w)/2", "y=h-text_h-48", f"enable='between(t,{a:.2f},{b:.2f})'",
        ]
        if font:
            opts.insert(0, f"fontfile='{font}'")
        parts.append("drawtext=" + ":".join(opts))
    return ",".join(parts)


CAPTION_FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def finish_recording(raw: Path, dest: Path, captions: list[tuple[float, float, str]], fps: int, start: float = 0.0) -> str:
    """Burn captions in and write dest: .mp4 as is, .gif through a generated palette (small and sharp).
    `start` trims the recording's head (S.record_start()); caption times are shifted to match."""
    font = next((f for f in CAPTION_FONTS if Path(f).exists()), None)
    captions = [(max(0.0, a - start), b - start, t) for a, b, t in captions if b > start]
    trim = ["-ss", f"{start:.2f}"] if start > 0 else []
    vf = caption_filter(captions, raw.parent, font) if captions else ""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix.lower() == ".gif":
        scale = f"fps={min(fps, 12)},scale=960:-1:flags=lanczos"
        chain = f"{vf},{scale}" if vf else scale
        filt = f"[0:v]{chain},split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
        cmd = ["ffmpeg", "-loglevel", "error", "-y", *trim, "-i", str(raw), "-filter_complex", filt, "-loop", "0", str(dest)]
    else:
        cmd = ["ffmpeg", "-loglevel", "error", "-y", *trim, "-i", str(raw)] + (["-vf", vf] if vf else []) + [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        return f"ffmpeg failed: {res.stderr.strip()[-300:]}"
    return f"ok {dest.stat().st_size // 1024} KB"


def capture_window(env: dict[str, str], wid: str, out_png: Path) -> str:
    try:
        res = subprocess.run(["import", "-window", wid, str(out_png)], env=env, capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and out_png.exists():
            ident = subprocess.run(["identify", "-format", "%wx%h", str(out_png)], capture_output=True, text=True, timeout=3)
            return f"ok {ident.stdout.strip() or '?'}"
        return f"import failed: {res.stderr.strip()}"
    except Exception as exc:
        return f"error: {exc}"


def contact_sheet(pngs: list[Path], dest: Path, cols: int = 3, width: int = 490) -> str:
    """Tile screenshots into one labelled PNG: one image to review instead of many."""
    if not pngs or shutil.which("montage") is None:
        return "skipped"
    res = subprocess.run(
        ["montage", "-label", "%t", "-pointsize", "13", "-fill", "#dddddd", "-background", "#16181c",
         "-geometry", f"{width}x+6+6", "-tile", f"{cols}x", *map(str, pngs), str(dest)],
        capture_output=True, text=True, timeout=60,
    )
    return "ok" if res.returncode == 0 else f"failed: {res.stderr.strip()[:200]}"


def handle_dialogs(env, reaper_pid, wins, out: Path, state: dict, log) -> None:
    answers_file = out / "answers.txt"
    answers = dialogs.parse_answers(answers_file.read_text(encoding="utf-8")) if answers_file.exists() else []
    visible = {wid for wid, pid, _ in wins if pid == reaper_pid}
    retries = state.setdefault("retry", {})
    for old in set(state["seen"]) - visible:
        state["seen"].pop(old)
        state["done"].discard(old)
        state["logged"].discard(old)
        retries.pop(old, None)
    for wid, pid, title in wins:
        if pid != reaper_pid:
            continue
        if wid in state["done"]:
            # Never repeat a typed answer or an affirmative click. Dismiss a stuck
            # prompt with Escape, leaving final termination to the run deadline.
            count, at = retries.get(wid, (0, float("inf")))
            if count < 2 and time.monotonic() >= at:
                xdotool(env, "windowactivate", "--sync", wid, "key", "Escape")
                retries[wid] = (count + 1, time.monotonic() + 2)
                log(f"dialog '{title}' still open: pressed Escape")
            continue
        if not dialogs.is_dialog(title):
            continue
        first = state["seen"].setdefault(wid, time.monotonic())
        if first == state["seen"][wid] and wid not in state["logged"]:
            state["logged"].add(wid)
            with open(out / "dialogs.txt", "a", encoding="utf-8") as f:
                f.write(title + "\n")
        answer = None
        for idx, (pat, val) in enumerate(answers):
            if idx not in state["used"] and pat.lower() in title.lower():
                answer = val
                state["used"].add(idx)
                break
        act = dialogs.decide(title, time.monotonic() - first, answer)
        if act.kind in ("skip", "wait"):
            continue
        if act.kind == "type":
            xdotool(env, "windowactivate", "--sync", wid, "key", "ctrl+a", "type", "--clearmodifiers", "--delay", "10", act.text)
            time.sleep(0.1)
        if dialogs.is_evaluation(title):
            # Return does not always reach its "Still Evaluating" button: escalate while the window stays open
            tries = state.setdefault("eval_tries", {})
            n, last = tries.get(wid, (0, 0.0))
            if time.monotonic() - last < 1.0:
                continue
            tries[wid] = (n + 1, time.monotonic())
            if n % 3 == 0:
                xdotool(env, "windowactivate", "--sync", wid, "key", "Return")
            elif n % 3 == 1:
                subprocess.run(["wmctrl", "-i", "-c", wid], env=env, capture_output=True, timeout=3)
            else:
                xdotool(env, "windowactivate", "--sync", wid, "key", "Escape")
            if n == 0:
                log(f"dialog '{title}': {act.note}")
            continue
        xdotool(env, "windowactivate", "--sync", wid, "key", *act.keys)
        state["done"].add(wid)
        retries[wid] = (0, time.monotonic() + 2)
        log(f"dialog '{title}': {act.note}")


def handle_shots(env, reaper_pid, wins, out: Path) -> None:
    for req in sorted(out.glob("shotreq_*.txt")):
        n = req.stem.removeprefix("shotreq_")
        lines = req.read_text(encoding="utf-8").splitlines()
        name = lines[0] if lines else f"shot_{n}"
        pat = lines[1] if len(lines) > 1 else "*"
        mine = [(w, t) for w, p, t in wins if p == reaper_pid]
        if pat == "@screen":
            wid = "root"
        elif pat == "@main":
            wid = next((w for w, t in mine if re.search(r"REAPER v\d|unsaved project|\.rpp", t)), None)
        elif pat == "*":
            cands = [(w, t) for w, t in mine if not re.search(r"REAPER v\d|unsaved project|^Scanning ", t)]
            wid = cands[-1][0] if cands else None
        else:
            wid = next((w for w, t in mine if pat.lower() in t.lower()), None)
        msg = capture_window(env, wid, out / f"{name}.png") if wid else f"no window (open: {[t for _, t in mine]})"
        req.unlink(missing_ok=True)
        (out / f"shotack_{n}.txt").write_text(msg + "\n", encoding="utf-8")


def handle_captions(out: Path, t0: float | None, captions: list[list], marks: dict | None = None) -> None:
    """Caption requests from S.caption(): stamp them with the time since the recording started.
    S.record_start() leaves a mark: the finished video starts there."""
    if marks is not None and (out / "recordstart.txt").exists():
        (out / "recordstart.txt").unlink(missing_ok=True)
        marks["start"] = time.monotonic() - t0 if t0 is not None else 0.0
    for req in sorted(out.glob("captionreq_*.txt"), key=lambda p: int(p.stem.split("_")[1])):
        text = req.read_text(encoding="utf-8").strip()
        req.unlink(missing_ok=True)
        now = time.monotonic() - t0 if t0 is not None else 0.0
        if captions and captions[-1][1] is None:
            captions[-1][1] = now
        if text:
            captions.append([now, None, text])


QUIT_GRACE = 3.0  # seconds REAPER gets to quit on its own before it is terminated

_live: set["Instance"] = set()
_live_lock = threading.Lock()


def stop_all() -> None:
    """Kill every REAPER this process started and has not stopped yet (on Ctrl-C, so worker threads end fast)."""
    with _live_lock:
        live = list(_live)
    for inst in live:
        inst.kill()


def _signal_group(proc: subprocess.Popen, sig: int) -> None:
    """Send sig to the process and, when it leads its own process group, to everything it started."""
    try:
        if os.getpgid(proc.pid) == proc.pid:
            os.killpg(proc.pid, sig)
        else:
            proc.send_signal(sig)
    except (ProcessLookupError, PermissionError):
        pass


class Instance:
    """One throwaway REAPER: its own resource folder, virtual display, window manager and (optionally) recorder.

    `run()` uses it for one-shot runs; `session.Session` keeps one open and sends it commands.
    Call start(), then pump() regularly (dialogs, screenshots, captions), then stop().
    """

    def __init__(self, cfg: RunConfig):
        if not (cfg.reaper_dir / "reaper").exists():
            raise FileNotFoundError(f"REAPER not found at {cfg.reaper_dir}. Run `reaper-sandbox setup` first.")
        self.cfg = cfg
        if cfg.root is not None:
            cfg.root.mkdir(parents=True, exist_ok=True)
            self.root = cfg.root
        else:
            self.root = Path(tempfile.mkdtemp(prefix=f"reaper-sandbox-{cfg.tag}-"))
        self.app, self.out, self.home = self.root / "REAPER", self.root / "out", self.root / "home"
        self.procs: list[subprocess.Popen] = []
        self.env: dict[str, str] = {}
        self.display = ""
        self.reaper: subprocess.Popen | None = None
        self.dialog_state = {"seen": {}, "done": set(), "used": set(), "logged": set()}
        self.recorder: subprocess.Popen | None = None
        self.rec_t0: float | None = None
        self.captions: list[list] = []
        self.marks = {"start": 0.0}
        self.raw_video = self.root / "screen.mp4"

    def log(self, msg: str) -> None:
        print(f"[{self.cfg.tag}] {msg}", file=sys.stderr, flush=True)

    def install(self, inst: Install) -> list[str]:
        written = copy_install(self.app, inst)
        for dest in written:
            self.log(f"installed {inst.src} -> {dest}")
        return written

    def start(self) -> None:
        cfg = self.cfg
        app, out, home = self.app, self.out, self.home
        for d in (app / "UserPlugins", app / "Scripts", app / "Effects", out, home):
            d.mkdir(parents=True, exist_ok=True)
        # a real copy, not symlinks: REAPER finds its resources next to /proc/self/exe
        for item in cfg.reaper_dir.iterdir():
            dst = app / item.name
            if item.is_dir():
                shutil.copytree(item, dst, symlinks=True, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)
        if cfg.plugins_dir.exists():
            for so in cfg.plugins_dir.glob("*.so"):
                shutil.copy2(so, app / "UserPlugins" / so.name)
        if cfg.license_path and cfg.license_path.exists():
            shutil.copy2(cfg.license_path, app / "reaper-license.rk")
        for inst in cfg.installs:
            self.install(inst)

        if cfg.answers is not None:
            shutil.copy2(cfg.answers, out / "answers.txt")
        (app / "Scripts" / "__startup.lua").write_text(cfg.startup_lua, encoding="utf-8")
        (app / "reaper.ini").write_text(reaper_ini(cfg.sample_rate, cfg.block_size, screen=cfg.screen), encoding="ascii")

        xvfb, display = start_xvfb(cfg.screen, cfg.detach)
        self.display = display
        self.procs.append(xvfb)
        with _live_lock:
            _live.add(self)
        env = host_env()
        env.update({
            "DISPLAY": display,
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "REAPER_SANDBOX_OUT": str(out),
            "REAPER_SANDBOX_LIB": str(LUA_DIR / "sandbox.lua"),
            # S.cli() runs this same reaper-sandbox from inside REAPER
            "REAPER_SANDBOX_PYTHON": sys.executable,
            "REAPER_SANDBOX_PYTHONPATH": str(Path(__file__).resolve().parent.parent),
        })
        env.update(cfg.env)
        self.env = env
        if shutil.which("openbox"):
            self.procs.append(subprocess.Popen(["openbox"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               start_new_session=cfg.detach))
            time.sleep(0.3)

        with open(out / "reaper.log", "wb") as rlog:
            self.reaper = subprocess.Popen([str(app / "reaper"), "-newinst", "-nosplash", "-ignoreerrors", "-new"],
                                           env=env, cwd=str(app), stdout=rlog, stderr=subprocess.STDOUT,
                                           start_new_session=True)  # its own process group: stop() ends its children too
        self.procs.append(self.reaper)
        self.log(f"REAPER pid {self.reaper.pid} on {display}" + (f" ({cfg.label})" if cfg.label else ""))
        if cfg.record:
            self.start_recording()

    @property
    def alive(self) -> bool:
        return self.reaper is not None and self.reaper.poll() is None

    def pump(self) -> None:
        """Answer dialogs, take requested screenshots, stamp captions. Call every ~0.1 s."""
        if self.reaper is None:
            return
        wins = list_windows(self.env)
        handle_dialogs(self.env, self.reaper.pid, wins, self.out, self.dialog_state, self.log)
        handle_shots(self.env, self.reaper.pid, wins, self.out)
        handle_captions(self.out, self.rec_t0, self.captions, self.marks)

    def start_recording(self) -> bool:
        if self.recorder is not None:
            return True
        if shutil.which("ffmpeg") is None:
            self.log("recording needs ffmpeg (apt install ffmpeg); not recording")
            return False
        self.captions, self.marks = [], {"start": 0.0}
        self.recorder, self.rec_t0 = start_recording(self.env, self.cfg.screen, self.cfg.record_fps, self.raw_video), time.monotonic()
        return True

    def stop_recording(self, dests: list[Path]) -> list[str]:
        """Stop the recorder and write each destination (.mp4/.gif). Returns one status line per file."""
        if self.recorder is None:
            return ["not recording"]
        handle_captions(self.out, self.rec_t0, self.captions, self.marks)
        time.sleep(0.5)  # a short tail so the last frame is on screen
        end = time.monotonic() - self.rec_t0
        msg = stop_recording(self.recorder)
        self.recorder = None
        if self.captions and self.captions[-1][1] is None:
            self.captions[-1][1] = end
        self.log(f"recorded {end - self.marks['start']:.1f} s, {len(self.captions)} caption(s): {msg}")
        results = []
        for dest in dests:
            if msg == "ok" and self.raw_video.exists():
                res = finish_recording(self.raw_video, dest, [tuple(c) for c in self.captions], self.cfg.record_fps,
                                       self.marks["start"])
            else:
                res = msg
            self.log(f"recording {dest}: {res}")
            results.append(res)
        self.raw_video.unlink(missing_ok=True)
        return results

    def collect_shots(self) -> list[Path]:
        cfg = self.cfg
        pngs = sorted(self.out.glob("*.png"))
        if cfg.shots_dir is None or not pngs:
            return []
        cfg.shots_dir.mkdir(parents=True, exist_ok=True)
        for p in pngs:
            shutil.copy2(p, cfg.shots_dir / p.name)
        self.log(f"screenshots in {cfg.shots_dir}: {', '.join(p.name for p in pngs)}")
        if cfg.sheet_name:
            sheet = cfg.shots_dir / f"{cfg.sheet_name}.png"
            self.log(f"contact sheet {sheet}: {contact_sheet([cfg.shots_dir / p.name for p in pngs], sheet)}")
        return [cfg.shots_dir / p.name for p in pngs]

    def quit(self, grace: float = QUIT_GRACE) -> str:
        """Ask REAPER to quit on its own (quit.txt; see S.finish in sandbox.lua), then terminate it, then kill it.
        Returns how it ended: "quit", "terminated", "killed" or "not running"."""
        r = self.reaper
        if r is None or r.poll() is not None:
            return "not running"
        try:
            (self.out / "quit.txt").write_text("quit", encoding="utf-8")
            try:
                r.wait(timeout=grace)
                return "quit"
            except subprocess.TimeoutExpired:
                pass
            _signal_group(r, signal.SIGTERM)
            try:
                r.wait(timeout=3)
                return "terminated"
            except subprocess.TimeoutExpired:
                pass
        except KeyboardInterrupt:
            pass  # a second Ctrl-C: stop waiting
        _signal_group(r, signal.SIGKILL)
        r.wait()
        return "killed"

    def kill(self) -> None:
        """End REAPER and its display now, without asking. Safe to call from another thread."""
        for p in self.procs:
            if p.poll() is None:
                _signal_group(p, signal.SIGKILL)

    def stop(self) -> None:
        """Stop recording, quit REAPER cleanly, end the display and window manager, and delete the folder."""
        try:
            if self.recorder is not None:
                self.stop_recording(self.cfg.record)
            how = self.quit()
            if how in ("terminated", "killed"):
                self.log(f"REAPER did not quit when asked; {how}")
        except KeyboardInterrupt:
            self.kill()
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3)
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    p.kill()
                    p.wait(timeout=3)
        self.procs.clear()
        with _live_lock:
            _live.discard(self)
        if self.cfg.keep:
            self.log(f"kept sandbox at {self.root}")
        else:
            shutil.rmtree(self.root, ignore_errors=True)


def run(cfg: RunConfig) -> dict:
    """One sandboxed REAPER run. Returns {"tag", "status", "result": {"checks": [...], "log": [...]}}."""
    inst = Instance(cfg)
    status = "not started"
    trace = None
    result: dict = {"checks": [], "log": []}
    try:
        inst.start()
        result_file = inst.out / "result.json"
        deadline = time.monotonic() + cfg.timeout
        status = "timeout"
        while time.monotonic() < deadline:
            if result_file.exists():
                status = "done"
                break
            if not inst.alive:
                status = "done" if result_file.exists() else f"REAPER exited (code {inst.reaper.returncode})"
                break
            inst.pump()
            time.sleep(0.1)
        handle_captions(inst.out, inst.rec_t0, inst.captions, inst.marks)
        if inst.recorder is not None:
            inst.stop_recording(cfg.record)

        if result_file.exists():
            result = json.loads(result_file.read_text(encoding="utf-8"))
        elif status != "done":
            tail = (inst.out / "reaper.log").read_text(errors="replace")[-2000:]
            result["log"].append(f"no result.json; REAPER output tail:\n{tail}")
        inst.collect_shots()
        if (inst.out / "trace").is_dir():  # failure traces from the test runner (lua/suite.lua)
            trace = Path(tempfile.mkdtemp(prefix="rs-trace-"))
            shutil.copytree(inst.out / "trace", trace, dirs_exist_ok=True)
    finally:
        inst.stop()
    out = {"tag": cfg.tag, "status": status, "result": result}
    if trace is not None:
        out["trace"] = str(trace)
    return out
