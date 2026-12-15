# reaper-sandbox

Run [REAPER](https://www.reaper.fm/) on a hidden display from a terminal or Python. Render a folder of projects, edit a mix with Lua, or test a plugin in GitHub Actions.

**Linux x86_64 · Python 3.10+** · [Get started](docs/install.md) · [All guides](docs/README.md) · [CLI](docs/cli.md) · [Python](docs/python.md) · [Troubleshooting](docs/troubleshooting.md)

![A Lua script creates six tracks, writes MIDI parts and adjusts ReaEQ in REAPER](docs/media/session.gif)

## Install

On Ubuntu, open a terminal in a working folder and run these commands. The setup step uses sudo for system packages and downloads a checksum-verified copy of REAPER.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install reaper-sandbox
reaper-sandbox setup --apt
reaper-sandbox doctor
```

Look for `ok` beside REAPER and the required tools. [Install from source or use Docker](docs/install.md).

## Try a session

A *session* is one hidden copy of REAPER that stays open between commands. This starts an empty project, prints `0` tracks and closes it.

```bash
reaper-sandbox session start
reaper-sandbox lua 'reaper.CountTracks(0)'
reaper-sandbox session stop
```

[Take the five-minute tour](docs/install.md#five-minute-tour) to add a track, see the window and save a project.

## Render a project

From the folder containing `song.rpp` and its media, run either command. Each opens its own REAPER and closes it when the render finishes.

```bash
reaper-sandbox render song.rpp --out mix/
reaper-sandbox render song.rpp --stems --format flac --out stems/
```

The first writes `mix/song.wav`. The second writes one FLAC per track. Existing outputs are protected unless you pass `--force`.

| I want to… | Start here |
| --- | --- |
| Deliver a mix, regions or stems | [Render a project](docs/render.md) · [Batch render](docs/batch.md) |
| Measure loudness or find clipping | [Check a mix](docs/mix.md) |
| Change a project and keep the original | [Edit with Lua](docs/edit.md) · [Python API](docs/python.md) |
| Catch script errors and test effects | [ReaScript](docs/reascript.md) · [JSFX](docs/jsfx.md) · [Test suites](docs/tests.md) |
| Check projects and renders on every commit | [Test suites](docs/tests.md) · [Example: a song kept in git](examples/song) |
| Automate a job | [GitHub Actions](docs/ci.md) · [Docker](docs/docker.md) · [AI agents](docs/agents.md) |

## How it works

Each REAPER runs with its own portable settings, virtual display and Dummy Audio. A Lua loop inside a live session reads commands from disk. No separate command server is needed. [How sessions work](docs/sessions.md).

Use trusted projects and code. Scripts have your account's permissions. Check [plugin and recording limits](docs/limits.md) before relying on a render.

## Licensing

reaper-sandbox is [Apache-2.0 licensed](LICENSE). REAPER is commercial software from Cockos with a free evaluation. It downloads separately. Put your own `reaper-license.rk` in `~/.cache/reaper-sandbox/`. [Licensing and deployment](docs/limits.md#licensing).

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
