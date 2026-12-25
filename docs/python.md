# Control REAPER from Python

```python
from reaper_sandbox import Session

with Session.start(open="song.rpp") as s:
    print(s.eval("reaper.CountTracks(0)"))
    print(s.render("stems/", stems=True, format="flac"))
    s.screenshot("main.png")
```

Run from the folder containing `song.rpp` in your [configured Python environment](install.md). This prints the track count and a list of output paths. The context manager closes REAPER even if an exception leaves the block. Save any project edits before leaving it.

## Connect to a running session

```python
from reaper_sandbox import Session

print(Session.list())
s = Session.attach("mix")
print(s.state()["tracks"])
```

Start `mix` first with `reaper-sandbox session start mix`. Attaching leaves it running. Call `s.stop()` only when you want to close it. A `with` block around an attached session will also stop it on exit.

## Start and find sessions

| Call | Behavior |
| --- | --- |
| `Session.start(name=None, **options)` | Starts REAPER and waits for it to respond. Python generates a unique name by default and leaves the current selection unchanged. |
| `Session.attach(name=None, log=...)` | Connects by name or uses the current session. Pass a name explicitly to override the current selection. |
| `Session.list()` | Returns dictionaries with `name`, `running`, `current`, `version`, `started` and `path`. |
| `s.stop()` | Closes REAPER and the hidden display, then removes the session folder. |

The keyword-only options for `Session.start` are listed below.

| Option | Meaning |
| --- | --- |
| `open` | Project path to load. Omit for an empty project. |
| `current=False` | Set to `True` for later CLI calls and `Session.attach()` to use this session. |
| `show=False` | On Windows, set to `True` to watch the private copy on your normal desktop. |
| `screen="1280x720x24"` | Width, height and color depth. |
| `installs` | List of `reaper_sandbox.sandbox.Install` objects to copy at startup. |
| `env` | Dictionary of string environment variables for REAPER. |
| `reaper_dir`, `plugins_dir`, `license_path` | Linux path overrides. On Windows use only the private setup cache. |
| `startup_timeout=60` | Maximum startup wait in seconds. |
| `log` | Callback receiving log messages. Defaults to stderr. |

Inspect `s.name`, `s.version`, `s.alive` and `s.resource_path` for the session name, REAPER version, process status and portable resource directory.

## Run code and handle failures

```python
from reaper_sandbox import LuaError, Session

with Session.start() as s:
    reply = s.lua('local S = ... S.check("has tracks", reaper.CountTracks(0) > 0)')
    print(reply["ok"], reply["checks"])
    try:
        s.eval("error('boom')")
    except LuaError as error:
        print(error.traceback)
```

The first command completes successfully and records a failed check on the empty project. The second deliberately raises a Lua error.

| Method | Return value |
| --- | --- |
| `s.lua(code, timeout=60)` | Reply dictionary with `ok`, `log`, `checks`, `seconds` and a result or error when present. Inspect failed checks separately. |
| `s.run_file(path, timeout=60)` | Same reply as `lua`, with the file path in Lua tracebacks. |
| `s.eval(code, timeout=60)` | Result only. Raises `LuaError` on Lua failure. |
| `s.action(command)` | Executes a numeric action ID or named command such as `"_SWS_ABOUT"` and returns its numeric ID. |
| `s.state()` | Dictionary summarizing tracks, FX, items, tempo, cursor and playback. |
| `s.open(path, template=False)` | Opens a project without prompting, discarding unsaved changes. Set `template=True` for a new unsaved project. |
| `s.save(path=None)` | Returns the saved `Path`. An explicit path writes a copy and leaves the open project's path unchanged. |
| `s.install(src, dest="")` | Copies a resource and returns destination strings. Example: `s.install("examples/jsfx", "Effects/tiny")`. |
| `s.screenshot(dest, window="main")` | Returns a PNG path. Use `"screen"`, `"newest"` or a title substring for other windows. |

## Render options

```python
from reaper_sandbox import Session

with Session.start(open="song.rpp") as s:
    files = s.render("delivery/", stems=True, regions=True, format="wav",
                     pattern="$region-$track", srate=48000, tail_ms=1000,
                     overwrite=False, timeout=600)
    for path in files:
        print(path)
```

Only `out_dir` is positional. By default `stems=False` and `regions=False` render the full master. `format` accepts `wav` (default), `flac`, `mp3` or `ogg`. `pattern=None` uses the [selection's default name](render.md). `srate=0` keeps the project rate and `tail_ms=0` adds no tail. A collision raises `FileExistsError` unless `overwrite=True`. An unknown format raises `ValueError`.

## Exceptions

Import `SessionError`, `SessionNotFound`, `SessionTimeout` and `LuaError` from `reaper_sandbox`. The last three derive from `SessionError`. `LuaError.reply` holds the full reply. A timeout ends the caller's wait and Lua may still be running. [Inspect the session](troubleshooting.md) before retrying an edit.

---

[All guides](README.md) · [Repository home](../README.md)
