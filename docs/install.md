# Install and start REAPER

Use 64-bit Python 3.10 or newer. Open a terminal in a writable folder.

## Windows x64

Run in PowerShell or Command Prompt:

```powershell
py -m pip install reaper-sandbox
reaper-sandbox setup
reaper-sandbox doctor
```

Everything runs locally. Setup downloads a private portable REAPER. Leave your own REAPER open if you like. No WSL, X server or sound card is needed. If the command isn't on your PATH, use `py -m reaper_sandbox` in place of `reaper-sandbox`.

## Linux x86_64

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install reaper-sandbox
reaper-sandbox setup --apt
reaper-sandbox doctor
```

The first two lines create and activate a private Python environment for this folder. In a new terminal, return to that folder and run `. .venv/bin/activate` again.

On Ubuntu, `--apt` uses sudo to install missing tools such as Xvfb, which provides the hidden screen. If you manage system packages yourself, run `reaper-sandbox setup` without that flag and follow the package hints. Setup downloads REAPER, SWS, js_ReaScriptAPI and ReaImGui and checks their SHA-256 hashes.

Look for `ok` beside each required tool and REAPER. A dash beside the optional license or FFmpeg is fine for this tour. See [troubleshooting](troubleshooting.md) for `MISSING` entries and [licensing](limits.md#licensing) for the license location.

## Five-minute tour

Use a fresh folder for the outputs. Start a session named `tour` and ask how many tracks it has.

```bash
reaper-sandbox session start tour
reaper-sandbox lua -s tour "reaper.CountTracks(0)"
```

The answer should be `0`. Now add a track and inspect the same project.

```bash
reaper-sandbox lua -s tour "local S = ... S.new_track('Drums')"
reaper-sandbox state -s tour
```

Look for one track named Drums, as in the [CLI tour on Ubuntu](https://github.com/thareeqroshan/reaper-sandbox/actions/runs/49424736276). An empty track contains no audio yet.

```text
Project  (unsaved)
Tempo    120 BPM   stopped   cursor 0.00 s   length 0.00 s
Tracks   1   items 0
    1. Drums                      +0.0 dB  pan +0.00  items 0
```

Save the window as a PNG and the project as an RPP. Check both files before stopping.

```bash
reaper-sandbox session screenshot -s tour main.png
reaper-sandbox session save -s tour my-song.rpp
```

```bash
reaper-sandbox session stop tour
```

The two files stay in your folder. Stopping discards unsaved work. To watch on Windows, add `--show` to `session start`. Next, [render a project with audio](render.md) or [edit a copy with Lua](edit.md).

## Run the repository examples

The examples assume your terminal is at the repository root. On Windows, run `py -m pip install -e .` in the checkout, then `reaper-sandbox setup`. In Bash on Linux:

```bash
git clone https://github.com/thareeqroshan/reaper-sandbox.git
cd reaper-sandbox
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
reaper-sandbox setup --apt
reaper-sandbox script examples/extensions.lua
```

The script checks the extension APIs inside REAPER. You can also [run it in Docker](docker.md).

## Quick launcher

With uv installed, run a trusted JSFX from its folder in one command.

```bash
uvx --python 3.12 --from reaper-sandbox reaper-sandbox-quick --apt jsfx gain.jsfx --shot gain
```

Look for `shots/gain.png`. The launcher checks the cache, fetches missing binaries and serializes setup across concurrent launches. Omit `--apt` on Windows or if system tools are already installed. With no command it runs the installation check.

---

[All guides](README.md) · [Repository home](../README.md)
