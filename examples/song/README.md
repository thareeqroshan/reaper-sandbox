# A song kept in git, checked on every commit

One example of what `reaper-sandbox test` can do: a REAPER project in a repository, with checks that render it
and inspect the result whenever someone pushes.

- `song.rpp`: the project (MIDI and ReaSynth only, so there are no media files)
- `checks/t_mix.lua`: renders the mix and the stems, checks loudness, true peak, clipping and silence, and
  compares every render with its snapshot in `checks/snapshots/`
- `checks/t_project.lua`: checks the project itself (tempo, track names, mutes, FX) with the ReaScript API
- `workflow.yml`: the GitHub Actions workflow to copy into `.github/workflows/`

```bash
reaper-sandbox test checks        # render and check
reaper-sandbox test checks -u     # accept a change to the sound: rewrites the snapshots, commit them
```

A snapshot is a small JSON file per render, one line per second of audio, so a change to the sound is a
readable diff. When a render moves, the check says where: `0:16-0:24 low (60-250 Hz) +5.8 dB`.
