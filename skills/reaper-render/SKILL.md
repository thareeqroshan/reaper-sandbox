---
name: reaper-render
description: Render REAPER projects headless with reaper-sandbox (mix, stems, regions, any format, one project or a folder of them) and measure the audio - loudness, true peak, clipping, silence, null tests and drift against a snapshot. Use to export audio from a REAPER project or to measure a render once; for checks that run repeatedly or in CI, use reaper-checks.
---

# Render and measure audio

If `reaper-sandbox doctor` fails, use the reaper-setup skill first.

Windows uses a private portable REAPER on this PC, not the user's plug-ins. Check for missing FX and
media before trusting a mix. Quote paths with spaces, for example `reaper-sandbox render "My song.rpp" --out mix`.

Rules:
- Write renders to a new folder. Never pass `--force` unless the person asked to replace files.
- Read numbers from the JSON output; don't estimate loudness or peaks from a description.
- Report the measured values with the file they belong to.

## Render a project

```bash
reaper-sandbox render song.rpp --out mix/                         # mix/song.wav, 24-bit, project rate
reaper-sandbox render song.rpp --stems --format flac --out stems/ # one file per track
reaper-sandbox render song.rpp --regions --out regions/           # one file per region
reaper-sandbox render song.rpp --stems --srate 48000 --tail 2000 --pattern '$project-$track' --out delivery/
reaper-sandbox render -s work --out preview/                      # the open project of a live session, unsaved edits included
```

- Formats: `wav`, `flac`, `mp3`, `ogg`. Quote wildcards like `'$project-$track'` in PowerShell or Bash.
  In cmd use `"$project-$track"`.
- Exit 2 if a target file exists: choose a new folder or pass `--force` if replacing is intended.
- `--json` prints the rendered files. The project's media must be on this machine. JSFX and REAPER's built-in
  effects work; VST3, CLAP and LV2 folders are not scanned, so such FX load offline. Check before trusting a
  render (reaper-checks: `fx_online`, `media_online`).

A folder of projects in Bash: run one `render` per project (each opens its own temporary REAPER):
`for p in projects/*.rpp; do reaper-sandbox render "$p" --stems --out "stems/$(basename "$p" .rpp)/" || break; done`.

Anything the flags don't cover (selected items, time selection, a specific bus, custom render settings):
open the project in a session and set it up with ReaScript, then render. `GetSetProjectInfo` and
`GetSetProjectInfo_String` set every render option (`RENDER_SETTINGS`, `RENDER_BOUNDSFLAG`,
`RENDER_FILE`, `RENDER_PATTERN`, `RENDER_FORMAT`...), then
`reaper.Main_OnCommand(42230, 0)` renders with the most recent settings. See the reaper-session skill.

## Measure

```bash
reaper-sandbox audio analyze mix/song.wav                 # JSON: integrated_lufs, true_peak_dbtp, peak_dbfs, rms_dbfs,
                                                          # clipped_samples, silent, longest_silence_s, dominant_hz...
reaper-sandbox audio null a.wav b.wav --threshold -90     # do two renders match? (exit 1 if not)
reaper-sandbox audio snapshot mix/song.wav snaps/song.json        # compare with a committed fingerprint
reaper-sandbox audio snapshot mix/song.wav snaps/song.json -u     # accept the new render
```

All `audio` commands print JSON on stdout (`--json FILE` also writes it). A snapshot is a small JSON
fingerprint (per second: loudness, balance, six bands). The comparison says where and how much it moved,
e.g. `0:16-0:24 low (60-250 Hz) +5.8 dB`. A missing snapshot is written the first time, except under CI.
A null test compares overlapping samples only: check length and channel count separately.

## Audio through FX, without a project

```bash
reaper-sandbox audio signal sine tone.wav                                     # sine, sweep, impulse, noise, pink, silence
reaper-sandbox audio render --signal sine --jsfx my.jsfx --param 0:0=6 --out out.wav   # render through FX, then analyze
```

See `reaper-sandbox audio COMMAND --help` for the options of each.

## Inside Lua (a session, a script or a test)

- `S.render(path, {float=, srate=, channels=, tail_ms=})` renders the master to a WAV (removes an existing file
  first).
- In tests: `S.render{stems=true, regions=true, format="wav", dir=...}` returns the files, and
  `S.analyze(file)` returns the same table as `audio analyze`.
