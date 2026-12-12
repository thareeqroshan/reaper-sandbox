"""A live REAPER you can drive step by step: from Python, from `reaper-sandbox serve` (JSON lines), or over MCP.

    from reaper_sandbox.session import Session
    with Session() as rs:
        rs.lua('S.new_track("Drums")')
        print(rs.state()["tracks"])
        rs.screenshot("after.png")
"""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import sandbox, setup_env

STATE_LUA = r"""
local function db(v) return v > 0 and 20 * math.log(v, 10) or -150 end
local p = { tracks = {}, tempo = reaper.Master_GetTempo(), play_state = reaper.GetPlayState(),
  cursor = reaper.GetCursorPosition(), length = reaper.GetProjectLength(0), items = reaper.CountMediaItems(0) }
local _, pname = reaper.GetProjectName(0, "")
p.project = pname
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


class SessionError(RuntimeError):
    pass


class Session:
    """One REAPER kept open on a virtual display. Thread-safe for one caller at a time."""

    def __init__(self, *, screen: str = "1280x720x24", installs: list[sandbox.Install] | None = None,
                 reaper_dir: Path | None = None, plugins_dir: Path | None = None, license_path: Path | None = None,
                 env: dict[str, str] | None = None, shots_dir: Path | None = None, startup_timeout: float = 60,
                 quiet: bool = False):
        self.shots_dir = Path(shots_dir) if shots_dir else Path(tempfile.mkdtemp(prefix="reaper-sandbox-shots-"))
        self.cfg = sandbox.RunConfig(
            reaper_dir=Path(reaper_dir or setup_env.REAPER_DIR),
            plugins_dir=Path(plugins_dir or setup_env.PLUGINS_DIR),
            startup_lua=f"dofile({json.dumps(str(sandbox.LUA_DIR / 'server.lua'))})\n",
            installs=list(installs or []),
            license_path=Path(license_path) if license_path else setup_env.LICENSE_PATH,
            screen=screen, tag="session", env=dict(env or {}), record_fps=15,
        )
        self.startup_timeout = startup_timeout
        self.quiet = quiet
        self.inst: sandbox.Instance | None = None
        self._n = 0
        self._shot = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._pump: threading.Thread | None = None
        self.version = ""

    # lifecycle
    def start(self) -> "Session":
        if self.inst is not None:
            return self
        inst = sandbox.Instance(self.cfg)
        if self.quiet:
            inst.log = lambda msg: None
        self.inst = inst
        inst.start()
        self._stop.clear()
        self._pump = threading.Thread(target=self._pump_loop, daemon=True)
        self._pump.start()
        ready = inst.out / "ready.txt"
        deadline = time.monotonic() + self.startup_timeout
        while not ready.exists():
            if not inst.alive or time.monotonic() > deadline:
                tail = (inst.out / "reaper.log").read_text(errors="replace")[-1500:] if (inst.out / "reaper.log").exists() else ""
                self.close()
                raise SessionError(f"REAPER did not start a session. Output tail:\n{tail}")
            time.sleep(0.1)
        self.version = ready.read_text().strip()
        self._n = 0
        return self

    def _pump_loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.inst is not None:
                    self.inst.pump()
            except Exception:  # never let the helper thread die
                pass
            time.sleep(0.1)

    def close(self) -> None:
        inst, self.inst = self.inst, None
        if inst is None:
            return
        (inst.out / "quit.txt").write_text("quit")
        time.sleep(0.3)
        self._stop.set()
        if self._pump is not None:
            self._pump.join(timeout=2)
        inst.stop()

    def restart(self) -> "Session":
        self.close()
        return self.start()

    def __enter__(self) -> "Session":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def alive(self) -> bool:
        return self.inst is not None and self.inst.alive

    def _need(self) -> sandbox.Instance:
        if self.inst is None:
            self.start()
        if not self.inst.alive:
            raise SessionError("REAPER has exited; call restart()")
        return self.inst

    # commands
    def lua(self, code: str, timeout: float = 60) -> dict:
        """Run Lua inside REAPER. `...` is the helper library S; a returned value comes back as JSON.
        Returns {"ok", "result", "error", "log", "checks"}."""
        with self._lock:
            inst = self._need()
            self._n += 1
            n = self._n
            tmp = inst.out / f"cmd_{n}.lua.tmp"
            tmp.write_text(code, encoding="utf-8")
            tmp.rename(inst.out / f"cmd_{n}.lua")
            resp = inst.out / f"resp_{n}.json"
            deadline = time.monotonic() + timeout
            while not resp.exists():
                if not inst.alive:
                    raise SessionError("REAPER exited while running the command")
                if time.monotonic() > deadline:
                    raise SessionError(f"no reply after {timeout:.0f} s (the Lua may still be running)")
                time.sleep(0.03)
            data = json.loads(resp.read_text(encoding="utf-8"))
            resp.unlink(missing_ok=True)
        data.setdefault("ok", False)
        return data

    def eval(self, code: str, timeout: float = 60):
        """Like lua(), but returns the result and raises SessionError on a Lua error."""
        r = self.lua(code, timeout)
        if not r["ok"]:
            raise SessionError(r.get("error") or "Lua error")
        return r.get("result")

    def state(self) -> dict:
        """Tracks (name, volume, pan, mute, solo, FX), items, tempo, play state, cursor."""
        return self.eval(STATE_LUA)

    def action(self, command: int | str) -> dict:
        """Run a REAPER action by id (40001) or named command ("_SWS_ABOUT", "_RS...")."""
        if isinstance(command, str) and not command.lstrip("-").isdigit():
            code = (f"local id = reaper.NamedCommandLookup({json.dumps(command)}) "
                    f"if id == 0 then error('unknown action: ' .. {json.dumps(command)}) end "
                    "reaper.Main_OnCommand(id, 0) return id")
        else:
            code = f"reaper.Main_OnCommand({int(command)}, 0) return {int(command)}"
        return self.lua(code)

    def screenshot(self, dest: str | Path | None = None, window: str = "main") -> Path:
        """Capture "main" (REAPER's main window), "screen" (everything), "newest" (the newest window),
        or the first window whose title contains `window`. Returns the PNG path."""
        inst = self._need()
        self._shot += 1
        name = f"shot_{self._shot}"
        pat = {"main": "@main", "screen": "@screen", "newest": "*"}.get(window, window)
        r = self.lua(f"return S.shot({json.dumps(name)}, {json.dumps(pat)})", timeout=20)
        ack = str(r.get("result") or r.get("error"))
        src = inst.out / f"{name}.png"
        if not ack.startswith("ok") or not src.exists():
            raise SessionError(f"screenshot failed: {ack}")
        out = Path(dest) if dest else self.shots_dir / f"{name}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), out)
        return out

    def install(self, src: str | Path, dest: str = "") -> list[str]:
        """Copy a file or folder into REAPER's resource folder (Effects/..., Scripts/..., ColorThemes/...)."""
        inst = self._need()
        return inst.install(sandbox.Install(Path(src), dest.strip("/\\")))

    @property
    def resource_path(self) -> Path:
        return self._need().app

    def record_start(self) -> bool:
        return self._need().start_recording()

    def record_stop(self, *dests: str | Path) -> list[str]:
        inst = self._need()
        return inst.stop_recording([Path(d) for d in dests] or [self.shots_dir / "recording.mp4"])
