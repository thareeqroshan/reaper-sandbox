# Troubleshooting

```bash
reaper-sandbox --version
reaper-sandbox doctor
reaper-sandbox session list
```

Check the installed version, missing dependencies and running sessions in the same terminal where the command failed.

## Command not found

On Windows try `py -m reaper_sandbox doctor`. On Linux reactivate your environment with `. .venv/bin/activate`. If the command is still missing, follow the [installation steps](install.md). If a subcommand is missing, check `reaper-sandbox --help` against the [CLI reference](cli.md).

## REAPER is not installed

`doctor` prints `MISSING` beside required tools or the REAPER path. On Ubuntu run `reaper-sandbox setup --apt`, then repeat `doctor`. If the system packages are already present, run `reaper-sandbox setup`. Check that you are using the same account and `REAPER_SANDBOX_HOME` as setup. A dash beside FFmpeg or a license file does not prevent the session tour.

If setup stops with `download failed` and exit code 3, the network blocks one of its hosts. The hint names the host. See [Sandboxes with a firewall](agents.md#sandboxes-with-a-firewall).

## No current session

If `session list` shows a running session named `mix`, use `reaper-sandbox session use mix`. If none are running, start one with `reaper-sandbox session start mix`. Check `REAPER_SANDBOX_SESSION` if commands still select an unexpected project. For a session marked `exited`, use `session stop NAME` to remove its stale folder before restarting.

## Lua error or failed check

```bash
reaper-sandbox lua "error('boom')"
```

In a running session this deliberately exits 5. Start with the first source line, such as `lua:1: boom`. With `--json` inspect `error`. A failed `S.check` exits 1 instead. Read the check name and detail. For a one-shot test, see [failure reports](diagnostics.md).

## Timeout or missing window

A live timeout stops waiting. The Lua code may still finish. **Check the project before repeating an edit.** If the session responds, inspect `reaper-sandbox state` and `reaper-sandbox session screenshot screen.png --window screen`. A blocked Lua loop can prevent screenshots too.

For a slow operation, increase `lua --timeout` (normally 60 seconds) or `render --timeout` (600 seconds). For a stuck one-shot run, use `--keep` and inspect the log. Supply known prompt responses with `--answers`. For missing recordings or waveform PNGs, check FFmpeg.

On Windows, `PrintWindow returned a blank image` can mean a plug-in draws with the graphics card. This happened with ReaImGui. Check the main window or inspect state with Lua. To watch a new private session, start it with `--show`.

## Would overwrite

Project rendering exits 2 if an output already exists. Select a new `--out` directory. Pass `--force` only to replace earlier renders. A project save or an `audio render` does not have the same protection.

## Silent or incomplete render

Check the source media paths, track mute and solo flags, [plugin availability](limits.md) and region boundaries. In Docker, make sure the media is inside the mounted folder. [Analyze the WAV](mix.md) and compare its duration with the project. If an issue persists, include the version, command, status and relevant log lines in an [issue](https://github.com/thareeqroshan/reaper-sandbox/issues). Remove private paths and project content first.

---

[All guides](README.md) · [Repository home](../README.md)
