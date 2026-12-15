---
name: reaper-render
description: Render REAPER projects headless with reaper-sandbox (mix, stems, regions, any format) and measure the audio - loudness, true peak, clipping, silence, null tests and drift against a snapshot. Use for producing or checking audio from a REAPER project or through FX.
---

# Render and measure audio

If `reaper-sandbox doctor` fails, use the reaper-setup skill first.

## Render a project

```bash
reaper-sandbox render song.rpp --out mix/                         # mix/song.wav, 24-bit, project rate
reaper-sandbox render song.rpp --stems --format flac --out stems/ # one file per track
reaper-sandbox render song.rpp --regions --out regions/           # one file per region
reaper-sandbox render song.rpp --stems --srate 48000 --tail 2000 --pattern '$project-$track' --out delivery/
reaper-sandbox render -s work --out preview/                      # the open project of a live session, unsaved edits included
```

- Formats: `wav`, `flac`, `mp3`, `ogg`. Patterns use REAPER's wildcards (`$project`, `$track`, `$region`...),
  in single quotes.
- Exit 2 if a target file exists: choose a new folder or pass `--force` if replacing is intended.
- `--json` prints the rendered files. A project's media and plugins must be available on this machine;
  Linux can't load Windows/macOS VSTs. Check with the reaper-checks skill (`fx_online`, `media_online`).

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
