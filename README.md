# reaper-sandbox

**Run REAPER headless from the command line or Python: drive live sessions, run scripts, test plugins and render audio. Locally, in CI or in a container.**

REAPER runs on a hidden display, so nobody has to see it or click anything. People use it from a terminal, a script or CI, and AI agents use the same commands.

![A script builds a session, writes MIDI, sweeps ReaEQ and plays the mix in REAPER](docs/media/session.gif)

## Install

You need Linux x86_64 and Python 3.10 or newer. Windows and macOS are planned.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install reaper-sandbox
reaper-sandbox setup --apt     # system packages (with sudo), then a pinned, checksum-verified REAPER
reaper-sandbox doctor          # checks that everything is in place
```

`setup` downloads REAPER from reaper.fm onto your machine. reaper-sandbox never ships REAPER itself.

## Five-minute tour

Start REAPER once, then send it as many commands as you like.

```bash
reaper-sandbox session start                       # REAPER starts on a hidden display
reaper-sandbox lua 'reaper.InsertTrackAtIndex(0, true)'
reaper-sandbox lua 'reaper.CountTracks(0)'         # prints 1
reaper-sandbox state                               # tracks, FX, tempo, items
reaper-sandbox session screenshot main.png         # see what REAPER shows
reaper-sandbox session save my-song.rpp
reaper-sandbox session stop
```

`lua` runs any ReaScript code, with the full REAPER API and any installed extensions such as SWS. If REAPER can do something from a script, you can do it from here.

## Common tasks

**Open a project, change it, save a copy**

```bash
reaper-sandbox session start --open song.rpp
reaper-sandbox lua --file add_reverb.lua
reaper-sandbox session save song-with-reverb.rpp
reaper-sandbox session stop
```

**Run a ReaScript and catch its errors**

```bash
reaper-sandbox reascript my_script.lua --shot gui    # one-shot: fresh REAPER, run, screenshot, close
```

**Test a JSFX plugin**

```bash
reaper-sandbox jsfx my_fx.jsfx --param 0=6 --shot ui
```

A plugin can load in REAPER and still be broken. This check finds code sections that never ran:

![A JSFX with a syntax error caught in CI](docs/media/broken-jsfx.gif)

**Render audio through FX and measure it**

```bash
reaper-sandbox audio signal sine sine.wav --level -12
reaper-sandbox audio render --input sine.wav --jsfx my_fx.jsfx --out out.wav     # prints loudness, peaks and more as JSON
reaper-sandbox audio render --input in.wav --jsfx my_fx.jsfx --out new.wav --reference golden.wav   # null test
```

**Run a Lua test suite in parallel REAPERs**

```bash
reaper-sandbox test tests/ -j 2
```

A test file returns `function(S) ... end`. `S` is a small helper library: `S.check(name, ok, detail)`, `S.sleep(seconds)`, `S.wait(fn)`, `S.new_track(name)`, `S.shot(name)`, `S.log(...)`. See [examples/tests](examples/tests).

## Python library

```python
from reaper_sandbox import Session

with Session.start(open="song.rpp") as s:          # stops REAPER when the block ends
    s.lua("reaper.InsertTrackAtIndex(0, true)")
    print(s.state()["tracks"])
    s.save("song_mixed.rpp")
```

`Session.attach()` connects to a session started from the command line, and `Session.attach("name")` to a named one. `s.eval(code)` returns the result and raises `LuaError` if the Lua fails.

## Scripting and CI

- Add `--json` to `session`, `lua` and `state` for machine-readable output on stdout. Messages go to stderr.
- Exit codes are fixed: `0` ok, `1` checks failed, `2` usage error, `3` environment problem (no REAPER, no session), `4` timeout, `5` Lua error, `130` interrupted.
- Several sessions can run at once: `session start mix`, then `lua -s mix ...` or `REAPER_SANDBOX_SESSION=mix`.

### GitHub Actions

```yaml
jobs:
  reaper:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
      - uses: thareeqroshan/reaper-sandbox@v0
        with:
          run: test tests -j 2
```

The action installs everything, caches REAPER and uploads screenshots. After it has run once in a job, later steps can call `reaper-sandbox` directly. [This repository's CI](.github/workflows/ci.yml) is a working example.

### Docker

```bash
docker run --rm -v reaper-cache:/home/runner/.cache -v "$PWD/examples:/work/examples:ro" ghcr.io/thareeqroshan/reaper-sandbox script examples/extensions.lua
```

The image has no REAPER inside. It downloads the pinned build on first run and keeps it in the `reaper-cache` volume. To build the image yourself: `docker build -t reaper-sandbox .`

## With AI agents

Agents that can run shell commands use the CLI as it is. Add this to your project's `AGENTS.md` or `CLAUDE.md`:

```markdown
## REAPER
- Start REAPER with `reaper-sandbox session start`, stop it with `reaper-sandbox session stop`.
- Run ReaScript with `reaper-sandbox lua '<code>'` or `reaper-sandbox lua --file <file>`; inspect with `reaper-sandbox state --json`.
- Exit code 5 means the Lua failed; the traceback is on stderr.
```

For chat apps without a shell there is a small MCP server: see [docs/editor.md](docs/editor.md).

## How it works

- **Hidden display.** On Linux, each REAPER gets its own Xvfb display and a fresh portable copy of REAPER with Dummy Audio, no update check and no plugin scan.
- **Sessions without a daemon.** `session start` writes a session folder (in `~/.local/state/reaper-sandbox/sessions/`). A small Lua loop inside REAPER runs each command file dropped there and writes the answer back. REAPER itself is the only long-running process.
- **Dialogs.** Known prompts are answered automatically and logged, so a stray message box can't hang a run.
- **Pinned builds.** `setup` verifies REAPER and the extensions against SHA-256 checksums, so every machine runs the same binaries.

**Security:** Lua runs with your user's permissions. Run code you trust.

## Licensing

reaper-sandbox is licensed under [Apache-2.0](LICENSE). REAPER is commercial software from Cockos with a free evaluation period, so follow its license terms. If you have a license, put `reaper-license.rk` in `~/.cache/reaper-sandbox/`.

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
