---
name: reaper-session
description: Drive a live headless REAPER from the shell with reaper-sandbox - start a session, open or create projects, run any Lua with the full ReaScript API, inspect the project state, take screenshots, save and stop. Use for any task that reads or changes a REAPER project (tracks, FX, MIDI, items, routing, tempo), or to develop and try out a ReaScript.
---

# Drive a live REAPER session

A session is a REAPER process that stays open between commands. You change it with Lua, which has the
**full ReaScript API** (`reaper.*`, plus SWS, js_ReaScriptAPI and ReaImGui when installed). Anything a
ReaScript can do, `lua` can do. The commands below are a starting point, not a limit.

If `reaper-sandbox doctor` fails, use the reaper-setup skill first.

On Windows the private copy stays on a hidden desktop. Only add `--show` at startup if the user wants
to watch. Never use their regular REAPER or its settings. In Codex's Windows MXC sandbox, child processes
end with each command. Use a one-shot run or one Python `with Session.start() as s:` block there.

## The loop

```bash
reaper-sandbox session list                                   # pick an unused name
reaper-sandbox session start work --no-use --open song.rpp    # or --template t.rpp, or neither for an empty project
reaper-sandbox lua -s work "reaper.CountTracks(0)"            # works in PowerShell, cmd and Bash
reaper-sandbox lua -s work --file edit.lua                    # longer edits from a file
reaper-sandbox state -s work --json                           # verify: tracks, FX, items, tempo...
reaper-sandbox session save -s work song-edited.rpp           # write to a NEW path unless told otherwise
reaper-sandbox session stop work                              # unsaved work is discarded
```

- Always pass `-s NAME` (or set `REAPER_SANDBOX_SESSION`) so you never touch someone else's session.
  Use `--no-use` so your session doesn't become the shared "current" one.
- Stop only sessions you started.
- `session open -s NAME other.rpp` switches project and discards unsaved edits.
- `session screenshot -s NAME shot.png [--window screen|newest|"title part"]` shows what REAPER shows.
  Windows captures only that session's windows. GPU-drawn plug-ins such as ReaImGui can appear black.
- `--install SRC[:DEST]` copies JSFX, scripts or other resources into the session's REAPER resource folder at
  start (e.g. `--install fx:Effects/mine`). `--env KEY=VALUE` passes variables (REAPER sees nothing else).

## Writing the Lua

- Inline code gets a helper table `S` as `...`: `local S = ... S.new_track("Bass")`.
- `return` a value (numbers, strings, tables) to get it back. With `--json` the reply is
  `{"ok", "result", "error", "log", "checks", "seconds"}` on stdout.
- To wait for REAPER (deferred work, rendering, UI), return `function(S) ... end` and use
  `S.wait(fn, timeout)` or `S.sleep(seconds)`. A file run with `--file` must use this form to receive `S`.
- Useful helpers: `S.log(...)`, `S.check(name, ok, detail)`, `S.new_track(name)`, `S.clear()`,
  `S.render(path)`, `S.shot(name, title)`. Everything else: call `reaper.*` directly.
- Wrap edits in `reaper.Undo_BeginBlock()` / `reaper.Undo_EndBlock("what", -1)` when the person will open
  the project afterwards. Call `reaper.UpdateArrange()` after visual changes before a screenshot.
- Action IDs work too: `reaper.Main_OnCommand(40001, 0)`, or
  `reaper.Main_OnCommand(reaper.NamedCommandLookup("_SWS_..."), 0)` for extension actions.

ReaScript API reference: https://www.reaper.fm/sdk/reascript/reascripthelp.html

## Errors

- Exit 5: the Lua raised an error. Read stderr (or the JSON `error` field), fix, retry.
- Exit 4: no reply in time (default 60 s, `--timeout`). REAPER may still be busy or showing a dialog.
  Take a screenshot and run `state` before retrying, so you don't apply an edit twice.
- Exit 3: no such session, or REAPER exited. `session list` shows what is running.

## From Python

```python
from reaper_sandbox import Session
s = Session.start(name="work")
s.eval("reaper.CountTracks(0)"); s.state(); s.save("out.rpp"); s.stop()
```

## One-shot runs (no session)

For a single script in a fresh, temporary REAPER: `reaper-sandbox reascript my_script.lua`,
`reaper-sandbox script harness.lua` (a file returning `function(S)`), `reaper-sandbox jsfx fx.jsfx --shot ui`.
They catch runtime errors and can screenshot or `--record out.mp4`.
