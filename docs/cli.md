# Command-line reference

```bash
reaper-sandbox --help
reaper-sandbox render --help
```

Use `--version` for the installed version or append `-h` or `--help` to any command. In the syntax below, brackets indicate optional inputs. Replace uppercase placeholders with your values. Put command options after the command name.

[Setup](#setup) · [Sessions](#session-start) · [Lua](#lua) · [State](#state) · [Render](#render) · [JSFX](#jsfx) · [ReaScript](#reascript) · [Script](#script) · [Test](#test) · [Audio](#audio-signal) · [Shared options](#shared-options) · [Exit codes](output.md)

## setup

`reaper-sandbox setup`

Download REAPER and extensions. The pinned build is 786 (REAPER 7.86). [Installation guide](install.md).

| Option | Meaning |
| --- | --- |
| `--reaper-version REAPER_VERSION` | REAPER build number. Default 786. |
| `--sha256 SHA256` | Checksum for a non-default REAPER version |
| `--no-imgui` | Skip ReaImGui |
| `--apt` | Linux only: install missing packages with apt (uses sudo) |
| `--from FILE` | Use an official Windows installer or Linux archive downloaded from www.reaper.fm. The file must match the pinned SHA-256 (or `--sha256` for other versions). [Sandboxes with a firewall](agents.md#sandboxes-with-a-firewall) |

## doctor

`reaper-sandbox doctor`

List required tools, cached binaries and optional components. [Read the results](troubleshooting.md).

## session start

`reaper-sandbox session start [NAME]`

Keep REAPER running. The default name is `default`. Choose either `--open` or `--template`. [Session guide](sessions.md).

| Option | Meaning |
| --- | --- |
| `--open FILE.rpp` | Project to open |
| `--template FILE.rpp` | Start a new, unsaved project from this project or template |
| `--install, -i SRC[:DEST]` | Copy a file or folder into REAPER's resource folder first (repeatable) |
| `--env KEY=VALUE` | Environment variable for REAPER (repeatable) |
| `--screen SCREEN` | Hidden display size, WxHxDEPTH (default 1280x720x24) |
| `--timeout TIMEOUT` | Seconds to wait for REAPER to start (default 60) |
| `--no-use` | Do not make it the current session |
| `--show` | Windows only: watch this private REAPER on your normal desktop. Hidden by default. |
| `--json` | Print machine-readable JSON on stdout |

## session stop

`reaper-sandbox session stop [NAME]`

Close the named or current session and remove its working directory. Unsaved work is lost.

| Option | Meaning |
| --- | --- |
| `--all` | Stop every session |
| `--json` | Print machine-readable JSON on stdout |

## session list

`reaper-sandbox session list`

List sessions and mark the current one with `*`.

| Option | Meaning |
| --- | --- |
| `--json` | Print machine-readable JSON on stdout |

## session use

`reaper-sandbox session use NAME`

Make a running session current across terminals.

## session open

`reaper-sandbox session open FILE.rpp`

Replace the open project. Unsaved changes are discarded.

| Option | Meaning |
| --- | --- |
| `--template` | Open as a new, unsaved project |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |

## session save

`reaper-sandbox session save [FILE.rpp]`

Save in place or write a copy to the given path. Use a path for an unsaved project.

| Option | Meaning |
| --- | --- |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |
| `--json` | Print machine-readable JSON on stdout |

## session screenshot

`reaper-sandbox session screenshot FILE.png`

Save a PNG of a window or the full session. Windows captures only the private REAPER. [GPU capture limits](limits.md).

| Option | Meaning |
| --- | --- |
| `--window WINDOW` | Main (default), screen, newest, or part of a window title |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |

## lua

`reaper-sandbox lua [CODE]`

Supply exactly one of quoted Lua, `--file FILE.lua` or `-` for stdin. A bare expression prints its result. [Lua helpers](lua.md).

| Option | Meaning |
| --- | --- |
| `--file, -f FILE.lua` | Run a Lua file instead |
| `--timeout TIMEOUT` | Seconds to wait for a reply (default 60) |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |
| `--json` | Print machine-readable JSON on stdout |

## state

`reaper-sandbox state`

Summarize the open project, including tracks, FX, tempo and items. For a detailed export see [project inspection](state.md).

| Option | Meaning |
| --- | --- |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |
| `--json` | Print machine-readable JSON on stdout |

## render

`reaper-sandbox render [FILE.rpp]`

Render a file in a temporary instance or omit it to use the open project. [Mixes, stems and regions](render.md).

| Option | Meaning |
| --- | --- |
| `--out, -o DIR` | Folder for the rendered files (default: current folder) |
| `--stems` | One file per track instead of the master mix |
| `--regions` | One file per region |
| `--format, -f FORMAT` | Choose `wav`, `flac`, `mp3`, `ogg`. Default is 24-bit WAV. |
| `--srate HZ` | Sample rate (default: the project's) |
| `--tail MS` | Render this much tail after the end |
| `--pattern PATTERN` | REAPER file name pattern, e.g. '$project-$track' |
| `--force` | Replace files that already exist |
| `--show` | Windows only, with `FILE.rpp`: show the temporary REAPER while it renders. |
| `--timeout TIMEOUT` | Seconds to allow for the render (default 600) |
| `--session, -s NAME` | Select a session. If omitted, use `REAPER_SANDBOX_SESSION` or the current session. |
| `--json` | Print machine-readable JSON on stdout |

## jsfx

`reaper-sandbox jsfx FILE.jsfx`

Load a [JSFX](jsfx.md), run audio and check section execution.
Also accepts the [shared options](#shared-options).

| Option | Meaning |
| --- | --- |
| `--param IDX=VALUE` | Set a parameter (repeatable) |
| `--duration DURATION` | Seconds of audio before sampling parameters. Default 0.8. |
| `--eval LUA` | Lua file returning function(S, track, fx) with your own checks |
| `--shot NAME` | Screenshot the JSFX window as NAME.png |

## reascript

`reaper-sandbox reascript FILE.lua`

Run an ordinary [Lua ReaScript](reascript.md) and watch deferred callbacks.
Also accepts the [shared options](#shared-options).

| Option | Meaning |
| --- | --- |
| `--setup LUA` | Lua file run before the script (create tracks, items...) |
| `--wait WAIT` | Seconds to watch deferred loops. Default 1.2. |
| `--shot NAME` | Capture the window as NAME.png. |
| `--shot-title SHOT_TITLE` | Window title to capture (default: newest window) |

## script

`reaper-sandbox script FILE.lua`

Run a harness returning `function(S) ... end`. See [Lua helpers](lua.md).
Also accepts the [shared options](#shared-options).

## test

`reaper-sandbox test PATH [PATH ...]`

Run [test files](tests.md) or search folders for `t_*.lua` and `test_*.lua`.
Also accepts the [shared options](#shared-options).

| Option | Meaning |
| --- | --- |
| `--jobs, -j JOBS` | Maximum parallel REAPER instances. Default 1. |
| `--isolate` | Start fresh REAPER for each test file |
| `--filter, -k FILTER` | Only tests whose name contains this |

## audio signal

`reaper-sandbox audio signal KIND OUT.wav`

Generate `sine`, `sweep`, `impulse`, `noise`, `pink` or `silence` and print measurements.

| Option | Meaning |
| --- | --- |
| `--seconds SECONDS` | Duration in seconds. Default 2. |
| `--sr SR` | Sample rate in Hz. Default 48000. |
| `--level LEVEL` | DBFS (default -6) |
| `--freq FREQ` | Sine frequency in Hz. Default 1000. |
| `--channels CHANNELS` | Channel count. Default 2. |

## audio analyze

`reaper-sandbox audio analyze FILE.wav`

Print [WAV measurements](mix.md) as JSON. PNG output needs FFmpeg.

| Option | Meaning |
| --- | --- |
| `--spectrogram PNG` | Write a spectrogram PNG with FFmpeg. |
| `--waveform PNG` | Write a waveform PNG with FFmpeg. |

## audio null

`reaper-sandbox audio null A.wav B.wav`

Subtract matching channels and frames. Exit 1 above the residual peak threshold. [Comparison limits](audio.md).

| Option | Meaning |
| --- | --- |
| `--threshold THRESHOLD` | DBFS (default -90) |

## audio render

`reaper-sandbox audio render --out OUT.wav`

Process a WAV or generated signal through effects. Choose at most one of `--input` and `--signal`. [Audio guide](audio.md).
Also accepts the [shared options](#shared-options).

| Option | Meaning |
| --- | --- |
| `--input WAV` | Audio to process |
| `--signal SIGNAL` | Test signal to process when there is no --input (default sweep) |
| `--seconds SECONDS` | Test signal length |
| `--jsfx FILE` | JSFX file to insert (repeatable, in order) |
| `--fx NAME` | REAPER FX by name, e.g. ReaEQ (repeatable) |
| `--param FX:IDX=VALUE` | Set a parameter on the FX at position FX (0 = first inserted), e.g. 0:0=6 |
| `--out WAV` | Required output WAV path. Use a new filename. |
| `--reference WAV` | Null-test the render against this file |
| `--threshold THRESHOLD` | Maximum residual peak in dBFS. Default −90. |
| `--tail MS` | Render this much tail after the input |
| `--float` | Render 32-bit float instead of 24-bit |
| `--spectrogram PNG` | Write a spectrogram PNG with FFmpeg. |
| `--waveform PNG` | Write a waveform PNG with FFmpeg. |

## Shared options

These apply to `jsfx`, `reascript`, `script`, `test` and `audio render`.

| Option | Meaning |
| --- | --- |
| `--install, -i SRC[:DEST]` | Copy a file or folder into REAPER's resource folder (repeatable), e.g. Effects/MyPlugin:Effects/MyPlugin |
| `--env KEY=VALUE` | Environment variable for REAPER (repeatable) |
| `--shots-dir SHOTS_DIR` | Where screenshots go (default: ./shots) |
| `--sheet NAME` | Also tile all screenshots into NAME.png (FFmpeg on Windows) |
| `--show` | Windows only: show the private REAPER while it runs |
| `--timeout TIMEOUT` | Maximum run time in seconds. Defaults by command are listed below. |
| `--srate SRATE` | Dummy Audio rate in Hz. Default 44100. Audio renders follow the input rate. |
| `--block-size BLOCK_SIZE` | Audio block size in samples. Default 1024. |
| `--screen SCREEN` | Virtual screen size. Default 1280x900x24. |
| `--reaper-dir REAPER_DIR` | Linux only: override the cached REAPER folder. |
| `--plugins-dir PLUGINS_DIR` | Linux only: override the cached UserPlugins folder. |
| `--license LICENSE` | Optional license. On Windows place it in the private setup cache. |
| `--keep` | Keep the temp REAPER folder for inspection |
| `--json FILE` | Also write the results as JSON |
| `--record FILE` | Record an MP4 or GIF with FFmpeg. Repeat for multiple files. |
| `--fps FPS` | Recording frames per second. Default 15. |
| `--answers FILE` | Tab-separated title fragments and answers. See below. |

Default timeouts are 90 seconds for `jsfx` and `reascript`, 120 seconds for `script` and `audio render`, and 60 seconds plus 60 seconds per file assigned to a test instance.

For `--answers`, put one window title fragment and one response on each line, separated by a literal tab. Use text or a button such as `button:ok` or `button:cancel`. Match only prompts whose effect you know.

## Quick launcher

`reaper-sandbox-quick [--apt] [COMMAND ...]` runs setup before dispatching the command. Without a command it runs `doctor`. See [installation](install.md#quick-launcher) and [environment variables](sessions.md#environment-variables).

---

[All guides](README.md) · [Repository home](../README.md)
