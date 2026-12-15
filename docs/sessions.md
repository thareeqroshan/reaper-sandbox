# Sessions, files and dialogs

```bash
reaper-sandbox session start mix
reaper-sandbox session start scratch --no-use
reaper-sandbox session list
```

You should see two running sessions. The star beside `mix` marks the current one. Each session has a separate REAPER process, project, portable settings and Xvfb display. Xvfb provides the screen REAPER needs without showing windows on your desktop.

## Choose a session

```bash
reaper-sandbox lua -s scratch 'local S = ... S.new_track("Bass")'
reaper-sandbox state -s mix
reaper-sandbox session use scratch
reaper-sandbox state -s scratch
```

Only `scratch` contains Bass. For commands that accept `-s`, an explicit `--session NAME` takes priority over `REAPER_SANDBOX_SESSION`, then the current session. The current selection is shared across terminals using the same session directory. Scripts can use explicit names to avoid surprises.

`session start` defaults to `default`. Names may contain letters, digits, hyphens, underscores and dots. Avoid a leading dot and the reserved name `current`.

## Inspect and close

```bash
reaper-sandbox session screenshot -s scratch screen.png --window screen
reaper-sandbox session save -s scratch bass.rpp
```

The default screenshot shows the main window. Select `screen` for all windows, `newest` for the latest one or a quoted part of a title. Check the saved file before closing.

```bash
reaper-sandbox session stop scratch
reaper-sandbox session stop mix
```

Stopping deletes the session folder and discards unsaved work. Use positional names with `stop`. Without a name it stops the current session. `--all` affects every session in the directory. **Opening another project with `session open` also discards unsaved edits.**

## What runs in the background

A Lua loop in REAPER reads command files from the session directory and writes replies there. Closing your terminal leaves the session running. No separate command server is needed. Known dialogs are suppressed or handled automatically. If a command stalls, [inspect the screen and logs](troubleshooting.md).

By contrast, `render FILE.rpp`, `jsfx`, `reascript`, `script`, `test` and `audio render` launch temporary instances. Keep outputs outside temporary folders.

## Environment variables

| Variable | Purpose and default |
| --- | --- |
| `REAPER_SANDBOX_HOME` | Download cache, extensions and license. Defaults to `~/.cache/reaper-sandbox/`. |
| `REAPER_SANDBOX_SESSIONS` | Session directory. Defaults to `$XDG_STATE_HOME/reaper-sandbox/sessions/`, normally `~/.local/state/reaper-sandbox/sessions/`. |
| `REAPER_SANDBOX_SESSION` | Preferred name for CLI commands that accept `-s`. |
| `REAPER_SANDBOX_LIB`, `REAPER_SANDBOX_OUT`, `REAPER_SANDBOX_TESTS` | Internal paths supplied to Lua by the runner. Leave these to the runner. |

Set cache and state variables before setup or startup and use the same values in later terminals. Pass extra variables into REAPER with repeated `--env KEY=VALUE`. Use `--install examples/jsfx:Effects/tiny` at startup to copy files into the portable resource folder. The copy disappears when the session stops.

---

[All guides](README.md) · [Repository home](../README.md)
