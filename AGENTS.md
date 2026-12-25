# AGENTS.md

Notes for AI agents that use reaper-sandbox, or work on this repository.

## What this is

reaper-sandbox runs a private REAPER with Dummy Audio on a hidden Windows desktop or Linux display. Use the same `reaper-sandbox` commands or Python library to run Lua, edit projects and render audio on either system.

## Install

Windows x64 or Linux x86_64, 64-bit Python 3.10+.

Windows (PowerShell or cmd):

```powershell
py -m pip install reaper-sandbox
reaper-sandbox setup
reaper-sandbox doctor
```

Use only the portable copy from `setup`. Never look for, change or stop the user's own REAPER, settings or plug-ins. Keep it hidden unless the user asks to watch (`--show`).

Ubuntu:

```bash
pip install reaper-sandbox
reaper-sandbox setup --apt     # apt packages (uses sudo), then REAPER and three extensions
reaper-sandbox doctor          # every required line should say ok; exit 0 means ready
```

Use `setup` without `--apt` if the system packages are already installed (xvfb, openbox, xdotool, wmctrl, x11-utils, imagemagick).

### Network

`setup` downloads at run time. REAPER is never bundled, because its license doesn't allow it.

| Host | What |
| --- | --- |
| `www.reaper.fm` | REAPER itself (pinned build, SHA-256 checked) |
| `github.com`, `raw.githubusercontent.com` | SWS, js_ReaScriptAPI and ReaImGui extensions |
| `pypi.org`, `files.pythonhosted.org` | the Python package |
| your apt mirror | system packages, with `--apt` |

Many agent sandboxes block `www.reaper.fm` by default. If `setup` can't reach it, don't look for REAPER anywhere else. Unofficial mirrors and copies aren't allowed. Tell the person who runs the sandbox to do one of these:

- **Allow `www.reaper.fm`** in the sandbox's network or firewall settings. For GitHub Copilot's cloud agent, that's the [agent firewall allowlist](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/coding-agent/customize-the-agent-firewall).
- **Run `setup` before the firewall starts**, in the sandbox's setup step. For Copilot, copy [`examples/agent-sandboxes/copilot-setup-steps.yml`](examples/agent-sandboxes/copilot-setup-steps.yml) to `.github/workflows/copilot-setup-steps.yml` ([GitHub's docs](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/coding-agent/customize-the-agent-environment)). [`examples/agent-sandboxes/`](examples/agent-sandboxes) also has a dev container and a plain setup script.

REAPER and the extensions are cached in `~/.cache/reaper-sandbox` (or `$REAPER_SANDBOX_HOME`), so `setup` downloads only once per machine.

## Core commands

```bash
reaper-sandbox session start NAME --no-use [--open song.rpp]   # start a REAPER that stays open
reaper-sandbox lua -s NAME "reaper.CountTracks(0)"             # run Lua; a bare expression is returned
reaper-sandbox lua -s NAME --file edit.lua                      # run a Lua file
reaper-sandbox state -s NAME                                    # tracks, FX, tempo, items
reaper-sandbox session screenshot -s NAME shot.png              # see the window
reaper-sandbox session save -s NAME copy.rpp                    # save the project to a new path
reaper-sandbox session stop NAME                                # close it

reaper-sandbox render song.rpp --out mix/                       # one-shot render (also --stems, --regions)
reaper-sandbox test tests/ -j auto                              # run Lua test files (t_*.lua)
reaper-sandbox jsfx gain.jsfx --shot gain                      # check a JSFX and capture its window
reaper-sandbox reascript edit.lua                             # run a Lua ReaScript
reaper-sandbox audio analyze mix/song.wav                       # loudness, peaks, clipping as JSON
```

- Pick a session name nobody else uses (`reaper-sandbox session list`), pass `-s NAME` every time, and stop only the sessions you started.
- In PowerShell or cmd, quote paths with spaces. For longer Lua use `--file`. On Windows a GPU-drawn window such as ReaImGui can capture as black; inspect the result.
- Codex's [Windows MXC sandbox](https://developers.openai.com/codex/windows/#mxc-compatibility) stops child processes when a command ends. Use one-shot commands or run the whole session in a single Python process there.
- Lua run through `lua` gets the helper library as `...` (`local S = ...`). The full ReaScript API is available as `reaper`.
- Every command has `--help`. Use `reaper-sandbox completion bash|zsh|fish` for shell completion.

## JSON and exit codes

Add `--json` to `session`, `lua`, `state` and `render` to get one versioned object on stdout (`"schema": "reaper-sandbox/KIND/v1"`). `test`, `jsfx`, `reascript`, `script` and `audio render` take `--json FILE`. Logs go to stderr.

| Exit | Meaning |
| --- | --- |
| 0 | success |
| 1 | a check failed, or a render didn't produce its output |
| 2 | bad arguments, missing input, or an output file already exists (use `--force`) |
| 3 | environment or session problem: REAPER missing or exited; run `doctor` |
| 4 | timed out waiting for REAPER |
| 5 | the Lua code raised an error (see stderr, or `error` in the JSON) |
| 130 | interrupted |

Check the exit code before parsing stdout. After a timeout, look at `state` before retrying.

`test` writes `test-results/`: a `summary.md`, and for each failed test the project as it was, a screenshot, the log and a command to rerun it. Use `--lf` to rerun only failures and `-x` to stop at the first one.

## More

[CLI reference](docs/cli.md) · [JSON and exit codes](docs/output.md) · [Lua helpers](docs/lua.md) · [Tests](docs/tests.md) · [Python API](docs/python.md) · [Agent guide](docs/agents.md) · [MCP server](docs/editor.md) · [Troubleshooting](docs/troubleshooting.md)

## Working on this repository

- Unit tests: `python -m pip install -e .`, then `python -m unittest discover -s tests`. On Linux, install `lua5.4` and the system packages above for `tests/fake_reaper`. CI also runs real REAPER on Linux and Windows. Test `--show` only on an isolated hosted Windows runner.
- Keep the `--json` schemas and exit codes stable: agents and CI depend on them.
- `docs/media/` is recorded on real REAPER by the manual `demo-media` workflow. Never hand-edit or fake those files.
- Never commit REAPER binaries or a `reaper-license.rk`.
