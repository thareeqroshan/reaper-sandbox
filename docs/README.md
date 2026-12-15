# reaper-sandbox documentation

[Install and try a session](install.md) if this is your first run. Already set up? From the folder containing your project, `reaper-sandbox render song.rpp` writes `song.wav` to the current folder.

## Work with projects

| Task | Guide |
| --- | --- |
| Export a master, individual tracks or regions | [Render a project](render.md) |
| Export a separate set of stems for each song | [Batch render a folder](batch.md) |
| Read loudness, true peak and clipped sample counts | [Check a mix](mix.md) |
| Apply a Lua script and save a copy | [Edit a project](edit.md) |
| Switch projects or inspect the hidden screen | [Sessions, files and dialogs](sessions.md) |
| Export detailed project data | [Inspect a project](state.md) |

## Develop and test

- [Test a JSFX](jsfx.md) and [compare rendered audio](audio.md)
- [Run a ReaScript](reascript.md) and [write a Lua test suite](tests.md)
- [Assert parameters and WAVs](assertions.md) · [Reset between tests](isolation.md) · [Read failure reports](diagnostics.md)
- [Compare themes](themes.md) · [Run the website demo](live-demo.md) · [Reproduce the demo media](media/README.md)

## Automate

- [GitHub Actions](ci.md) · [Docker](docker.md)
- [Terminal agents](agents.md) · [Editor integration with MCP](editor.md)

## Reference and support

- [CLI commands and options](cli.md) · [JSON and exit codes](output.md)
- [Python Session API](python.md) · [Lua helper library](lua.md) · [Environment variables](sessions.md#environment-variables)
- [Troubleshooting](troubleshooting.md) · [Limits and licensing](limits.md) · [Repository home](../README.md)
