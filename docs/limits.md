# Limits and licensing

```bash
reaper-sandbox doctor
```

This lists the local tools, REAPER installation, extensions and optional components. Before exporting a real project, check its media and effects as well. A successful installation check cannot tell you whether the mix will sound right.

## Supported workflows

- **Platform.** Native runs require Linux x86_64 and Python 3.10+. Windows and macOS have no native runner in this release. [Docker](docker.md) uses Linux containers.
- **Display.** REAPER still draws windows. Xvfb gives each instance a hidden display. Scripts that depend on manual interaction may stall.
- **Effects.** Use JSFX and REAPER's built-in effects. The runner does not scan VST3, CLAP or LV2 folders. Do not rely on iLok or dongle-protected plugins in this environment. Verify the sound against a known mix.
- **Audio.** Dummy Audio provides no live input. Insert files and render offline. Screen recording with `--record` is available on one-shot runs only. Use PNG screenshots for live sessions.
- **Isolation.** Portable settings protect your normal REAPER configuration. Lua, plugins and extensions run with your account's permissions. Only run trusted code and projects. Files written outside temporary folders can survive cleanup.

## Licensing

The runner uses [Apache-2.0](../LICENSE). See [NOTICE](../NOTICE) for attribution. REAPER is a separate commercial product with a free evaluation. Setup downloads it from Cockos. The Python package and container image do not include it.

Follow [Cockos's REAPER license terms](https://www.reaper.fm/purchase.php). Place your own `reaper-license.rk` in `~/.cache/reaper-sandbox/` or the directory selected by `REAPER_SANDBOX_HOME`. Keep it out of source control, shared caches and public artifacts. Check with Cockos before offering hosted REAPER access to other people.

---

[All guides](README.md) · [Repository home](../README.md)
