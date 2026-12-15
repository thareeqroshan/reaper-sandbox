# Inspect a project

For a running session use `reaper-sandbox state` for a summary or `reaper-sandbox state --json` for automation. The standalone reader below starts a fresh instance and exports more detail, including sends and individual FX parameters.

Run on a configured installation. Standard output contains JSON. Logs go to stderr.

```sh
python -m reaper_sandbox.state mix.rpp > mix.json
python -m reaper_sandbox.state --setup examples/scripts/make_tracks.lua
```

Combine a project with a synchronous Lua script or a harness returning a function of S.
Only open trusted projects and scripts. The harness itself can write files.
Use repeated `--install SRC:DEST` for dependencies.

Schema 1 includes tracks, master, track FX and their raw and normalized parameters,
items and takes, track sends by destination GUID, markers, regions and tempo changes.
Indices start at zero. Times are seconds and volumes are linear. Master has index -1.
This is an inspection format, excluding nested FX containers, take FX and hardware sends.
It cannot restore a session.

Inside a Lua test, load the reader as shown in [t_state.lua](../examples/tests/t_state.lua)
and call it at each point of interest.

---

[All guides](README.md) · [Repository home](../README.md)
