# Use REAPER with an AI agent

```bash
reaper-sandbox session start agent --no-use
reaper-sandbox lua -s agent 'local S = ... S.new_track("Rain")'
reaper-sandbox state -s agent --json
reaper-sandbox session stop agent
```

An agent with a terminal can run the same commands as you. The state reply should show a track named Rain. This example discards the project after inspection. For a chat client without a terminal, [configure the local MCP server](editor.md). Its calls use separate temporary projects.

## Copy into client instructions

Add this section to your project's `AGENTS.md` or `CLAUDE.md`.

```markdown
## REAPER

- Use the configured Linux environment. Check readiness with `reaper-sandbox doctor`.
- Choose an unused session name with `reaper-sandbox session list`.
- Start with `reaper-sandbox session start NAME --no-use`. Add `--open song.rpp` to edit a project.
- Run trusted Lua with `reaper-sandbox lua -s NAME --file edit.lua`.
- Verify changes with `reaper-sandbox state -s NAME --json`.
- Exit 5 means Lua failed. Read stderr or the JSON error field. After a timeout, inspect state before retrying.
- Write requested edits to a new path with `reaper-sandbox session save -s NAME copy.rpp`.
- Stop only sessions you started with `reaper-sandbox session stop NAME`.
- Preserve failing reports, screenshots and reference files. Report the first failed check and its detail.
```

## Discover the interface

```sh
python -m reaper_sandbox.capabilities
python -m reaper_sandbox.capabilities --require audio render
reaper-sandbox doctor
```

The first two commands only inspect the local installation. Schema 1 returns
`commands` recursively, argument names, flags, required fields and repeatable
options. An empty flag list means a positional argument. An arity of zero
means a switch. Use command help for mutually exclusive inputs. With
`--require`, exit 0 means the parser knows this command path and exit 1 means
it does not. This says nothing about runtime readiness.

`host` lists cached files and missing tools. A cached extension still needs
an in-REAPER API check. `modules` reports optional Python modules actually
present. If a module is absent, skip that recipe. The optional [editor server](editor.md) runs as a Python module.

## Recipes

| Surface | Entry point | Inspect |
| --- | --- | --- |
| JSFX | `reaper-sandbox jsfx examples/jsfx/tiny_gain.jsfx --param 0=6 --shot gain --json gain.json` | Slider log, section check, shots/gain.png |
| Lua ReaScript | `reaper-sandbox reascript examples/scripts/make_tracks.lua --json tracks.json` | Runtime and deferred errors |
| Tests | `reaper-sandbox test examples/tests -j 2 --install examples/jsfx:Effects/tiny --env EXAMPLES="$PWD/examples" --json tests.json` | Every shard in runs |
| Actions, MIDI and FX | `reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4` | [Lua source](../examples/demos/session.lua), screenshots and captioned video |
| Render | `reaper-sandbox audio render --signal sine --jsfx examples/jsfx/tiny_gain.jsfx --param 0:0=6 --out gain.wav` | Rendered WAV and output metrics |
| Analysis | `reaper-sandbox audio analyze gain.wav` | Numeric levels, clipping and silence |
| Comparison | `reaper-sandbox audio null gain.wav reference.wav --threshold -90` | Check length and channel layout separately. The null test uses overlapping samples. |

For a custom harness return a function of S from a Lua file. Use
`S.check(name, ok, detail)`, `S.wait(fn, timeout)`, `S.sleep(seconds)`,
`S.screen(name)` and `S.shot(name, title)`. See [the helper library](../src/reaper_sandbox/lua/sandbox.lua).
The ReaScript runner loads Lua. Do not send EEL or Python files to it.

## Optional interfaces

Use these only when reported by the inventory.

| Module | Request |
| --- | --- |
| state | `python -m reaper_sandbox.state mix.rpp` |
| theme | `python -m reaper_sandbox.theme Mix.ReaperThemeZip --out current --baseline approved` |
| assertions | `python -m reaper_sandbox.assertions reference gain.wav reference.wav -90` |
| quick | `reaper-sandbox-quick doctor` downloads missing binaries. Get permission first. |

## Read a failed run

1. Check the process exit code. For a batch command, pass `--json FILE` and read that file instead of scraping stdout.
2. Check each run's status before counting checks. Timeouts can leave no checks. Set a finite `--timeout` and inspect the log.
3. Read failed entries under `runs[].result.checks`. If present, include `errors`, `console` and `failure_screenshot`. Avoid publishing logs or screenshots containing private data.
4. If a section never ran, open the window screenshot to see REAPER's compiler message. A listed slider alone does not establish a successful compile.
5. For a missing window, check the title and wait for it in the harness. For a repeatable prompt, see `--answers`. For recording, check ffmpeg. Never silently accept unknown dialogs.

A portable REAPER has separate settings. Scripts and extensions still run as the host user.

---

[All guides](README.md) · [Repository home](../README.md)
