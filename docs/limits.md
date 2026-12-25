# Limits and licensing

```bash
reaper-sandbox doctor
```

This lists the local tools, REAPER installation, extensions and optional components. Before exporting a real project, check its media and effects as well. A successful installation check cannot tell you whether the mix will sound right.

## Supported workflows

- **Platform.** Use Windows x64 or Linux x86_64 with 64-bit Python 3.10+. [Docker](docker.md) uses Linux containers.
- **Display.** REAPER draws on a separate Windows desktop or a Linux Xvfb display. On Windows, `--show` opens the same private copy on your desktop. Scripts that need clicks may stall.
- **Windows captures.** Screenshots and recordings include only that REAPER's windows. Graphics-card rendering can be black. In a hidden ReaImGui test the whole client area was black, even though the script was drawing. Use `state`, Lua or an audio check instead. FFmpeg is optional for recordings, contact sheets and theme comparisons.
- **Codex on Windows.** The [MXC sandbox](https://developers.openai.com/codex/windows/#mxc-compatibility) ends background processes when a command exits. A live session may close after `session start`. Use a one-shot command or [one Python script](python.md) that starts, uses and stops REAPER.
- **Effects.** Use JSFX and REAPER's built-in effects. The runner does not scan VST3, CLAP or LV2 folders. Do not rely on iLok or dongle-protected plugins in this environment. Verify the sound against a known mix.
- **Audio.** Dummy Audio provides no live input. Insert files and render offline. Screen recording with `--record` is available on one-shot runs only. Use PNG screenshots for live sessions.
- **Isolation.** Portable settings protect your normal REAPER configuration. Lua, plugins and extensions run with your account's permissions. Only run trusted code and projects. Files written outside temporary folders can survive cleanup.

## Licensing

The runner uses [Apache-2.0](../LICENSE). See [NOTICE](../NOTICE) for attribution. REAPER is a separate commercial product with a free evaluation. Setup downloads it from Cockos. The Python package and container image do not include it.

Follow [Cockos's REAPER license terms](https://www.reaper.fm/purchase.php). Place your own `reaper-license.rk` in `~/.cache/reaper-sandbox/` or the directory selected by `REAPER_SANDBOX_HOME`. Keep it out of source control, shared caches and public artifacts. Check with Cockos before offering hosted REAPER access to other people.

---

[All guides](README.md) · [Repository home](../README.md)
