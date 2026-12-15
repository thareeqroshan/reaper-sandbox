# reaper-sandbox

**Headless [REAPER](https://www.reaper.fm/) for AI agents, scripts and CI, on your machine or in the cloud.**

Let an AI agent or a script open your REAPER projects, change them, render them and check them, with no screen and no clicking. It runs REAPER hidden in the background, so it works in an agent's cloud sandbox, in GitHub Actions or on a server.

![Claude Code, asked in plain words to turn the bass down, add a pad and render, does it in a hidden REAPER and shows a screenshot](docs/media/claude.gif)

## Get started

### With an AI agent

Paste this to your agent (Claude Code, Codex, Copilot, Cursor and so on):

```text
Install reaper-sandbox with `pip install reaper-sandbox`, then follow
https://github.com/thareeqroshan/reaper-sandbox/blob/main/AGENTS.md
to set it up and use REAPER for me.
```

The agent installs REAPER and checks that everything works. In a cloud sandbox with a firewall, it needs to reach www.reaper.fm ([why and how](AGENTS.md#network)).

### Yourself

```bash
pip install reaper-sandbox
reaper-sandbox setup --apt     # downloads REAPER and the tools it needs
reaper-sandbox doctor          # everything should say ok
```

Then start REAPER, run a line of ReaScript in it, and stop it:

```bash
reaper-sandbox session start
reaper-sandbox lua 'reaper.CountTracks(0)'     # prints 0
reaper-sandbox session stop
```

## What you can do with it

### Give an AI agent a REAPER

An agent runs the same commands you would, on your computer or in a cloud sandbox, and reads the results as text or JSON. The GIF at the top is a real Claude Code run on a GitHub Actions runner, drawn from its transcript. [AGENTS.md](AGENTS.md) tells the agent everything it needs. There's also an optional [MCP server](docs/editor.md).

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

## Requirements

reaper-sandbox runs on Linux (x86_64) with Python 3.10 or newer. That's what cloud agents, GitHub Actions and servers use. On a Mac or Windows PC, use it through a cloud agent or [Docker](docs/docker.md). `setup --apt` installs the system packages it needs, which asks for your password. [Install details](docs/install.md).

## Learn more

[All guides](docs/README.md) · [CLI reference](docs/cli.md) · [Writing tests](docs/tests.md) · [JSON and exit codes](docs/output.md) · [Troubleshooting](docs/troubleshooting.md)

## Licensing

reaper-sandbox is [Apache-2.0](LICENSE). REAPER is commercial software from Cockos with a free evaluation, and it's downloaded separately. If you have a license, put your `reaper-license.rk` in `~/.cache/reaper-sandbox/`. See [licensing and limits](docs/limits.md#licensing).

Made by [Thareeq Roshan](https://thareeqroshan.com), technical sound designer.
