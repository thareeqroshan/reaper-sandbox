# Demo media

Recorded by [`.github/workflows/demo-media.yml`](../../.github/workflows/demo-media.yml) on real REAPER 7.86 (Linux x86_64, Dummy Audio, 1280x720 virtual display) in GitHub Actions. Nothing here is mocked: each file is the output of the command or script named below. Stable URLs: `https://raw.githubusercontent.com/thareeqroshan/reaper-sandbox/main/docs/media/<file>`.

| File | What it shows | Source |
| --- | --- | --- |
| `session.mp4`, `session.gif` | About 25 s, captioned: six tracks created and coloured, MIDI parts written, one part opened in the MIDI editor, ReaEQ and ReaComp added, a ReaEQ band swept, levels and pans set with the mixer open, playback. All six checks in the script pass. | `reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4 --record session.gif` |
| `demo_midi_editor.png` | Full screen: the Keys part open in REAPER's MIDI editor. | same run, `S.screen()` |
| `demo_reaeq.png` | Full screen: ReaEQ floating on the Pad track after the band sweep. | same run, `S.screen()` |
| `demo_session.png` | Full screen: the finished session with the mixer open, after playback. | same run, `S.screen()` |
| `broken-jsfx.gif` | Terminal run of a JSFX with a syntax error in `@sample`: three checks pass, "JSFX compiled" fails with "never ran: @sample", then REAPER's own window showing `@sample:8: syntax error`. | `reaper-sandbox jsfx tests/fixtures/broken_compile.jsfx --shot broken`, rendered by `tools/demo_gif.py` |
| `broken-jsfx.png` | REAPER's window for that JSFX, as captured by `--shot broken` (619x279). | same run |

Example run: [actions/runs/48920412054](https://github.com/thareeqroshan/reaper-sandbox/actions/runs/48920412054).
