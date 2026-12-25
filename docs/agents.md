# Use REAPER with an AI agent

```bash
reaper-sandbox session start agent --no-use
reaper-sandbox lua -s agent "local S = ... S.new_track('Rain')"
reaper-sandbox state -s agent --json
reaper-sandbox session stop agent
```

An agent with a terminal can run the same commands as you. The state reply should show a track named Rain. This example discards the project after inspection. For a chat client without a terminal, [configure the local MCP server](editor.md). Its calls use separate temporary projects.

On Windows, [Codex's MXC sandbox](https://developers.openai.com/codex/windows/#mxc-compatibility) stops child processes when the command exits. Use `render`, `test` or `script` for one job, or put the whole session in [one Python script](python.md).

## Agent skills

The repository ships four [Agent Skills](https://agentskills.io) in [skills/](../skills). Claude Code, GitHub Copilot, Codex, Cursor and other clients that read `SKILL.md` load the right one when a task needs it. Each skill is a starting point that leads to the full CLI, Lua and ReaScript API, not a fixed workflow.

| Skill | Use it to |
| --- | --- |
| [reaper-setup](../skills/reaper-setup/SKILL.md) | Install and check REAPER, including behind an agent firewall |
| [reaper-session](../skills/reaper-session/SKILL.md) | Start a session and read or change a project with any Lua |
| [reaper-render](../skills/reaper-render/SKILL.md) | Render mixes, stems and regions and measure the audio |
| [reaper-checks](../skills/reaper-checks/SKILL.md) | Write and run tests that inspect anything in REAPER, locally or in CI |

Install them in one of these ways:

- Claude Code: `/plugin install reaper-sandbox --marketplace thareeqroshan/reaper-sandbox`
- Any client, with the [skills CLI](https://github.com/vercel-labs/skills): `npx skills add thareeqroshan/reaper-sandbox`
- By hand: copy the folders in `skills/` into your repository's skills folder. That is `.github/skills/` for Copilot, `.claude/skills/` for Claude Code and `.agents/skills/` for Codex. Your client's documentation lists its personal folder.

## Copy into client instructions

Add this section to your project's `AGENTS.md` or `CLAUDE.md`.

```markdown
## REAPER

- Use `reaper-sandbox doctor` on Windows x64 or Linux x86_64. On Windows use only the private portable copy. Never open or stop the user's own REAPER.
- If `reaper-sandbox setup` exits 3, follow its hint. Never download REAPER from a mirror. Ask for `www.reaper.fm` to be allowed instead.
- Choose an unused session name with `reaper-sandbox session list`.
- Start with `reaper-sandbox session start NAME --no-use`. Add `--open song.rpp` to edit a project.
- Run trusted Lua with `reaper-sandbox lua -s NAME --file edit.lua`.
- Verify changes with `reaper-sandbox state -s NAME --json`.
- Exit 5 means Lua failed. Read stderr or the JSON error field. After a timeout, inspect state before retrying.
- Write requested edits to a new path with `reaper-sandbox session save -s NAME copy.rpp`.
- Stop only sessions you started with `reaper-sandbox session stop NAME`.
- Preserve failing reports, screenshots and reference files. Report the first failed check and its detail.
```

## Sandboxes with a firewall

Cloud agents such as GitHub Copilot, Codex and Claude Code usually work behind a firewall that blocks `www.reaper.fm`. Install REAPER in the sandbox's setup step, which runs before the firewall starts or with its own network rules. `reaper-sandbox setup` downloads only from these hosts:

- `www.reaper.fm` for REAPER
- `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` and `raw.githubusercontent.com` for SWS, js_ReaScriptAPI and ReaImGui
- PyPI and your distribution's package mirrors for the package and system tools

Copy the file for your platform from [examples/agent-sandboxes](../examples/agent-sandboxes):

| Platform | File | Where it goes |
| --- | --- | --- |
| GitHub Copilot cloud agent | [copilot-setup-steps.yml](../examples/agent-sandboxes/copilot-setup-steps.yml) | `.github/workflows/copilot-setup-steps.yml` on the default branch. These steps run outside the firewall. |
| Codex cloud | [reaper-setup.sh](../examples/agent-sandboxes/reaper-setup.sh) | Paste into the environment's setup script, which has internet access. |
| Claude Code cloud | [reaper-setup.sh](../examples/agent-sandboxes/reaper-setup.sh) | Paste into the environment's setup script and add `www.reaper.fm` to its allowed domains. The setup script follows the environment's network rules. |
| Dev containers and Codespaces | [devcontainer.json](../examples/agent-sandboxes/devcontainer.json) and [reaper-setup.sh](../examples/agent-sandboxes/reaper-setup.sh) | `.devcontainer/` |
| Any other sandbox | [reaper-setup.sh](../examples/agent-sandboxes/reaper-setup.sh) | Run it while the network is open, or allow the hosts above. |

When a download is blocked, `setup` exits 3 and names the hosts to allow. You can also bring the official file from www.reaper.fm and run `reaper-sandbox setup --from FILE`. Use `reaper786_x64-install.exe` on Windows or `reaper786_linux_x86_64.tar.xz` on Linux. Setup checks the SHA-256.

Agents should never fetch REAPER or its extensions from mirrors, package caches or other copies. REAPER's license does not allow redistribution, and an unofficial copy fails the checksum. Ask the person to allow the host instead.

## Discover the interface

```sh
python -m reaper_sandbox.capabilities
python -m reaper_sandbox.capabilities --require audio render
reaper-sandbox doctor
```

The first two commands only inspect the local installation. Schema 1 returns
`commands` recursively, argument names, flags, required fields and repeatable
options. An empty flag list means a positional argument. An arity of zero
means a switch. Use command help for mutually exclusive inputs. With
`--require`, exit 0 means the parser knows this command path and exit 1 means
it does not. This says nothing about runtime readiness.

`host` lists cached files and missing tools. A cached extension still needs
an in-REAPER API check. `modules` reports optional Python modules actually
present. If a module is absent, skip that recipe. The optional [editor server](editor.md) runs as a Python module.

## Recipes

| Surface | Entry point | Inspect |
| --- | --- | --- |
| JSFX | `reaper-sandbox jsfx examples/jsfx/tiny_gain.jsfx --param 0=6 --shot gain --json gain.json` | Slider log, section check, shots/gain.png |
| Lua ReaScript | `reaper-sandbox reascript examples/scripts/make_tracks.lua --json tracks.json` | Runtime and deferred errors |
| Tests | `reaper-sandbox test examples/tests -j 2 --install examples/jsfx:Effects/tiny --env EXAMPLES="$PWD/examples" --json tests.json` | Every shard in runs |
| Actions, MIDI and FX | `reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4` | [Lua source](../examples/demos/session.lua), screenshots and captioned video |
| Render | `reaper-sandbox audio render --signal sine --jsfx examples/jsfx/tiny_gain.jsfx --param 0:0=6 --out gain.wav` | Rendered WAV and output metrics |
| Analysis | `reaper-sandbox audio analyze gain.wav` | Numeric levels, clipping and silence |
| Comparison | `reaper-sandbox audio null gain.wav reference.wav --threshold -90` | Check length and channel layout separately. The null test uses overlapping samples. |

For a custom harness return a function of S from a Lua file. Use
`S.check(name, ok, detail)`, `S.wait(fn, timeout)`, `S.sleep(seconds)`,
`S.screen(name)` and `S.shot(name, title)`. See [the helper library](../src/reaper_sandbox/lua/sandbox.lua).
The ReaScript runner loads Lua. Do not send EEL or Python files to it.

## Optional interfaces

Use these only when reported by the inventory.

| Module | Request |
| --- | --- |
| state | `python -m reaper_sandbox.state mix.rpp` |
| theme | `python -m reaper_sandbox.theme Mix.ReaperThemeZip --out current --baseline approved` |
| assertions | `python -m reaper_sandbox.assertions reference gain.wav reference.wav -90` |
| quick | `reaper-sandbox-quick doctor` downloads missing binaries. Get permission first. |

## Read a failed run

1. Check the process exit code. For a batch command, pass `--json FILE` and read that file instead of scraping stdout.
2. Check each run's status before counting checks. Timeouts can leave no checks. Set a finite `--timeout` and inspect the log.
3. Read failed entries under `runs[].result.checks`. If present, include `errors`, `console` and `failure_screenshot`. Avoid publishing logs or screenshots containing private data.
4. If a section never ran, open the window screenshot to see REAPER's compiler message. A listed slider alone does not establish a successful compile.
5. For a missing window, check the title and wait for it in the harness. For a repeatable prompt, see `--answers`. For recording, check ffmpeg. Never silently accept unknown dialogs.

A portable REAPER has separate settings. Scripts and extensions still run as the host user.

---

[All guides](README.md) · [Repository home](../README.md)
