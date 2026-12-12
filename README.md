# reaper-sandbox

**Automate REAPER from your editor, terminal or CI.**

[First run](#quick-start) · [GitHub Actions](#on-github-actions) · [Editor setup](#for-ai-coding-agents) · [Lua tests](#writing-tests) · [How it works](#how-it-works)

![A script builds a session, writes MIDI, sweeps ReaEQ and plays the mix in REAPER](docs/media/session.gif)

[Watch the MP4](docs/media/session.mp4) · [Read the Lua demo](examples/demos/session.lua) · [CI recording](https://github.com/thareeqroshan/reaper-sandbox/actions/runs/48920412054)

## Quick start

On **Linux x86_64** with Git and Python 3.12 including venv, paste this into a terminal. The setup step uses sudo for system packages on Ubuntu and verifies the downloaded REAPER build and extensions.

```bash
git clone https://github.com/thareeqroshan/reaper-sandbox.git &&
cd reaper-sandbox &&
python3 -m venv .venv &&
. .venv/bin/activate &&
python -m pip install . &&
reaper-sandbox setup --apt &&
reaper-sandbox doctor &&
reaper-sandbox script examples/demos/session.lua --screen 1280x720x24
```

Open `shots/demo_session.png` to see the six-track mix. Try the [track creation script](examples/scripts/make_tracks.lua) and the [example tests](examples/tests) in the same shell.

```bash
reaper-sandbox reascript examples/scripts/make_tracks.lua
reaper-sandbox test examples/tests -j 2 --install examples/jsfx:Effects/tiny --env EXAMPLES="$PWD/examples"
```

## Audio: render, measure, compare

Render audio through a JSFX or any REAPER FX in a headless REAPER, offline, and get the result as numbers, so a test or an agent can check what a plugin does to sound.

```bash
reaper-sandbox audio signal sine sine.wav --level -12             # sine, sweep, impulse, noise, pink, silence
reaper-sandbox audio render --input sine.wav --jsfx my_fx.jsfx --param 0:0=6 \
    --out out.wav --spectrogram out.png                             # JSON: input and output analysis
reaper-sandbox audio render --input in.wav --jsfx my_fx.jsfx --out new.wav --reference golden.wav   # null test
reaper-sandbox audio analyze out.wav                                # integrated LUFS, peak, true peak, RMS,
                                                                    # clipping, silence, DC offset, dominant frequency
reaper-sandbox audio null a.wav b.wav --threshold -90               # exit 1 if the residual is above -90 dBFS
```

`audio render` exits non-zero when a check fails or the null test doesn't pass. In Lua, `S.render("/abs/path/out.wav", {tail_ms = 500})` renders the current project's master mix. Pictures need `ffmpeg`.

## Recording a run

With ffmpeg installed, replay the film above from the repository root.

```bash
reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4
```

Add `--record run.mp4` or `--record run.gif` to a run. Repeat the flag for both formats. In Lua, `S.record_start()` trims startup, `S.caption("text")` adds a caption and `S.screen(name)` saves the full display.

| MIDI editor | ReaEQ | Mixer |
| --- | --- | --- |
| [![Keys and velocities](docs/media/demo_midi_editor.png)](docs/media/demo_midi_editor.png) | [![Filter sweep on the pad](docs/media/demo_reaeq.png)](docs/media/demo_reaeq.png) | [![Arrangement and mixer](docs/media/demo_session.png)](docs/media/demo_session.png) |

## What it checks

| Task | Command | Evidence |
| --- | --- | --- |
| Test a JSFX | `reaper-sandbox jsfx FILE --shot ui` | Slider values, section execution and a window screenshot |
| Run a Lua ReaScript | `reaper-sandbox reascript FILE` | Runtime errors, including errors inside deferred loops |
| Drive a project | `reaper-sandbox script FILE` | Your Lua harness can call REAPER functions, wait for the UI and record checks |
| Run a suite | `reaper-sandbox test DIR -j 2` | Checks from `t_*.lua` files split across parallel REAPER instances |

### A plugin can load and still be broken

![The CI run detects a missing sample section](docs/media/broken-jsfx.gif)

The [broken fixture](tests/fixtures/broken_compile.jsfx) loads and exposes a slider. REAPER compiles each section independently. The runner instruments a copy so a missing execution marker identifies the failing section. [See the real REAPER job](https://github.com/thareeqroshan/reaper-sandbox/actions/runs/48914344744/job/150437425507).

```bash
# Expected to fail with "never ran: @sample"
reaper-sandbox jsfx tests/fixtures/broken_compile.jsfx --shot broken
```

## On GitHub Actions

Add this job to a workflow in a repository containing your plugin. Replace the file path with yours. The action installs dependencies, caches REAPER and uploads screenshots as `reaper-sandbox-shots`.

```yaml
jobs:
  check-plugin:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
      - uses: thareeqroshan/reaper-sandbox@main
        with:
          run: jsfx Effects/MyPlugin/my_plugin.jsfx --shot ui
```

[See the complete workflow for this repository](.github/workflows/ci.yml) · [Action inputs](action.yml)

## For AI coding agents

**[MCP preview](https://github.com/thareeqroshan/reaper-sandbox/pull/16)** · [Connect an editor](https://github.com/thareeqroshan/reaper-sandbox/blob/0768bc47c9940a39981da93e19b7926856abc610/docs/editor.md)

With the preview server connected, paste this into a new chat.

> Use build_session. Show me the mixer screenshot and tell me which checks passed.

For a custom task, ask for Lua. Review it before approving a run. Each call starts a fresh REAPER project, but scripts can access your files.

> Use run_lua to create tracks named Rain, Wind and Thunder. Pan Wind left, check the track count and show me the arrangement. Wait for my approval before running the Lua.

If your editor has terminal access, you can also use the [Quick start](#quick-start) checkout directly.

```text
From the reaper-sandbox repository root, run
.venv/bin/reaper-sandbox script examples/demos/session.lua --screen 1280x720x24
Report the actual checks and exit code. Show shots/demo_session.png if available.
```

For repeated work, add these instructions to your project's `AGENTS.md` or `CLAUDE.md` after installing the CLI in its environment.

```markdown
## Testing in REAPER
- Smoke-test a JSFX: `reaper-sandbox jsfx <file> --shot ui`, then open shots/ui.png to check the layout.
- Run a ReaScript: `reaper-sandbox reascript <file> --shot gui`.
- Run the test suite before committing: `reaper-sandbox test tests -j 2 --install <package>:<dest>`.
- A failing check prints its detail; fix the cause and run it again. Don't change a test to make it pass.
```

## Writing tests

A test file returns a function that receives `S`, the helper library:

```lua
-- Example test: each test file returns function(S). See the README for everything on S.
return function(S)
  local tr = S.new_track("gain test")
  local fx = reaper.TrackFX_AddByName(tr, "JS:tiny/tiny_gain.jsfx", false, -1)
  if not S.check("Tiny Gain loads", fx >= 0) then return end
  reaper.TrackFX_SetParam(tr, fx, 0, 6)
  S.sleep(0.3)  -- let audio run
  S.check("gain parameter holds its value", math.abs(reaper.TrackFX_GetParam(tr, fx, 0) - 6) < 1e-6)
  local _, name = reaper.TrackFX_GetParamName(tr, fx, 0)
  S.check("first parameter is Gain", name:find("Gain") ~= nil, name)
end
```

| `S.` | |
| --- | --- |
| `check(name, ok, detail)` | Record a check. Returns `ok`, so you can stop early. |
| `sleep(s)` / `wait(fn, timeout)` | Wait while REAPER keeps running (audio, defer loops, GUIs) |
| `shot(name, title)` | Screenshot the newest window, or one whose title contains `title` |
| `new_track(name)` / `clear()` | Make a track / empty the project (done between test files) |
| `log(...)` | Add to the run log |
| `env(name)` | Read a variable passed with `--env NAME=value` |

Install what your tests need with `--install SRC[:DEST]`, where DEST is relative to REAPER's resource folder. Without a DEST, a folder goes to `Effects/<name>` (its `.lua` files also go to `Scripts/<name>`), a `.jsfx` file to `Effects/Sandbox`, and a `.lua` file to `Scripts/Sandbox`. `.jsfx-inc` imports next to a JSFX are copied with it.

**Dialogs.** A headless run has no one to click OK. Known-safe prompts are accepted. Dialogs you list in a file passed with `--answers` (one per line: `title<TAB>text to type`, or `title<TAB>button:cancel`) get your answer. Anything else gets Escape after 8 seconds, so a forgotten `ShowMessageBox` can't hang CI.

## How it works

Each run uses its own portable REAPER and virtual display. Scripts still run with the host user’s permissions. Run trusted code only.

```mermaid
flowchart LR
  A[reaper-sandbox CLI] -->|copies| B[fresh portable REAPER<br/>+ your files + extensions]
  A -->|starts| C[Xvfb + openbox<br/>virtual display]
  B -->|__startup.lua| D[generated harness<br/>+ helper library S]
  D -->|result.json| A
  D -->|screenshot request| A
  A -->|import -window| E[shots/*.png]
  A -->|answers dialogs| B
```

1. **Isolation:** a portable REAPER is copied into a temp folder, with a `reaper.ini` set for Dummy Audio that keeps running when the window isn't focused, and no update check or plugin scan.
2. **Display:** each instance gets its own Xvfb display, so several run in parallel without sharing windows.
3. **Harness:** the command generates a `__startup.lua` that REAPER runs on launch. Tests run inside `reaper.defer` as coroutines, so `S.sleep` lets REAPER keep processing audio and GUIs.
4. **Back channel:** the Lua side writes `result.json` and screenshot requests to files; the Python side watches for them, takes the screenshots with ImageMagick, and answers dialogs with xdotool.
5. **Reproducible:** `setup` downloads a pinned REAPER build and extensions and verifies their SHA-256 checksums, so every machine and CI run tests against the same binaries.

## Testing reaper-sandbox itself

`python -m unittest discover -s tests` runs the unit tests and end-to-end tests against a small fake REAPER written in Lua (`tests/fake_reaper`). CI also runs the examples against real REAPER through the action, including a JSFX with a syntax error that must fail.

## Licensing

reaper-sandbox is MIT-licensed. REAPER is commercial software from Cockos with a free evaluation period; follow its license terms for your use. If you have a license, put `reaper-license.rk` in `~/.cache/reaper-sandbox/` or pass `--license`.

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
