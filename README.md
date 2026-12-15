# reaper-sandbox

**Headless [REAPER](https://www.reaper.fm/) for AI agents, scripts and CI, on your machine or in the cloud.**

reaper-sandbox runs a hidden copy of REAPER that needs no screen, so it works on a server, in Docker, in GitHub Actions or in an AI agent's cloud sandbox. You or your agent drive it from the command line or Python, with the full ReaScript API, and get the results back as JSON.

**Linux x86_64 · Python 3.10+ · Apache-2.0** · [Get started](docs/install.md) · [All guides](docs/README.md)

![A Lua script creates six tracks, writes MIDI parts and adjusts ReaEQ in a hidden REAPER](docs/media/session.gif)

## Install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install reaper-sandbox
reaper-sandbox setup --apt     # system packages (uses sudo) and a checksum-verified REAPER
reaper-sandbox doctor          # everything should say ok
```

[Other ways to install, including Docker](docs/install.md).

## Try it

Start REAPER, run some Lua in it, and stop it:

```bash
reaper-sandbox session start
reaper-sandbox lua 'reaper.CountTracks(0)'     # prints 0
reaper-sandbox session stop
```

The `lua` command takes any ReaScript, and `--json` gives you the result as JSON.

## What you can do with it

- **Script REAPER** from the terminal or [Python](docs/python.md), on a session that stays open between commands.
- **Render** a project, its stems or regions: `reaper-sandbox render song.rpp --stems --out stems/`
- **Test** anything in REAPER with small Lua files, then run them in parallel with `reaper-sandbox test`.
- **Run it anywhere without a screen**: [GitHub Actions](docs/ci.md) in one step, [Docker](docs/docker.md), or any Linux server.
- **Give an AI agent a REAPER** to work in, locally or in a cloud environment. It uses the same commands ([agent guide](docs/agents.md)), or an optional [MCP server](docs/editor.md).

A test is a Lua function with checks in it. This one is `t_tracks.lua`:

```lua
return function(S)
  S.new_track("Drums")
  S.check("project has one track", reaper.CountTracks(0) == 1)
end
```

```bash
reaper-sandbox test t_tracks.lua
```

Ready-made checks for loudness, peaks, clipping and missing media come with it, written the same way so you can copy and change them. For a full example, see [a song kept in git and checked on every push](examples/song).

## Learn more

[All guides](docs/README.md) · [CLI reference](docs/cli.md) · [Writing tests](docs/tests.md) · [JSON and exit codes](docs/output.md) · [Troubleshooting](docs/troubleshooting.md)

## Licensing

reaper-sandbox is [Apache-2.0](LICENSE). REAPER is commercial software from Cockos with a free evaluation, and it's downloaded separately. If you have a license, put your `reaper-license.rk` in `~/.cache/reaper-sandbox/`. See [licensing and limits](docs/limits.md#licensing).

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
