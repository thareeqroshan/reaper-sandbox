# reaper-sandbox

**Headless [REAPER](https://www.reaper.fm/) for AI agents, scripts and CI, on your machine or in the cloud.**

reaper-sandbox runs a hidden copy of REAPER that needs no screen, so it works on a server, in Docker, in GitHub Actions or in an AI agent's cloud sandbox. You or your agent drive it from the command line or Python, with the full ReaScript API, and get the results back as JSON.

**Linux x86_64 · Python 3.10+ · Apache-2.0** · [Get started](docs/install.md) · [All guides](docs/README.md)

![An agent opens a project, reads it, adds a track, takes a screenshot and renders, on a cloud runner with no screen](docs/media/agent.gif)

## Install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install reaper-sandbox
reaper-sandbox setup --apt     # system packages (uses sudo) and a checksum-verified REAPER
reaper-sandbox doctor          # everything should say ok
```

`setup` downloads REAPER from www.reaper.fm, so in a sandbox with a firewall, allow that host first ([details](AGENTS.md#network)). [Other ways to install, including Docker](docs/install.md).

## Try it

Start REAPER, run some Lua in it, and stop it:

```bash
reaper-sandbox session start
reaper-sandbox lua 'reaper.CountTracks(0)'     # prints 0
reaper-sandbox session stop
```

The `lua` command takes any ReaScript, and `--json` gives you the result as JSON.

## What you can do with it

### Give an AI agent a REAPER

An agent with a terminal runs the same commands you do, locally or in a cloud sandbox, and reads the results as text or JSON. The GIF at the top shows those commands on a cloud runner. Point your agent at [AGENTS.md](AGENTS.md), which covers setup, network access and the JSON contract. There's also an optional [MCP server](docs/editor.md).

### Script REAPER

Run any ReaScript from the terminal or [Python](docs/python.md), on a session that stays open between commands. Here a Lua script builds and mixes a small session:

![A Lua script creates six tracks, writes MIDI parts and adjusts ReaEQ in a hidden REAPER](docs/media/session.gif)

### Render

Render a project, its stems or its regions, then measure the result. [Render guide](docs/render.md).

![Rendering a mix and stems, then measuring loudness and peaks](docs/media/render.gif)

### Test

A test is a Lua function with checks in it, so it can check anything the ReaScript API can see:

```lua
return function(S)
  S.new_track("Drums")
  S.check("project has one track", reaper.CountTracks(0) == 1)
end
```

Ready-made checks for loudness, peaks, clipping and missing media are written the same way, so you can copy and change them. [Writing tests](docs/tests.md).

![reaper-sandbox test opening, rendering and checking a project](docs/media/test.gif)

### Run it in CI

The [GitHub Action](docs/ci.md) runs any command in one step, and it also works in [Docker](docs/docker.md) or on any Linux server. With tests, it can post the results on each pull request. This is the comment from the [example song project](examples/song):

![The pull request comment as a change to the song fails its checks, is adjusted, and is accepted](docs/media/ci.gif)

## Learn more

[All guides](docs/README.md) · [CLI reference](docs/cli.md) · [Writing tests](docs/tests.md) · [JSON and exit codes](docs/output.md) · [Troubleshooting](docs/troubleshooting.md)

## Licensing

reaper-sandbox is [Apache-2.0](LICENSE). REAPER is commercial software from Cockos with a free evaluation, and it's downloaded separately. If you have a license, put your `reaper-license.rk` in `~/.cache/reaper-sandbox/`. See [licensing and limits](docs/limits.md#licensing).

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
