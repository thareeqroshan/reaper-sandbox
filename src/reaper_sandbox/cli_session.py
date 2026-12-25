"""The `session`, `lua` and `state` commands: drive a REAPER that stays open between commands.

A thin layer over reaper_sandbox.Session. Data goes to stdout (plain, or JSON with --json); messages and
hints go to stderr. Exit codes are fixed: see EXIT_CODES.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import sandbox
from .session import LuaError, Session, SessionError, SessionNotFound, SessionTimeout, current_name, set_current

# Public contract: documented in `reaper-sandbox --help` and stable across versions.
OK, CHECKS_FAILED, USAGE, ENVIRONMENT, TIMEOUT, SCRIPT_ERROR, INTERRUPTED = 0, 1, 2, 3, 4, 5, 130
EXIT_CODES = """exit codes:
  0    ok
  1    checks failed
  2    usage error (bad arguments, missing file)
  3    environment problem (REAPER not installed, no such session, REAPER exited)
  4    timeout
  5    Lua error inside REAPER
  130  interrupted (Ctrl-C)"""

JSON_SCHEMA = 1  # bumped only on breaking changes to --json output


class CliError(Exception):
    def __init__(self, message: str, code: int, hint: str = ""):
        super().__init__(message)
        self.code, self.hint = code, hint


def err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def emit_json(kind: str, data: dict) -> None:
    print(json.dumps({"schema": f"reaper-sandbox/{kind}/v{JSON_SCHEMA}", **data}, indent=2))


def _f(text: str) -> str:
    """Help text helper: dedent a block of examples."""
    import textwrap

    return textwrap.dedent(text).strip("\n")


def _parser(sub, name: str, help: str, examples: str, **kw) -> argparse.ArgumentParser:
    """A subcommand whose --help opens with examples, then the options."""
    import textwrap

    desc = f"{help}\n\nexamples:\n{textwrap.indent(_f(examples), '  ')}"
    return sub.add_parser(name, help=help, description=desc, formatter_class=argparse.RawDescriptionHelpFormatter, **kw)


def _session_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--session", "-s", metavar="NAME", default=os.environ.get("REAPER_SANDBOX_SESSION"),
                   help="session to use (default: $REAPER_SANDBOX_SESSION, else the current session)")


def _json_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--json", action="store_true", help="print machine-readable JSON on stdout")


def show_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--show", action="store_true",
                   help="Windows only: show the private REAPER on your desktop instead of keeping it hidden")


def add_parsers(sub) -> None:
    s = _parser(sub, "session", "start, list and stop REAPER sessions that stay open between commands", """
        reaper-sandbox session start --open song.rpp   # start REAPER; it becomes the current session
        reaper-sandbox lua "reaper.CountTracks(0)"      # later commands use the current session
        reaper-sandbox session save mixed.rpp
        reaper-sandbox session stop
    """)
    ss = s.add_subparsers(dest="session_cmd", required=True, metavar="COMMAND")

    st = _parser(ss, "start", "start REAPER on a hidden display and keep it running", """
        reaper-sandbox session start
        reaper-sandbox session start mix --open song.rpp
        reaper-sandbox session start --template band.rpp --install Effects/MyFX:Effects/MyFX
    """)
    st.add_argument("name", nargs="?", default="default", help="session name (default: default)")
    src = st.add_mutually_exclusive_group()
    src.add_argument("--open", metavar="FILE.rpp", help="project to open")
    src.add_argument("--template", metavar="FILE.rpp", help="start a new, unsaved project from this project or template")
    st.add_argument("--install", "-i", action="append", default=[], metavar="SRC[:DEST]",
                    help="copy a file or folder into REAPER's resource folder first (repeatable)")
    st.add_argument("--env", action="append", default=[], metavar="KEY[=VALUE]",
                    help="environment variable for REAPER (repeatable); KEY alone passes this shell's value")
    st.add_argument("--screen", default="1280x720x24", help="hidden display size, WxHxDEPTH (default 1280x720x24)")
    st.add_argument("--timeout", type=float, default=60, help="seconds to wait for REAPER to start (default 60)")
    st.add_argument("--no-use", action="store_true", help="do not make it the current session")
    show_arg(st)
    _json_arg(st)

    sp = _parser(ss, "stop", "close REAPER and delete the session", """
        reaper-sandbox session stop
        reaper-sandbox session stop mix
        reaper-sandbox session stop --all
    """)
    sp.add_argument("name", nargs="?", help="session name (default: the current session)")
    sp.add_argument("--all", action="store_true", help="stop every session")
    _json_arg(sp)

    ls = _parser(ss, "list", "show sessions", """
        reaper-sandbox session list
        reaper-sandbox session list --json
    """)
    _json_arg(ls)

    us = _parser(ss, "use", "make a session the current one", """
        reaper-sandbox session use mix
    """)
    us.add_argument("name")

    sv = _parser(ss, "save", "save the project (to FILE if given)", """
        reaper-sandbox session save                 # save in place
        reaper-sandbox session save out/mixed.rpp   # save a copy
    """)
    sv.add_argument("file", nargs="?", help="where to save a copy (default: the project's own file)")
    _session_arg(sv)
    _json_arg(sv)

    op = _parser(ss, "open", "open a project in the session (unsaved changes are discarded)", """
        reaper-sandbox session open song.rpp
    """)
    op.add_argument("file")
    op.add_argument("--template", action="store_true", help="open as a new, unsaved project")
    _session_arg(op)

    sh = _parser(ss, "screenshot", "save a PNG of REAPER's main window, the whole screen, or a window by title", """
        reaper-sandbox session screenshot main.png
        reaper-sandbox session screenshot mixer.png --window Mixer
        reaper-sandbox session screenshot all.png --window screen
    """)
    sh.add_argument("file")
    sh.add_argument("--window", default="main", help="main (default), screen, newest, or part of a window title")
    _session_arg(sh)

    lu = _parser(sub, "lua", "run Lua (the full ReaScript API) in a session and print the result", """
        reaper-sandbox lua "reaper.CountTracks(0)"
        reaper-sandbox lua "reaper.InsertTrackAtIndex(0, true)"
        reaper-sandbox lua --file add_reverb.lua
        echo 'return reaper.GetAppVersion()' | reaper-sandbox lua -
        reaper-sandbox lua --json "return {tempo = reaper.Master_GetTempo()}"

        The code gets the helper library S as `...` (S.check, S.log, S.new_track...).
        Return a value to print it; return function(S) ... end to use S.sleep or S.wait.
    """)
    lu.add_argument("code", nargs="?", help="Lua code; a bare expression is returned; '-' reads stdin")
    lu.add_argument("--file", "-f", metavar="FILE.lua", help="run a Lua file instead")
    lu.add_argument("--timeout", type=float, default=60, help="seconds to wait for a reply (default 60)")
    _session_arg(lu)
    _json_arg(lu)

    rn = _parser(sub, "render", "render a project offline: the master mix, stems or regions, as WAV, FLAC, MP3 or OGG", """
        reaper-sandbox render song.rpp                                  # song.wav in the current folder
        reaper-sandbox render song.rpp --stems --format flac --out stems/
        reaper-sandbox render song.rpp --regions --out regions/
        reaper-sandbox render --out mix/                                # the open project of the current session

        With a FILE, a fresh REAPER opens it, renders and closes. Without one, the session's project is rendered.
    """)
    rn.add_argument("file", nargs="?", metavar="FILE.rpp", help="project to render (default: the session's open project)")
    rn.add_argument("--out", "-o", default=".", metavar="DIR", help="folder for the rendered files (default: current folder)")
    rn.add_argument("--stems", action="store_true", help="one file per track instead of the master mix")
    rn.add_argument("--regions", action="store_true", help="one file per region")
    rn.add_argument("--format", "-f", default="wav", choices=["wav", "flac", "mp3", "ogg"], help="default: wav (24-bit)")
    rn.add_argument("--srate", type=int, default=0, metavar="HZ", help="sample rate (default: the project's)")
    rn.add_argument("--tail", type=int, default=0, metavar="MS", help="render this much tail after the end")
    rn.add_argument("--pattern", metavar="PATTERN", help="REAPER file name pattern, e.g. '$project-$track'")
    rn.add_argument("--force", action="store_true", help="replace files that already exist")
    rn.add_argument("--timeout", type=float, default=600, help="seconds to allow for the render (default 600)")
    show_arg(rn)
    _session_arg(rn)
    _json_arg(rn)

    sa = _parser(sub, "state", "summarise the session's project: tracks, FX, tempo, items", """
        reaper-sandbox state
        reaper-sandbox state --json
    """)
    _session_arg(sa)
    _json_arg(sa)


# ---- helpers --------------------------------------------------------------------------------------------------------

def _attach(name: str | None) -> Session:
    try:
        return Session.attach(name)
    except SessionNotFound as e:
        if name is None:
            raise CliError("no current session", ENVIRONMENT, "start one with: reaper-sandbox session start") from None
        raise CliError(f"no session named {name!r}", ENVIRONMENT, "see your sessions with: reaper-sandbox session list") from None
    except SessionError as e:
        raise CliError(str(e), ENVIRONMENT) from None


def parse_env(items: list[str]) -> dict[str, str]:
    """--env values: KEY=VALUE, or KEY alone for this shell's value of KEY."""
    env = {}
    for item in items:
        k, eq, v = item.partition("=")
        if not k:
            raise CliError(f"--env must be KEY=VALUE or KEY, got {item!r}", USAGE)
        if not eq:
            if k not in os.environ:
                raise CliError(f"--env {k}: {k} is not set in this shell", USAGE, f"give a value: --env {k}=VALUE")
            v = os.environ[k]
        env[k] = v
    return env


def _existing(path: str, what: str) -> Path:
    p = Path(path)
    if not p.exists():
        raise CliError(f"{what} not found: {p}", USAGE)
    return p


def parse_installs(specs: list[str]) -> list[sandbox.Install]:
    try:
        installs = [sandbox.parse_install(x) for x in specs]
    except ValueError as e:
        raise CliError(str(e), USAGE) from None
    for inst in installs:
        _existing(str(inst.src), "--install source")
    return installs


def _fmt_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (int, float)):
        return str(v)
    return json.dumps(v, indent=2)


def _ago(t: float | None) -> str:
    if not t:
        return "?"
    s = int(time.time() - t)
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    return f"{s // 3600}h ago"


# ---- commands -------------------------------------------------------------------------------------------------------

def cmd_start(a) -> int:
    from . import setup_env

    if setup_env.installed_version() is None:
        raise CliError(f"REAPER is not installed (looked in {setup_env.REAPER_DIR})", ENVIRONMENT,
                       "install it with: reaper-sandbox setup")
    installs = parse_installs(a.install)
    project = _existing(a.open or a.template, "project") if (a.open or a.template) else None
    if not a.json:
        err(f"Starting REAPER for session '{a.name}'...")
    t0 = time.monotonic()
    try:
        s = Session.start(a.name, current=not a.no_use, installs=installs, env=parse_env(a.env), screen=a.screen,
                          startup_timeout=a.timeout, show=a.show)
    except SessionTimeout as e:
        raise CliError(str(e), TIMEOUT) from None
    except SessionError as e:
        raise CliError(str(e), ENVIRONMENT) from None
    try:
        if project is not None:
            s.open(project, template=bool(a.template))
    except BaseException:
        s.stop()
        raise
    secs = time.monotonic() - t0
    if a.json:
        emit_json("session", {"name": s.name, "version": s.version, "current": not a.no_use, "path": str(s.root),
                              "project": str(project.resolve()) if project else None, "seconds": round(secs, 2)})
    else:
        print(s.name)
        err(f"Session '{s.name}' is running REAPER {s.version} ({secs:.1f} s)"
            + ("" if a.no_use else " and is now the current session") + ".")
        err(f'Next: reaper-sandbox lua -s {s.name} "reaper.CountTracks(0)"   |   reaper-sandbox session stop {s.name}')
    return OK


def cmd_stop(a) -> int:
    if a.all:
        names = [r["name"] for r in Session.list()]
    else:
        name = a.name or current_name()
        if name is None:
            raise CliError("no current session to stop", ENVIRONMENT, "see your sessions with: reaper-sandbox session list")
        names = [name]
    stopped = []
    for name in names:
        try:
            Session._load(name).stop()
        except SessionNotFound as e:
            raise CliError(str(e), ENVIRONMENT, "see your sessions with: reaper-sandbox session list") from None
        stopped.append(name)
        if not a.json:
            err(f"Stopped session '{name}'.")
    if a.json:
        emit_json("stop", {"stopped": stopped})
    elif not stopped:
        err("No sessions to stop.")
    return OK


def cmd_list(a) -> int:
    rows = Session.list()
    if a.json:
        emit_json("sessions", {"sessions": rows})
        return OK
    if not rows:
        err("No sessions. Start one with: reaper-sandbox session start")
        return OK
    w = max(len(r["name"]) for r in rows)
    print(f"  {'NAME':<{w}}  {'STATUS':<8}  {'REAPER':<22}  STARTED")
    for r in rows:
        mark = "*" if r["current"] else " "
        status = "running" if r["running"] else "exited"
        print(f"{mark} {r['name']:<{w}}  {status:<8}  {r['version'] or '?':<22}  {_ago(r['started'])}")
    return OK


def cmd_use(a) -> int:
    _attach(a.name)
    set_current(a.name)
    err(f"Current session is now '{a.name}'.")
    return OK


def cmd_save(a) -> int:
    s = _attach(a.session)
    try:
        path = s.save(a.file)
    except LuaError as e:
        raise CliError(f"REAPER could not save: {e}", SCRIPT_ERROR) from None
    except SessionError as e:
        raise CliError(str(e), USAGE, "give a path: reaper-sandbox session save FILE.rpp") from None
    if a.json:
        emit_json("save", {"file": str(path)})
    else:
        print(path)
    return OK


def cmd_open(a) -> int:
    path = _existing(a.file, "project")
    _attach(a.session).open(path, template=a.template)
    err(f"Opened {path}.")
    return OK


def cmd_screenshot(a) -> int:
    s = _attach(a.session)
    try:
        out = s.screenshot(a.file, window=a.window)
    except LuaError as e:
        raise CliError(f"screenshot failed: {e}", SCRIPT_ERROR) from None
    except SessionError as e:
        raise CliError(str(e), ENVIRONMENT) from None
    print(out)
    return OK


def cmd_lua(a) -> int:
    if a.file and a.code:
        raise CliError("give Lua code or --file, not both", USAGE)
    if a.file:
        code_path = _existing(a.file, "Lua file").resolve()
        code = f"return dofile({sandbox.lua_string(code_path)})"
    elif a.code == "-":
        code = sys.stdin.read()
    elif a.code:
        code = a.code
    else:
        raise CliError("no Lua to run", USAGE, 'try: reaper-sandbox lua "reaper.CountTracks(0)"')
    s = _attach(a.session)
    reply = s.lua(code, timeout=a.timeout)
    checks = reply.get("checks") or []
    failed = [c for c in checks if not c.get("ok")]
    if a.json:
        emit_json("lua", {"session": s.name, **reply})
    else:
        for line in reply.get("log") or []:
            err(f"[log] {line}")
        for c in checks:
            det = f"  -- {c['detail']}" if c.get("detail") else ""
            err(f"{'PASS' if c.get('ok') else 'FAIL'} {c.get('name')}{det}")
        if reply["ok"]:
            text = _fmt_value(reply.get("result"))
            if text:
                print(text)
        else:
            err("error: Lua error in REAPER\n" + (reply.get("error") or ""))
    if not reply["ok"]:
        return SCRIPT_ERROR
    return CHECKS_FAILED if failed else OK


def cmd_render(a) -> int:
    from . import setup_env

    project = _existing(a.file, "project") if a.file else None
    if project is not None and project.suffix.lower() != ".rpp":
        raise CliError(f"not a REAPER project: {project}", USAGE)
    t0 = time.monotonic()
    if project is None:
        if a.show:
            raise CliError("use --show with a project file or when starting the session", USAGE)
        s, own = _attach(a.session), False
    else:
        if setup_env.installed_version() is None:
            raise CliError(f"REAPER is not installed (looked in {setup_env.REAPER_DIR})", ENVIRONMENT,
                           "install it with: reaper-sandbox setup")
        if not a.json:
            err(f"Rendering {project} ...")
        try:
            s, own = Session.start(open=project, show=a.show), True
        except SessionTimeout as e:
            raise CliError(str(e), TIMEOUT) from None
    try:
        files = s.render(a.out, stems=a.stems, regions=a.regions, format=a.format, pattern=a.pattern,
                         srate=a.srate, tail_ms=a.tail, overwrite=a.force, timeout=a.timeout)
    except FileExistsError as e:
        raise CliError(str(e), USAGE, "add --force to replace them, or pick another --out") from None
    except LuaError as e:
        raise CliError(f"render failed: {e}", SCRIPT_ERROR) from None
    except SessionTimeout as e:
        raise CliError(str(e), TIMEOUT) from None
    except SessionError as e:
        raise CliError(str(e), CHECKS_FAILED if s.alive else ENVIRONMENT) from None
    finally:
        if own:
            s.stop()
    secs = time.monotonic() - t0
    if a.json:
        emit_json("render", {"files": [{"path": str(f.resolve()), "bytes": f.stat().st_size} for f in files],
                             "seconds": round(secs, 2)})
    else:
        for f in files:
            print(f)
        err(f"Rendered {len(files)} file(s) in {secs:.1f} s.")
    return OK


def cmd_state(a) -> int:
    s = _attach(a.session)
    st = s.state()
    if a.json:
        emit_json("state", {"session": s.name, **st})
        return OK
    tracks = st.get("tracks") or []
    play = {0: "stopped", 1: "playing", 2: "paused", 5: "recording", 6: "recording (paused)"}.get(st.get("play_state"), "?")
    print(f"Project  {st.get('project') or '(unsaved)'}")
    print(f"Tempo    {_fmt_value(st.get('tempo'))} BPM   {play}   cursor {st.get('cursor', 0):.2f} s   "
          f"length {st.get('length', 0):.2f} s")
    print(f"Tracks   {len(tracks)}   items {st.get('items', 0)}")
    for t in tracks:
        flags = " ".join(f for f, on in (("M", t.get("mute")), ("S", t.get("solo"))) if on)
        print(f"  {t['index'] + 1:>3}. {t.get('name') or '(unnamed)':<24} {t.get('volume_db', 0):+6.1f} dB  "
              f"pan {t.get('pan', 0):+.2f}  items {t.get('items', 0)}  {flags}".rstrip())
        for fx in t.get("fx") or []:
            print(f"         fx {fx['index'] + 1}: {fx['name']}" + ("" if fx.get("enabled", True) else " (bypassed)"))
    return OK


COMMANDS = {
    ("session", "start"): cmd_start, ("session", "stop"): cmd_stop, ("session", "list"): cmd_list,
    ("session", "use"): cmd_use, ("session", "save"): cmd_save, ("session", "open"): cmd_open,
    ("session", "screenshot"): cmd_screenshot, ("lua", None): cmd_lua, ("state", None): cmd_state,
    ("render", None): cmd_render,
}


def handles(cmd: str) -> bool:
    return cmd in ("session", "lua", "state", "render")


def run(a) -> int:
    fn = COMMANDS[(a.cmd, getattr(a, "session_cmd", None))]
    try:
        return fn(a)
    except CliError as e:
        err(f"error: {e}")
        if e.hint:
            err(f"  hint: {e.hint}")
        return e.code
    except SessionTimeout as e:
        err(f"error: {e}")
        return TIMEOUT
    except (SessionError, OSError) as e:
        err(f"error: {e}")
        return ENVIRONMENT
