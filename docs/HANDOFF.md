# Docs handoff: reaper-sandbox

This is a brief for whoever writes the user docs, whether a person or a coding agent. It describes the tool as it is
on `main` today. Every example below was run, and the outputs marked "real REAPER" come from the CI job
on GitHub's Ubuntu 24.04 runners with REAPER 7.86. Writing the docs themselves is the next step. This file is only
source material, and can be deleted once the docs exist.

## 1. What it is, and who it is for

reaper-sandbox runs [REAPER](https://www.reaper.fm) (the digital audio workstation) **headless**: on a hidden screen,
with nobody clicking anything. You control it from a terminal, a script, CI, Python, or an AI agent.

- **Musicians, sound designers, producers** who are not programmers: render stems for every project in a folder,
  batch-convert, check a mix for clipping, all from copy-paste commands.
- **ReaScript, JSFX and plugin developers:** run scripts and test suites against a real REAPER in CI.
- **Pipeline and studio engineers:** run REAPER jobs on servers and in containers.
- **AI agents:** an agent with a terminal uses the same commands a person types.

The promise: if REAPER can do it from a script, you can do it from here, without opening REAPER.

## 2. Architecture in a few lines

- One Python library (`reaper_sandbox`), with a thin command-line tool (`reaper-sandbox`) on top of it. There is no other service.
- **Hidden screen:** on Linux each REAPER gets its own virtual display (Xvfb) and a fresh portable copy of REAPER
  with Dummy Audio, so several can run at once and nothing appears on your screen.
- **Sessions without a daemon:** `session start` launches REAPER and leaves it running. A small Lua loop inside
  REAPER picks up each command file dropped into the session's folder and writes the answer back. Every later
  command (from any terminal or script) talks to that same REAPER. REAPER itself is the only long-running process.
- **One-shot commands** (`render FILE`, `jsfx`, `reascript`, `test`, `audio render`) start a throwaway REAPER, do the job, and close it.
- **Dialogs** that would block a headless REAPER are prevented by settings or answered automatically, and logged.
- **Pinned builds:** `setup` downloads a specific REAPER build and extensions (SWS, js_ReaScriptAPI, ReaImGui) and
  verifies their SHA-256 checksums. REAPER is never bundled in the package or image.

## 3. Install and setup

Linux x86_64 and Python 3.10 or newer. Windows and macOS are planned but not available yet.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install reaper-sandbox
reaper-sandbox setup --apt     # installs Xvfb etc. with sudo, then downloads and verifies REAPER
reaper-sandbox doctor          # lists what is installed and what is missing
```

- REAPER's licence: REAPER is commercial software with a free evaluation. A user's own `reaper-license.rk` goes in
  `~/.cache/reaper-sandbox/`.
- Where things live: the REAPER download is in `~/.cache/reaper-sandbox/` (`REAPER_SANDBOX_HOME`). Live sessions are in
  `~/.local/state/reaper-sandbox/sessions/` (`REAPER_SANDBOX_SESSIONS`).

## 4. Commands

`reaper-sandbox --help` lists everything. Every new command's `--help` starts with examples.

### Live sessions: `session`, `lua`, `state`

| Command | What it does |
| --- | --- |
| `session start [NAME] [--open FILE.rpp \| --template FILE.rpp] [--install SRC[:DEST]] [--env K=V] [--no-use]` | Start REAPER and keep it running. Becomes the *current session* unless `--no-use`. Default name `default`. |
| `session stop [NAME] [--all]` | Close REAPER and delete the session. |
| `session list` | Show sessions; `*` marks the current one. |
| `session use NAME` | Make another session current. |
| `session save [FILE.rpp]` | Save the project, or a copy to FILE. |
| `session open FILE.rpp [--template]` | Open a project (unsaved changes are discarded). |
| `session screenshot FILE.png [--window main\|screen\|newest\|TITLE]` | Picture of what REAPER shows. |
| `lua 'CODE'` / `lua --file F.lua` / `lua -` | Run ReaScript Lua in the session; a bare expression prints its value. |
| `state` | Readable summary of the project (tracks, volume, pan, FX, tempo, items). |

Pick a session with `--session/-s NAME` or the `REAPER_SANDBOX_SESSION` environment variable.

Real REAPER transcript:

```text
$ reaper-sandbox session start
Starting REAPER for session 'default'...
Session 'default' is running REAPER 7.86/linux-x86_64 (1.6 s) and is now the current session.
Next: reaper-sandbox lua 'reaper.CountTracks(0)'   |   reaper-sandbox session stop
default

$ reaper-sandbox lua 'reaper.CountTracks(0)'
0

$ reaper-sandbox lua 'reaper.InsertTrackAtIndex(0, true) reaper.GetSetMediaTrackInfo_String(reaper.GetTrack(0, 0), "P_NAME", "Drums", true)'

$ reaper-sandbox lua --json 'return {tracks = reaper.CountTracks(0)}'
{
  "schema": "reaper-sandbox/lua/v1",
  "session": "default",
  "seconds": 3.039300009e-05,
  "result": { "tracks": 1 },
  "log": [],
  "checks": [],
  "ok": true
}

$ reaper-sandbox state
Project  (unsaved)
Tempo    120 BPM   stopped   cursor 0.00 s   length 0.00 s
Tracks   1   items 0
    1. Drums                      +0.0 dB  pan +0.00  items 0

$ reaper-sandbox lua "error('boom')"            # exit code 5
error: Lua error in REAPER
lua:1: boom
stack traceback:
	[C]: in function 'error'
	lua:1: in main chunk

$ reaper-sandbox session save session-out/cli.rpp
/home/runner/work/reaper-sandbox/reaper-sandbox/session-out/cli.rpp

$ reaper-sandbox session list
  NAME     STATUS    REAPER                  STARTED
* default  running   7.86/linux-x86_64       2s ago

$ reaper-sandbox session stop
Stopped session 'default'.

$ reaper-sandbox lua 1                          # exit code 3
error: no current session
  hint: start one with: reaper-sandbox session start
```

Inside `lua`, the helper library `S` arrives as `...`: `local S = ... S.check("has drums", reaper.CountTracks(0) > 0)`.
A failed check makes the command exit 1. Return `function(S) ... end` to use waiting helpers (`S.sleep(1)`, `S.wait(fn)`).

Measured on real REAPER: a session starts in 1.6 to 2.0 s, one command round trip takes about 31 ms, and `--help` takes about 70 ms.

### Rendering: `render`

```bash
reaper-sandbox render song.rpp                                    # ./song.wav (master mix, 24-bit WAV)
reaper-sandbox render song.rpp --stems --format flac --out stems/ # one file per track
reaper-sandbox render song.rpp --regions --out regions/           # one file per region
reaper-sandbox render --out mix/                                  # the current session's open project
```

Options: `--format wav|flac|mp3|ogg`, `--srate HZ`, `--tail MS`, `--pattern` (REAPER wildcards such as `$project`,
`$track`, `$region`), `--force` to replace existing files (without it the command refuses and exits 2), `--json`.

Real REAPER, a two-track project with one region:

```text
$ reaper-sandbox render render-test/song.rpp --out render-test/mix
Rendering render-test/song.rpp ...
Rendered 1 file(s) in 3.4 s.
render-test/mix/song.wav

$ reaper-sandbox render render-test/song.rpp --regions --out render-test/regions
Rendering render-test/song.rpp ...
Rendered 1 file(s) in 2.3 s.
render-test/regions/Verse.wav

$ reaper-sandbox render render-test/song.rpp --out render-test/mix
Rendering render-test/song.rpp ...
error: would overwrite render-test/mix/song.wav
  hint: add --force to replace them, or pick another --out
```

(`--stems --format flac` on the same project gives `Drums.flac` and `Bass.flac`, confirmed on real REAPER.)

A loop for a folder of projects (the kind of copy-paste recipe non-coders need):

```bash
for p in projects/*.rpp; do
  reaper-sandbox render "$p" --stems --format flac --out "stems/$(basename "$p" .rpp)/"
done
```

### One-shot tools

| Command | What it does |
| --- | --- |
| `reascript FILE.lua [--shot NAME]` | Run a ReaScript in a fresh REAPER, catch errors (also in deferred loops), screenshot. |
| `jsfx FILE.jsfx [--param 0=6] [--shot NAME]` | Load a JSFX, run audio, prove every code section compiled, screenshot it. |
| `script FILE.lua` | Run your own Lua harness (`return function(S) ... end`). |
| `test DIR -j N [-k FILTER] [--isolate]` | Run `t_*.lua` / `test_*.lua` test files across N parallel REAPERs. |
| `audio signal KIND OUT.wav` | Write a test signal: sine, sweep, impulse, noise, pink, silence. |
| `audio render --input IN.wav --jsfx FX.jsfx --out OUT.wav [--reference GOLDEN.wav]` | Process audio through FX offline; prints analysis; optional null test. |
| `audio analyze FILE.wav` | Loudness (LUFS), peak, true peak, RMS, clipping, silence, DC offset, dominant frequency, as JSON. |
| `audio null A.wav B.wav` | Null test; exit 1 if the difference is above the threshold. |
| `setup`, `doctor` | Install and check. |

Real REAPER `audio analyze` of the rendered mix above (two -12 dBFS sines summed):

```json
{
  "file": "render-test/mix/song.wav",
  "sample_rate": 44100, "channels": 2, "duration_s": 2.0,
  "integrated_lufs": -5.97, "peak_dbfs": -5.98, "true_peak_dbtp": -5.98, "rms_dbfs": -8.99,
  "crest_db": 3.01, "clipped_samples": 0, "dc_offset": [0.0, 0.0], "silent": false,
  "sound_start_s": 0.0, "sound_end_s": 2.0, "dominant_hz": 1000.0
}
```

### Exit codes (every command)

| Code | Meaning |
| --- | --- |
| 0 | ok |
| 1 | checks failed |
| 2 | usage error: bad arguments, missing file, would overwrite |
| 3 | environment: REAPER not installed, no such session, REAPER exited |
| 4 | timeout |
| 5 | Lua error inside REAPER |
| 130 | interrupted (Ctrl-C) |

`--json` output always has a `schema` field such as `reaper-sandbox/lua/v1`. Data goes to stdout, and messages and hints go to stderr.

The one-shot commands (`jsfx`, `reascript`, `script`, `test`, `audio render`) follow the same table. A timeout is 4,
REAPER exiting is 3, a Lua error in the script under test is 5 and a failed check is 1. A run with no checks at
all is also 1. In `test`, a test that raises counts as a failed test (1), as in pytest. `doctor` exits 3 when
something is missing.

`--json` on a one-shot command prints `reaper-sandbox/run/v1` on stdout (`command`, `ok`, `exit_code`, `passed`,
`failed`, `runs`, `seconds`), and the readable report moves to stderr. `--json out.json` still writes the same JSON to
a file, as in 0.1. The `audio` commands always print JSON (`reaper-sandbox/audio-analyze/v1` and so on).

### What REAPER sees, and how it stops

- REAPER inherits only `PATH`, the locale (`LANG`, `LC_*`), `TZ`, `TMPDIR` and the user name from your shell.
  Tokens, keys and the like stay out. Pass anything else with `--env KEY=VALUE`, or `--env KEY` to pass your shell's
  value. (Since 0.2. Before that REAPER saw the whole environment.)
- Each run's `reaper.ini` turns off the update check and plug-in scans. REAPER has no setting that stops the
  missing-media prompt or the "Project Load Warning" for missing plug-ins, so both are dismissed the moment they
  appear (media stays offline, the plug-in is left out) and printed as `warning:` lines. A project with both
  problems opens in about 3 seconds. Any other dialog is answered after 8 seconds as a fallback, also with a
  `warning:` line.
- When a run ends, REAPER is asked to quit and closes on its own. If it does not, it is stopped after 3 seconds.
  Ctrl-C, a cancelled CI job (SIGTERM) or a closed terminal also stop REAPER and delete its temp folder. Press
  Ctrl-C twice to stop it without waiting.

## 5. Python library

```python
from reaper_sandbox import Session, LuaError

with Session.start(open="song.rpp") as s:            # REAPER stops when the block ends
    s.lua("reaper.InsertTrackAtIndex(0, true)")       # full reply: ok, result, error, log, checks, seconds
    print(s.eval("reaper.CountTracks(0)"))            # just the result; raises LuaError if the Lua fails
    print(s.state()["tracks"])
    s.render("stems/", stems=True, format="flac")     # returns the list of files written
    s.screenshot("main.png")
    s.save("song_mixed.rpp")

s = Session.start(name="mix", current=True)          # keeps running after Python exits
s = Session.attach()                                 # the current session (e.g. one started in a terminal)
s = Session.attach("mix")
Session.list()                                       # [{"name", "running", "current", "version", ...}]
s.action(40001)                                      # any REAPER action by id, or "_SWS_..." named command
s.install("MyFX/", "Effects/MyFX")                   # copy files into REAPER's resource folder
s.stop()
```

Errors: `SessionError` (base), `SessionNotFound`, `SessionTimeout`, `LuaError` (`.traceback` holds REAPER's traceback).

## 6. Common tasks to document

1. **Render stems or a mix** of one project, and of a whole folder (loop above).
2. **Edit a project with a script:** `session start --open`, `lua --file`, `session save`, `session stop`.
3. **Check a mix:** `render`, then `audio analyze`, and look at `clipped_samples`, `integrated_lufs` and `true_peak_dbtp`.
4. **Use it from an AI agent:** paste this into the project's `AGENTS.md` or `CLAUDE.md`:
   ```markdown
   ## REAPER
   - Start REAPER with `reaper-sandbox session start`, stop it with `reaper-sandbox session stop`.
   - Run ReaScript with `reaper-sandbox lua '<code>'` or `reaper-sandbox lua --file <file>`; inspect with `reaper-sandbox state --json`.
   - Exit code 5 means the Lua failed; the traceback is on stderr.
   ```
   Chat apps without a terminal can use the small MCP server (`docs/editor.md`).
5. **Use it in CI (GitHub Actions):**
   ```yaml
   - uses: actions/checkout@v4
   - uses: thareeqroshan/reaper-sandbox@v0
     with:
       run: render song.rpp --stems --out stems/
   ```
   The `run` input is split like a command line but never passed to a shell, so `$VAR` and `$(...)` stay literal.
   After the action has run once, later steps can call `reaper-sandbox` directly. `.github/workflows/ci.yml` is a full working example.
6. **Docker:**
   `docker run --rm -v reaper-cache:/home/runner/.cache -v "$PWD/examples:/work/examples:ro" ghcr.io/thareeqroshan/reaper-sandbox script examples/extensions.lua`.
   The image downloads REAPER on first run, and never contains it.
7. **Test a JSFX or ReaScript** (developers): `jsfx`, `reascript`, `test` (see section 4).

## 7. Known limits (be upfront about these)

- **Linux x86_64 only** today. Windows and macOS are planned as small per-OS modules.
- REAPER has no true headless mode. It draws windows to a hidden display, which is why Xvfb is needed.
- **Plugins:** JSFX and REAPER's own plugins work. VST3, CLAP and LV2 folders are not scanned yet. iLok and
  dongle-protected plugins cannot work on Linux or in containers.
- No live audio input. Recording is replaced by inserting files and rendering offline.
- Screen recording (`--record`) exists only for one-shot runs, not for live sessions.
- Lua runs with the user's own permissions. Only run trusted code.
- Offering REAPER as a hosted service for other people should be checked with Cockos first. Users bring their own REAPER licence.

## 8. Suggested docs outline and tone

**Tone:** plain language, short sentences, no jargon without a one-line explanation ("a *session* is one hidden
REAPER that stays open"). Lead every page with a copy-paste command and what you will see. Assume the reader knows
REAPER but not programming. Explain terminals and Python only where a step needs them.

1. **Home:** one-sentence pitch, the session GIF, a three-command taste.
2. **Get started:** install, `doctor`, the five-minute tour (start, lua, state, screenshot, save, stop).
3. **Guides** (task pages, each a single recipe):
   render a mix · render stems for many projects · edit a project with a script · check loudness and clipping ·
   use with an AI agent · use in GitHub Actions · use in Docker · test a JSFX · test a ReaScript.
4. **Concepts:** sessions and the current session; headless and dialogs; where files live; exit codes and JSON.
5. **Reference:** every command with its options (from `--help`), the Python API, the `S` helper library, environment variables.
6. **Troubleshooting:** `doctor` output, "no current session", "REAPER is not installed", Lua tracebacks, timeouts.
7. **Limits and licensing.**

The existing pages in `docs/` (agents, assertions, diagnostics, editor, install, isolation, live-demo, state, themes,
brief) predate this work. Review them and fold in what is still accurate. `docs/brief.md` is an old internal brief.

## 9. Pictures and raw material

In the repository:

- `docs/media/session.gif` and `session.mp4`: a scripted session builds tracks, writes MIDI, sweeps ReaEQ and plays the mix (captioned).
- `docs/media/broken-jsfx.gif` and `broken-jsfx.png`: CI catching a JSFX whose code doesn't compile.
- `docs/media/demo_session.png`, `demo_midi_editor.png`, `demo_reaeq.png`: stills from the session demo.
- `docs/media/README.md`: how each one was made.

From CI runs on real REAPER (open the run, then the "Artifacts" box, artifact `shots-broken`; kept for 90 days):

- `session-main.png` (a Python session's main window): https://github.com/thareeqroshan/reaper-sandbox/actions/runs/49422846761
- `session-cli.png` (the main window after the terminal tour): https://github.com/thareeqroshan/reaper-sandbox/actions/runs/49424736276

To regenerate the demo media, run the `demo-media` workflow by hand from the Actions tab.
For terminal recordings of the tour, record the transcript in section 4 with a tool such as asciinema or vhs on a machine with REAPER set up.

## 10. Changes since the docs were written (for the docs pass)

The pages in `docs/` were written against 0.1. These changes landed after them:

- **0.2: host environment** (`docs/cli.md` shared options, `docs/sessions.md` environment variables):
  REAPER no longer sees your whole environment, only `PATH`, locale, `TZ`, `TMPDIR` and the user name. `--env KEY`
  (no value) passes your shell's value. Scripts that read e.g. `GITHUB_WORKSPACE` need `--env GITHUB_WORKSPACE`.
- **0.2: clean stop and dialogs** (`docs/limits.md`, `docs/troubleshooting.md`): see "What REAPER sees, and how it
  stops" above. Missing media and missing plug-ins print `warning: dialog ... dismissed` lines instead of an 8 s wait.
- **0.2: test runner** (`docs/tests.md`, `docs/cli.md` test options, `docs/diagnostics.md`): one line per test
  file (`PASS`, `FAIL`, `ERROR`, `SKIP`, `XFAIL`, `XPASS`) with only the failing checks shown (`-v` shows all), and a
  pytest-style summary (`4 tests: 1 passed, 1 failed, 1 skipped, 1 xfailed in 3.2 s`). New options: `-x`
  (stop at the first failure), `--lf` (only what failed last time, remembered in `.reaper-sandbox/`), `-j auto`,
  `--junit FILE.xml`, `--trace-dir DIR` / `--no-trace`, `-v`. In a test, `S.skip(reason)` and `S.xfail(reason)`.
  Each failed test leaves `test-results/<test>/` with `project.rpp` (the project at the moment it failed),
  `screen.png`, `log.txt` and `rerun.txt`. `--json` adds a `tests` list. Exit code 1 if a test failed; skipped,
  xfailed and xpassed tests do not fail the run.
- **0.2: shell completion** (`docs/install.md`, `docs/cli.md`): `reaper-sandbox completion bash|zsh|fish` prints
  a completion script; `--help` shows where to save it. Commands, options, choices and session names complete.
- **0.2: one-shot exit codes and JSON** (`docs/output.md` table rows for `jsfx`/`reascript`/`script`/`test`/`audio
  render` and the "Exit codes for session, lua, state and render" heading; `docs/cli.md` shared `--json FILE` row;
  `docs/tests.md` example): the exit-code table now covers every command, `--json` alone prints JSON on stdout,
  `--json FILE.json` still writes a file. `audio render` prints only JSON on stdout (the run report is on stderr).

- **0.3: checks of projects and renders** (`docs/tests.md`, `docs/lua.md`, `docs/audio.md`, `docs/mix.md`,
  `docs/ci.md`): tests can now work on real projects. New helpers on `S`: `S.open(path)` (no prompts; paths are
  relative to the test file, as with `S.here(path)`), `S.render{stems=, regions=, format=, dir=}` (returns the
  files, which land in `test-results/<test>/renders/` by default), `S.cli(...)` (runs any `reaper-sandbox`
  command from inside REAPER and returns its JSON as a table, the exit code and stderr), `S.analyze(file)`,
  `S.json(text)`, `S.use(name)`, and a fourth `data` argument on `S.check` (measured values, kept in `--json`).
  `S.use("checks")` loads ready-made checks written only with those helpers: `loudness`, `true_peak`,
  `no_clipping`, `not_silent`, `no_dropouts`, `snapshot`, `media_online`, `fx_online`, `no_solo` and `mix`
  (open, render mix and stems, run them all). Users can copy the file and change it.
  Snapshots: `reaper-sandbox audio snapshot FILE.wav SNAP.json [-u] [--tolerance DB]` compares a render with a
  small committed JSON fingerprint (one line per second: loudness, balance, six bands) and says where it moved
  ("0:16-0:24 low (60-250 Hz) +5.8 dB"). A missing snapshot is written, except under CI where it fails.
  `test -u` (`--update-snapshots`) accepts every change. `test` writes `test-results/summary.md` and adds it to
  the GitHub job summary. `audio analyze` gains `longest_silence_s`.
  Action inputs: `results-artifact` (uploads `test-results/`), `results-path`, `pr-comment: true` (posts the
  summary on the pull request and updates it on later pushes; needs `pull-requests: write`), `github-token`.
  Example: `examples/song/` (a project kept in git, its checks, snapshots and a copyable workflow). It is one
  showcase among others, not the headline.
