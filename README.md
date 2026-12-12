# reaper-sandbox

**Automated tests for REAPER scripts and JSFX plugins. Each run starts a throwaway REAPER with no screen, locally or on GitHub Actions.**

Most REAPER scripts and JSFX are tested the same way: open REAPER, click around, listen. reaper-sandbox makes that repeatable. It starts a fresh copy of REAPER on a virtual display with Dummy Audio, installs your files where ReaPack would put them, runs your script or plugin, answers any dialogs, takes screenshots, and reports pass or fail.

```console
$ reaper-sandbox jsfx Effects/MyPlugin/my_plugin.jsfx --param 0=6 --shot ui
[jsfx] REAPER pid 4182 on :1

[jsfx] status: done
  PASS JSFX loaded
  PASS JSFX exposes its 12 slider(s)
  PASS JSFX window screenshot captured  -- ok 980x620
  PASS JSFX compiled (every code section ran)

[summary] 4 passed, 0 failed
```

A JSFX with a syntax error in `@sample`, run on real REAPER 7.86 in this repo's CI. REAPER still loads it and lists its slider; the run fails because `@sample` never ran, and the window screenshot shows the error. The GIF is recorded by the [`demo-gif`](.github/workflows/demo-gif.yml) workflow.

![reaper-sandbox catching a broken JSFX on real REAPER](docs/media/broken-jsfx.gif)

It was built to test the [Maker plugins](https://github.com/thareeqroshan/ReaperStuff) (seven JSFX and their companion scripts) and grew into a general tool.

## What it checks

| Command | What happens | Catches |
| --- | --- | --- |
| `reaper-sandbox jsfx FILE` | Loads the JSFX on a track, runs audio, sets parameters, reads them back, optionally screenshots its window | JSFX that don't load, missing sliders, **compile errors** (REAPER still loads a broken JSFX and lists its sliders, and compiles each section on its own, so a copy of it writes a marker from every code section; a missing marker names the section that didn't compile) |
| `reaper-sandbox reascript FILE` | Runs a ReaScript, ReaImGui GUIs included, with optional setup code first | Runtime errors, **errors inside `reaper.defer` loops** that REAPER would otherwise only print to the console |
| `reaper-sandbox test DIR -j 2` | Runs every `t_*.lua` test file, split across parallel REAPER instances | Whatever your tests check |
| `reaper-sandbox script FILE` | Runs your own Lua harness with the helper library | Anything else |

Every run uses a fresh copy of REAPER, so tests can't affect each other or your own REAPER setup.

## Quick start

```bash
pip install git+https://github.com/thareeqroshan/reaper-sandbox
reaper-sandbox setup --apt     # REAPER + js_ReaScriptAPI + ReaImGui, pinned and checksum-verified
reaper-sandbox doctor          # check everything is in place
reaper-sandbox jsfx path/to/plugin.jsfx --shot ui
```

Linux x86_64 only. REAPER runs on Linux natively; your scripts don't need to be Linux-specific.

## On GitHub Actions

```yaml
- uses: actions/checkout@v4
- uses: thareeqroshan/reaper-sandbox@main
  with:
    run: test tests -j 2 --install Effects/MyPlugin:Effects/MyPlugin
```

The action installs the system packages and caches REAPER between runs. Screenshots are uploaded as an artifact, so you can look at your plugin's UI from a pull request.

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

Add `--record run.mp4` (or `.gif`, repeatable) to any command to record REAPER's virtual screen. In a script, `S.caption("text")` burns a caption into the video from that moment, `S.record_start()` trims the startup off, and `S.screen(name)` saves a full-screen PNG. Needs `ffmpeg`.

```bash
reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4
```

![A session built, edited and mixed by examples/demos/session.lua on real REAPER](docs/media/session.gif)

## Writing tests

A test file returns a function that receives `S`, the helper library:

```lua
-- tests/t_gain.lua
return function(S)
  local tr = S.new_track("gain test")
  local fx = reaper.TrackFX_AddByName(tr, "JS:MyPlugin/gain.jsfx", false, -1)
  if not S.check("plugin loads", fx >= 0) then return end

  reaper.TrackFX_SetParam(tr, fx, 0, 6)
  S.sleep(0.3)                       -- REAPER keeps running audio while the test waits
  S.check("gain holds", reaper.TrackFX_GetParam(tr, fx, 0) == 6)
  S.shot("gain_ui", "gain.jsfx")     -- screenshot the window whose title contains "gain.jsfx"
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

## For AI coding agents

reaper-sandbox gives an agent fast, checkable feedback on a DAW plugin: it can make a change, run REAPER, read the pass/fail list and look at the screenshot, without anyone opening REAPER. Add this to your repo's `AGENTS.md` or `CLAUDE.md`:

```markdown
## Testing in REAPER
- Smoke-test a JSFX: `reaper-sandbox jsfx <file> --shot ui`, then open shots/ui.png to check the layout.
- Run a ReaScript: `reaper-sandbox reascript <file> --shot gui`.
- Run the test suite before committing: `reaper-sandbox test tests -j 2 --install <package>:<dest>`.
- A failing check prints its detail; fix the cause and run it again. Don't change a test to make it pass.
```

ReaperStuff works this way: an agent runs the instant checks first, then a headless REAPER run with screenshots, and can send the full suite to GitHub's runners. The fast checks also run on every pull request.

## Testing reaper-sandbox itself

`python -m unittest discover -s tests` runs the unit tests and end-to-end tests against a small fake REAPER written in Lua (`tests/fake_reaper`). CI also runs the examples against real REAPER through the action, including a JSFX with a syntax error that must fail.

## Licensing

reaper-sandbox is MIT-licensed. REAPER is commercial software from Cockos with a free evaluation period; follow its license terms for your use. If you have a license, put `reaper-license.rk` in `~/.cache/reaper-sandbox/` or pass `--license`.

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
