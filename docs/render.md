# Render a mix, stems or regions

```bash
reaper-sandbox render song.rpp --out mix/
```

Run this beside `song.rpp`. You should see `mix/song.wav`, a 24-bit WAV of the master mix at the project's sample rate. REAPER opens the saved project in a temporary session and closes it afterwards. Keep the project's media accessible and check [plugin support](limits.md) first.

## Choose what to export

```bash
reaper-sandbox render song.rpp --stems --format flac --out stems/
reaper-sandbox render song.rpp --regions --out regions/
reaper-sandbox render song.rpp --stems --regions --out parts/
```

For a song with Drums and Bass tracks and a Verse region, look for these names.

| Selection | Default pattern | Example |
| --- | --- | --- |
| Entire mix | `$project` | `song.wav` |
| One stem per track | `$track` | `Drums.flac` and `Bass.flac` |
| Master mix per region | `$region` | `Verse.wav` |
| Tracks split by region | `$region-$track` | `Verse-Drums.wav` |

Name tracks and regions distinctly. Use `--regions` only when the project has regions.

## Change the delivery format

```bash
reaper-sandbox render song.rpp --stems --srate 48000 --tail 2000 \
  --pattern '$project-$track' --out delivery/
```

This adds two seconds for reverb or delay. In PowerShell, use one line and keep the single quotes. In cmd, use `--pattern "$project-$track"`. Choose `wav`, `flac`, `mp3` or `ogg` with `--format`.

If a target already exists, the command exits with code 2. Choose a new output folder or use `--force` if you intend to replace those files.

## Render unsaved edits

```bash
reaper-sandbox render -s mix --out preview/
```

Omit the project filename to render the open project in a [running session](sessions.md) named `mix`. This changes that project's render settings. Passing a filename always renders from disk.

Next, [check the mix](mix.md) or [render a folder](batch.md).

---

[All guides](README.md) · [Repository home](../README.md)
