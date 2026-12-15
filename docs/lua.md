# Use the Lua helper library

```bash
reaper-sandbox session start checks
reaper-sandbox lua -s checks 'local S = ... S.log("Tracks", reaper.CountTracks(0))'
reaper-sandbox session stop checks
```

The log shows a track count of zero. Inline Lua receives the helper table `S` through `...`. A bare expression such as `reaper.CountTracks(0)` prints its value. For a block of statements, use `return` to send a result back.

## Write a reusable file

Save this as `check.lua` and run `reaper-sandbox script check.lua`. Expect a passing check and a main-window capture under `shots/`.

```lua
return function(S)
  local track = S.new_track("Drums")
  local ready = S.wait(function()
    return reaper.CountTracks(0) == 1
  end, 2)
  S.check("One track", ready, reaper.CountTracks(0))
  S.log("Track number", reaper.GetMediaTrackInfo_Value(track, "IP_TRACKNUMBER"))
  S.main_shot("arrangement")
end
```

Returning a function lets the helper yield control to REAPER while it waits. Use this form in `script`, test files and `lua --file`. A file loaded by `lua --file` runs through `dofile`, so its top-level `...` does not receive `S`. In a live session, use `session screenshot` for an image that persists after shutdown.

## Helper reference

| Call | Effect |
| --- | --- |
| `S.env(name)` | Reads a variable from REAPER's environment. |
| `S.log(...)` | Appends a line to the log. |
| `S.check(name, ok, detail)` | Records a check and returns `ok`. Failure does not stop Lua. Use `if not S.check(...) then return end` to stop early. |
| `S.new_track(name)` | Appends a named track and returns its REAPER track handle. |
| `S.clear()` | Deletes every track in the project. |
| `S.sleep(seconds)` | Lets REAPER run for the specified interval. |
| `S.wait(fn, timeout)` | Polls until the function returns a truthy value. Returns false after the timeout, five seconds by default. |
| `S.wait_ready(timeout)` | Waits for the startup reminder to clear. Default timeout is 15 seconds with js_ReaScriptAPI. |
| `S.shot(name, title)` | Requests a PNG by partial window title or the newest window if omitted. Returns a status string. |
| `S.screen(name)`, `S.main_shot(name)` | Capture the full display or main window. Supply the name without `.png`. |
| `S.record_start()`, `S.caption(text)` | Mark recording start and set captions in a one-shot run with `--record`. See the [demo script](../examples/demos/session.lua). |
| `S.render(path, opts)` | Renders the entire master to an absolute WAV path and returns whether the file appeared. **Removes any existing file at that path first.** |

For `S.render` the optional table accepts `float` (true for 32-bit float, otherwise 24-bit PCM), `srate` (project rate by default), `channels` (2), `tail_ms` (0) and `timeout` (30 seconds). For stems or regions use [project rendering](render.md).

The runner handles startup, scheduling and completion. You do not need to call `S.boot`, `S.run` or `S.finish` yourself. See the [implementation](../src/reaper_sandbox/lua/sandbox.lua) and [assertion helpers](assertions.md).

---

[All guides](README.md) · [Repository home](../README.md)
