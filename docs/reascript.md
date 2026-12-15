# Run a Lua ReaScript

```bash
reaper-sandbox reascript examples/scripts/make_tracks.lua --json tracks.json
```

From the [repository root](install.md#run-the-repository-examples), this runs [make_tracks.lua](../examples/scripts/make_tracks.lua) in a fresh REAPER and saves the run report. The temporary project closes afterwards. To keep the tracks, [run the script in a live project](edit.md).

## Capture a script window

For a Lua script that opens a window, replace the filename and title with yours.

```bash
reaper-sandbox reascript my_panel.lua --setup examples/scripts/make_tracks.lua \
  --wait 3 --shot panel --shot-title "My Panel" --json panel.json
```

The setup file runs first. The runner watches deferred callbacks for errors during the wait and requests `shots/panel.png`. Omit `--shot-title` to capture the newest window. Increase `--wait` if the interface needs time to appear. Errors that happen after the run ends cannot be observed.

Use `reascript` for ordinary Lua ReaScripts, including ReaImGui scripts. For a file returning `function(S)`, use `script` or [test](tests.md). For missing windows or errors, check the [diagnostic fields](diagnostics.md).

---

[All guides](README.md) · [Repository home](../README.md)
