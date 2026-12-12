# REAPER from a coding client

Start with a trusted checkout on Linux x86_64. Use the same Python environment for
all commands. The client needs terminal access. Never infer MCP support from
a package name. Query the installed build first.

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
present. If a module is absent, skip that recipe. If the CLI includes
`mcp`, inspect its help and use the server's own tool list. Otherwise use
the terminal recipes below. Never supply invented server settings.

## Copy into client instructions

```text
Work in the repository root. Read docs/agents.md.
Show the command you intend to run. Use the existing environment.
Ask before installing system packages or fetching plugins.
Run the smallest relevant test. Preserve the exit code, report and screenshots.
For failures, report the first failed check, its detail and the artifact path.
Do not change a test or reference file to make a failure disappear.
```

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
