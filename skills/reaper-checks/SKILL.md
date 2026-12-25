---
name: reaper-checks
description: Write and run automated checks and tests against REAPER with reaper-sandbox - Lua test files that can inspect anything in a project, its renders, JSFX or ReaScripts, run in parallel headless REAPERs, and report JSON, JUnit and failure traces locally or in CI. Use to verify REAPER work, or to add REAPER tests to a repo or a CI pipeline.
---

# Write and run checks

A test is a Lua file that returns `function(S)`. It runs inside a real, headless REAPER and can use the full
ReaScript API, so a check can look at anything REAPER knows: tracks, items, FX parameters, routing, tempo,
markers, renders, UI. The bundled checks are examples on the same mechanism, not a fixed menu.

If `reaper-sandbox doctor` fails, use the reaper-setup skill first.

On Windows run the same checks locally in PowerShell or cmd. Each worker gets a private desktop and
only the bundled effects and resources you install. A GPU-drawn window such as ReaImGui may capture
as black. Check actual parameters, project state and audio too.

Rules:
- One check per fact, with a name that says what should be true and a `detail` that shows the measured value.
- Put fixtures (projects, audio, JSFX) next to the tests and refer to them with paths relative to the test file.
- Commit snapshots and update them only with `-u` when a change is intended. Never weaken or delete a check to
  make a run pass; report the failure instead.

## A test

```lua
-- tests/t_song.lua
return function(S)
  S.open("../song.rpp")                       -- paths are relative to this file; no load prompts
  local bpm = reaper.Master_GetTempo()
  S.check("tempo is 120", math.abs(bpm - 120) < 0.01, bpm .. " BPM", { value = bpm })
  for i = 0, reaper.CountTracks(0) - 1 do
    local _, name = reaper.GetTrackName(reaper.GetTrack(0, i))
    S.check("track " .. (i + 1) .. " is named", not name:match("^Track %d+$"), name)
  end
end
```

- `S.check(name, ok, detail, data)` records a check and returns `ok`; it does not stop the test
  (`if not S.check(...) then return end` to stop). `data` is a table of measured values kept in the JSON.
- `S.skip(reason)`, `S.xfail(reason)`; `S.wait(fn, timeout)`, `S.sleep(s)` for anything asynchronous.
- `S.open(path)`, `S.here(path)`, `S.new_track(name)`, `S.clear()`, `S.log(...)`, `S.shot(name, title)`.
- `S.render{stems=, regions=, format=, dir=}` returns rendered files (they go to `test-results/<test>/renders/`),
  `S.analyze(file)` measures one (LUFS, true peak, clipping, silence...).
- `S.cli("audio", "snapshot", file, snap)` runs any reaper-sandbox command and returns its JSON as a table,
  plus the exit code and stderr. `S.json(text)` parses JSON. `S.env(name)` reads `--env` values.

## Ready-made checks (optional)

```lua
return function(S)
  local C = S.use("checks")
  C.mix{ project = "../song.rpp", stems = true, loudness = { -16, -12 }, true_peak = -1, snapshot = true }
end
```

Also `C.loudness(file, {min=, max=})`, `C.true_peak(file, {max=})`, `C.no_clipping`, `C.not_silent`,
`C.no_dropouts`, `C.snapshot(file, {tolerance=})`, `C.media_online()`, `C.fx_online()`, `C.no_solo()`. They are
written only with the helpers above. To change one, copy `checks.lua` from the installed package
(`python -c "import reaper_sandbox, pathlib; print(pathlib.Path(reaper_sandbox.__file__).parent / 'lua/checks.lua')"`)
into the repo and load it with `assert(loadfile(S.here("my_checks.lua")))(S)`.

## Run

```bash
reaper-sandbox test tests/                    # every t_*.lua and test_*.lua directly in tests/
reaper-sandbox test tests/ -j auto -x         # parallel REAPERs, stop at the first failure
reaper-sandbox test tests/ --lf               # only what failed last time
reaper-sandbox test tests/ -k tempo -v        # filter by name, show every check
reaper-sandbox test tests/ -u                 # write or accept audio snapshots
reaper-sandbox test tests/ --json results.json --junit junit.xml
reaper-sandbox test tests/ --install fx:Effects/mine --env DATA="$PWD/data"   # PowerShell or Bash
```

In cmd, use `--env "DATA=%CD%\data"`. Quote a whole install argument if it contains spaces,
for example `--install "My FX:Effects/mine"`.

Use `--isolate` for a fresh REAPER per file (tests otherwise share an instance, tracks cleared between files).
Exit 0 all passed, 1 a test failed (skip/xfail don't fail), 3 environment, 4 timeout.

## Read a failure

1. Use the exit code, then the JSON (`--json`), not scraped stdout: `tests[]` has each test's status, and
   `runs[].result.checks` has each check's name, ok, detail and data.
2. A failed test leaves `test-results/<test>/`: `project.rpp` (the project as it was), `screen.png`,
   `log.txt` and `rerun.txt` (the command to run just that test). `test-results/summary.md` is a readable report.
3. A run that timed out may have no checks: look at the screenshot and log, and set `--timeout`.
4. Report the first failed check with its detail. Keep the traces; don't delete failing evidence.

## Other things to check

- A JSFX: `reaper-sandbox jsfx fx.jsfx --param 0=6 --shot ui --json out.json` (compiles, runs audio, screenshot).
- A ReaScript: `reaper-sandbox reascript script.lua --json out.json` (runtime and deferred errors).
- Any harness: `reaper-sandbox script harness.lua` runs one `function(S)` file once.

## In CI

GitHub Actions: `uses: thareeqroshan/reaper-sandbox@v0` with `run: test tests/ -j auto`. Optional inputs:
`results-artifact`, `pr-comment: true` (needs `pull-requests: write`). Elsewhere: install as in the reaper-setup
skill and run the same command; use `--junit` for the CI's test report.
