"""Live REAPER sessions that stay open between commands, with no daemon.

A session is a folder: a REAPER copy, its run files and a `session.json` record. REAPER runs
on a hidden display, detached from the process that started it, with a small Lua loop
(lua/server.lua) that picks up commands from the folder's inbox and writes the replies back.
Any process can attach to a running session and send it Lua, so a session started by one
command line call can be driven by the next one, by a script, or by Python:

    from reaper_sandbox import Session

    with Session.start(open="song.rpp") as s:      # stopped again when the block ends
        s.lua("reaper.InsertTrackAtIndex(0, true)")
        print(s.state()["tracks"])
        s.save("song_mixed.rpp")

    s = Session.start(name="mix", current=True)     # keeps running after this process exits
    Session.attach().eval("reaper.CountTracks(0)")  # later, from anywhere: the current session
    Session.attach("mix").stop()
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import sys
import time
from pathlib import Path
from typing import Any, Callable

from . import sandbox, setup_env

STATE_LUA = r"""
local function db(v) return v > 0 and 20 * math.log(v, 10) or -150 end
local _, projfile = reaper.EnumProjects(-1)
local p = { project = projfile ~= "" and projfile or nil, tracks = {}, tempo = reaper.Master_GetTempo(),
  play_state = reaper.GetPlayState(), cursor = reaper.GetCursorPosition(), length = reaper.GetProjectLength(0),
  items = reaper.CountMediaItems(0) }
for i = 0, reaper.CountTracks(0) - 1 do
  local tr = reaper.GetTrack(0, i)
  local _, name = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
  local t = { index = i, name = name, items = reaper.CountTrackMediaItems(tr), fx = {},
    volume_db = db(reaper.GetMediaTrackInfo_Value(tr, "D_VOL")), pan = reaper.GetMediaTrackInfo_Value(tr, "D_PAN"),
    mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1, solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0 }
  for f = 0, reaper.TrackFX_GetCount(tr) - 1 do
    local _, fxn = reaper.TrackFX_GetFXName(tr, f, "")
    t.fx[#t.fx + 1] = { index = f, name = fxn, enabled = reaper.TrackFX_GetEnabled(tr, f),
      params = reaper.TrackFX_GetNumParams(tr, f) }
  end
  p.tracks[#p.tracks + 1] = t
end
return p
"""

DEFAULT_SCREEN = "1280x720x24"

# REAPER's own short codes for each render format's default settings; WAV is pinned to 24-bit PCM.
RENDER_FORMATS = {"wav": "ZXZhdxgA", "flac": "calf", "mp3": "l3pm", "ogg": "vggo"}

RENDER_LUA = r"""
local dir, pattern, fmt, stems, regions, srate, tail = ...
local sel = {}
if stems then
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    sel[i] = reaper.IsTrackSelected(tr)
    reaper.SetTrackSelected(tr, true)
  end
end
reaper.GetSetProjectInfo_String(0, "RENDER_FILE", dir, true)
reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", pattern, true)
reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", fmt, true)
reaper.GetSetProjectInfo(0, "RENDER_SETTINGS", stems and 3 or 0, true)     -- selected tracks (stems), or master mix
reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", regions and 3 or 1, true) -- all regions, or the entire project
reaper.GetSetProjectInfo(0, "RENDER_SRATE", srate, true)
reaper.GetSetProjectInfo(0, "RENDER_TAILFLAG", tail > 0 and 0xFF or 0, true)
reaper.GetSetProjectInfo(0, "RENDER_TAILMS", tail, true)
reaper.Main_OnCommand(42230, 0) -- File: Render project, using the most recent render settings, auto-close
for i, was in pairs(sel) do reaper.SetTrackSelected(reaper.GetTrack(0, i), was) end
return true
"""


class SessionError(RuntimeError):
    """Something went wrong with a session: it is missing, it did not start, or REAPER exited."""


class SessionNotFound(SessionError):
    """No session by that name (or no current session)."""


class SessionTimeout(SessionError):
    """REAPER did not answer in time."""


class LuaError(SessionError):
    """The Lua code raised an error. `traceback` has REAPER's traceback, `reply` the whole reply."""

    def __init__(self, message: str, reply: dict):
        super().__init__(message)
        self.reply = reply
        self.traceback = reply.get("error") or ""


def sessions_dir() -> Path:
    """Where session folders live: $REAPER_SANDBOX_SESSIONS, else $XDG_STATE_HOME/reaper-sandbox/sessions."""
    env = os.environ.get("REAPER_SANDBOX_SESSIONS")
    if env:
        return Path(env)
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "reaper-sandbox" / "sessions"


def _current_file() -> Path:
    return sessions_dir() / "current"


def current_name() -> str | None:
    """The name of the current session, or None."""
    try:
        name = _current_file().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return name or None


def set_current(name: str | None) -> None:
    f = _current_file()
    if name is None:
        f.unlink(missing_ok=True)
    else:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(name + "\n", encoding="utf-8")


def _proc_start(pid: int) -> str | None:
    """A process's start time, which tells it apart from a later process with the same pid.
    None if it is gone or a zombie."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    fields = stat[stat.rindex(")") + 2:].split()
    if fields[0] == "Z":
        return None
    return fields[19]


def _alive(pid: int | None, start: str | None) -> bool:
    return bool(pid) and _proc_start(pid) is not None and _proc_start(pid) == start


def _signal(pid: int, sig: int) -> None:
    """Signal a process and, when it leads its own process group (REAPER does), everything it started."""
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, sig)
        else:
            os.kill(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _wait_gone(pid: int | None, start: str | None, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while _alive(pid, start) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not _alive(pid, start)


def _kill(pid: int | None, start: str | None, timeout: float = 3) -> None:
    if not _alive(pid, start):
        return
    _signal(pid, signal.SIGTERM)
    if not _wait_gone(pid, start, timeout):
        _signal(pid, signal.SIGKILL)


def _check_name(name: str) -> str:
    if not name or name == "current" or not all(c.isalnum() or c in "-_." for c in name) or name.startswith("."):
        raise SessionError(f"invalid session name {name!r}: use letters, digits, '-', '_' or '.'")
    return name


def _lua_list(values: list) -> str:
    """A Lua table literal for simple Python values (str, bool, int)."""
    def one(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v)
        return _lua_str(v)
    return "{" + ", ".join(one(v) for v in values) + "}"


def _lua_str(v) -> str:
    """A Lua string literal. JSON escapes are valid Lua escapes once non-ASCII text is kept as UTF-8."""
    return json.dumps(str(v), ensure_ascii=False)


def _stderr_log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class Session:
    """A running REAPER you can send Lua to. Get one with Session.start() or Session.attach()."""

    def __init__(self, record: dict, inst: sandbox.Instance | None = None, log: Callable[[str], None] = _stderr_log):
        self.record = record
        self.name: str = record["name"]
        self.root = Path(record["root"])
        self.out = Path(record["out"])
        self.version: str = record.get("version", "")
        self._inst = inst  # set when this process started REAPER (and owns its child processes)
        self._log = log
        self._env = {**os.environ, "DISPLAY": record["display"]}
        self._dialog_state: dict = {"seen": {}, "done": set(), "used": set(), "logged": set()}

    # ---- lifecycle -------------------------------------------------------------------------------------------------

    @classmethod
    def start(cls, name: str | None = None, *, open: str | Path | None = None, current: bool = False,
              screen: str = DEFAULT_SCREEN, installs: list[sandbox.Install] | None = None,
              env: dict[str, str] | None = None, reaper_dir: Path | None = None, plugins_dir: Path | None = None,
              license_path: Path | None = None, startup_timeout: float = 60,
              log: Callable[[str], None] = _stderr_log) -> "Session":
        """Start REAPER on a hidden display and wait until it takes commands.

        name: the session's name (default: a new unique one). current: make it the current session,
        the one Session.attach() and the command line use when no name is given. open: a project to load.
        The session keeps running after this process exits; call stop() (or use `with`) to end it.
        """
        name = _check_name(name or f"s-{secrets.token_hex(3)}")
        root = sessions_dir() / name
        if (root / "session.json").exists():
            old = cls._load(name)
            if old.alive:
                raise SessionError(f"session {name!r} is already running; stop it first or pick another name")
            old._cleanup()
        elif root.exists():
            shutil.rmtree(root, ignore_errors=True)

        cfg = sandbox.RunConfig(
            reaper_dir=Path(reaper_dir or setup_env.REAPER_DIR),
            plugins_dir=Path(plugins_dir or setup_env.PLUGINS_DIR),
            startup_lua=f"dofile({_lua_str(str(sandbox.LUA_DIR / 'server.lua'))})\n",
            installs=list(installs or []),
            license_path=Path(license_path) if license_path else setup_env.LICENSE_PATH,
            screen=screen, tag=name, env=dict(env or {}), root=root, detach=True,
        )
        inst = sandbox.Instance(cfg)
        inst.log = lambda msg: None
        inst.start()
        (inst.out / "inbox").mkdir(exist_ok=True)
        pids = {"reaper": inst.reaper.pid, "wm": None, "xvfb": inst.procs[0].pid}
        if len(inst.procs) == 3:
            pids["wm"] = inst.procs[1].pid
        record = {
            "name": name, "root": str(root), "out": str(inst.out), "app": str(inst.app), "display": inst.display,
            "screen": screen, "pids": pids, "starts": {k: _proc_start(v) if v else None for k, v in pids.items()},
            "started": time.time(), "version": "",
        }
        s = cls(record, inst, log)
        s._write_record()
        try:
            s._wait_ready(startup_timeout)
            if open is not None:
                s.open(open)
        except BaseException:
            s.stop()
            raise
        if current:
            set_current(name)
        return s

    @classmethod
    def attach(cls, name: str | None = None, log: Callable[[str], None] = _stderr_log) -> "Session":
        """Connect to a running session by name, or to the current session."""
        if name is None:
            name = current_name()
            if name is None:
                raise SessionNotFound("no current session; start one with `reaper-sandbox session start`")
        s = cls._load(name, log)
        if not s.alive:
            raise SessionError(f"session {name!r} is not running (REAPER exited); "
                               f"run `reaper-sandbox session stop {name}` to clean it up")
        return s

    @classmethod
    def _load(cls, name: str, log: Callable[[str], None] = _stderr_log) -> "Session":
        path = sessions_dir() / _check_name(name) / "session.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise SessionNotFound(f"no session named {name!r}; see `reaper-sandbox session list`") from None
        return cls(record, None, log)

    @classmethod
    def list(cls) -> list[dict]:
        """Every session folder: name, running, current, version, project folder, start time."""
        cur = current_name()
        rows = []
        base = sessions_dir()
        for rec in sorted(base.glob("*/session.json")) if base.exists() else []:
            try:
                s = cls(json.loads(rec.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError):
                continue
            rows.append({"name": s.name, "running": s.alive, "current": s.name == cur, "version": s.version,
                         "started": s.record.get("started"), "path": str(s.root)})
        return rows

    def _write_record(self) -> None:
        tmp = self.root / "session.json.tmp"
        tmp.write_text(json.dumps(self.record, indent=2), encoding="utf-8")
        tmp.replace(self.root / "session.json")

    def _wait_ready(self, timeout: float) -> None:
        ready = self.out / "ready.txt"
        deadline = time.monotonic() + timeout
        while not ready.exists():
            if not self.alive:
                raise SessionError(f"REAPER exited during start-up. Output tail:\n{self._reaper_log_tail()}")
            if time.monotonic() > deadline:
                raise SessionTimeout(f"REAPER did not start within {timeout:.0f} s. Output tail:\n{self._reaper_log_tail()}")
            self._pump()
            time.sleep(0.05)
        self.version = self.record["version"] = ready.read_text(encoding="utf-8").strip()
        self._write_record()

    def _reaper_log_tail(self, n: int = 1500) -> str:
        try:
            return (self.out / "reaper.log").read_text(errors="replace")[-n:]
        except OSError:
            return ""

    @property
    def alive(self) -> bool:
        """True while REAPER is running."""
        return _alive(self.record["pids"]["reaper"], self.record["starts"]["reaper"])

    def stop(self) -> None:
        """Close REAPER and its display and delete the session folder."""
        if self.alive:
            # the server loop ends, then REAPER quits on its own (S.finish in sandbox.lua); signals are the fallback
            (self.out / "quit.txt").write_text("quit", encoding="utf-8")
            pid, start = self.record["pids"]["reaper"], self.record["starts"]["reaper"]
            if not _wait_gone(pid, start, sandbox.QUIT_GRACE):
                self._log("warning: REAPER did not quit when asked; terminating it")
        self._cleanup()

    def _cleanup(self) -> None:
        if self._inst is not None:
            self._inst.stop()  # reaps its own children, then removes the folder
        else:
            pids, starts = self.record["pids"], self.record["starts"]
            for key in ("reaper", "wm", "xvfb"):
                _kill(pids.get(key), starts.get(key))
            shutil.rmtree(self.root, ignore_errors=True)
        if current_name() == self.name:
            set_current(None)

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    # ---- commands --------------------------------------------------------------------------------------------------

    def _pump(self) -> None:
        """While waiting on REAPER: answer stray dialogs and take requested screenshots.
        The fallback for dialogs the settings did not prevent; it warns when it has to act."""
        pid = self.record["pids"]["reaper"]
        wins = sandbox.list_windows(self._env)
        sandbox.handle_dialogs(self._env, pid, wins, self.out, self._dialog_state,
                               lambda msg: self._log(f"warning: {msg}"))
        sandbox.handle_shots(self._env, pid, wins, self.out)

    def lua(self, code: str, timeout: float = 60) -> dict:
        """Run Lua inside REAPER and return the reply: {"ok", "result", "error", "log", "checks", "seconds"}.

        The chunk receives the helper library S as `...`. Its return value comes back as JSON; a bare
        expression is returned as is. Return a function(S) to use S.sleep / S.wait / S.shot.
        A Lua error does not raise here: it comes back with ok=false and the traceback in "error".
        """
        if not self.alive:
            raise SessionError(f"session {self.name!r} is not running (REAPER exited)")
        cid = f"{time.time_ns():020d}-{secrets.token_hex(3)}"
        inbox = self.out / "inbox"
        tmp = inbox / f".{cid}.tmp"
        tmp.write_text(code, encoding="utf-8")
        tmp.rename(inbox / f"{cid}.lua")
        resp = self.out / f"resp_{cid}.json"
        deadline = time.monotonic() + timeout
        last_pump = 0.0
        while not resp.exists():
            if not self.alive:
                raise SessionError(f"REAPER exited while running the command. Output tail:\n{self._reaper_log_tail()}")
            now = time.monotonic()
            if now > deadline:
                raise SessionTimeout(f"no reply from REAPER after {timeout:g} s (the Lua may still be running)")
            if now - last_pump > 0.2:
                self._pump()
                last_pump = now
            time.sleep(0.01)
        data = json.loads(resp.read_text(encoding="utf-8"))
        resp.unlink(missing_ok=True)
        data.setdefault("ok", False)
        return data

    def eval(self, code: str, timeout: float = 60) -> Any:
        """Like lua(), but returns just the result and raises LuaError if the Lua failed."""
        r = self.lua(code, timeout)
        if not r["ok"]:
            first = (r.get("error") or "Lua error").splitlines()[0]
            raise LuaError(first, r)
        return r.get("result")

    def run_file(self, path: str | Path, timeout: float = 60) -> dict:
        """Run a Lua file inside REAPER (like lua(), with the file's name in tracebacks)."""
        path = Path(path).resolve()
        return self.lua(f"return dofile({_lua_str(str(path))})", timeout)

    def state(self) -> dict:
        """A summary of the project: tracks (name, volume, pan, mute, solo, FX), items, tempo, play state."""
        return self.eval(STATE_LUA)

    def open(self, path: str | Path, template: bool = False) -> None:
        """Open a project (.rpp), or start a new one from it with template=True. Never prompts."""
        p = Path(path).resolve()
        if not p.exists():
            raise FileNotFoundError(f"no such project: {p}")
        prefix = "template:" if template else "noprompt:"
        self.eval(f"reaper.Main_openProject({_lua_str(prefix + str(p))})")

    def save(self, path: str | Path | None = None) -> Path:
        """Save the project, to `path` if given (a copy; REAPER keeps the open project's own path).
        Returns where it was saved."""
        if path is None:
            saved = self.eval("reaper.Main_SaveProject(0, false) local _, f = reaper.EnumProjects(-1) return f")
            if not saved:
                raise SessionError("the project has never been saved; give a path")
            return Path(saved)
        p = Path(path).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        self.eval(f"reaper.Main_SaveProjectEx(0, {_lua_str(str(p))}, 0)")
        return p

    def render(self, out_dir: str | Path, *, stems: bool = False, regions: bool = False, format: str = "wav",
               pattern: str | None = None, srate: int = 0, tail_ms: int = 0, overwrite: bool = False,
               timeout: float = 600) -> list[Path]:
        """Render the open project offline into out_dir and return the files written.

        stems: one file per track instead of the master mix. regions: one file per region.
        format: wav (24-bit), flac, mp3 or ogg. pattern: REAPER's file name pattern ($project, $track,
        $region...); the default names files after the project, track and region. srate: 0 keeps the
        project's rate. Existing files are not replaced unless overwrite=True.
        """
        if format not in RENDER_FORMATS:
            raise ValueError(f"unknown format {format!r}; use one of {', '.join(RENDER_FORMATS)}")
        if pattern is None:
            parts = (["$region"] if regions else []) + (["$track"] if stems else [])
            pattern = "-".join(parts) or "$project"
        # Render into an empty folder REAPER owns, so it never asks about overwriting and every file is ours.
        stage = self.out / f"render_{secrets.token_hex(4)}"
        stage.mkdir()
        try:
            args = [str(stage), pattern, RENDER_FORMATS[format], stems, regions, int(srate), int(tail_ms)]
            self.eval(f"return (function(...) {RENDER_LUA} end)(table.unpack({_lua_list(args)}))", timeout=timeout)
            files = sorted(p for p in stage.rglob("*") if p.is_file())
            if not files:
                raise SessionError("REAPER rendered nothing (is the project empty?)")
            dest_dir = Path(out_dir)
            dest_dir.mkdir(parents=True, exist_ok=True)
            targets = [dest_dir / f.relative_to(stage) for f in files]
            clash = [t for t in targets if t.exists()]
            if clash and not overwrite:
                raise FileExistsError(f"would overwrite {clash[0]}" + (f" and {len(clash) - 1} more" if len(clash) > 1 else ""))
            for f, t in zip(files, targets):
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), t)
            return targets
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def action(self, command: int | str) -> int:
        """Run a REAPER action by id (40001) or named command ("_SWS_ABOUT"). Returns the numeric id."""
        if isinstance(command, str) and not command.lstrip("-").isdigit():
            code = (f"local id = reaper.NamedCommandLookup({_lua_str(command)}) "
                    f"if id == 0 then error('unknown action: ' .. {_lua_str(command)}, 0) end "
                    "reaper.Main_OnCommand(id, 0) return id")
        else:
            code = f"reaper.Main_OnCommand({int(command)}, 0) return {int(command)}"
        return int(self.eval(code))

    def screenshot(self, dest: str | Path, window: str = "main") -> Path:
        """Capture "main" (REAPER's main window), "screen" (the whole hidden display), "newest" (the newest
        window) or the first window whose title contains `window`. Returns the PNG path."""
        name = f"shot_{secrets.token_hex(4)}"
        pat = {"main": "@main", "screen": "@screen", "newest": "*"}.get(window, window)
        ack = str(self.eval(f"return function(S) return S.shot({_lua_str(name)}, {_lua_str(pat)}) end", timeout=30))
        src = self.out / f"{name}.png"
        if not ack.startswith("ok") or not src.exists():
            raise SessionError(f"screenshot failed: {ack}")
        out = Path(dest)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), out)
        return out

    def install(self, src: str | Path, dest: str = "") -> list[str]:
        """Copy a file or folder into REAPER's resource folder (Effects/..., Scripts/..., ColorThemes/...).
        Returns the destinations written."""
        return sandbox.copy_install(Path(self.record["app"]), sandbox.Install(Path(src), dest.strip("/\\")))

    @property
    def resource_path(self) -> Path:
        """REAPER's resource folder for this session."""
        return Path(self.record["app"])
