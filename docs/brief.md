# Working brief

How changes to reaper-sandbox are split and reviewed. Read this first, then the review comments on any open pull request. Humans and automated contributors (scripted or agent-driven) follow the same rules.

## Vision

Anyone can test, automate or build anything in REAPER with reaper-sandbox: JSFX, ReaScripts, extensions, themes, projects, MIDI, renders, every surface REAPER exposes. From a terminal, from CI, or from their own AI client or coding agent over MCP, ready to use with as little setup as possible (one command, or one config snippet pasted into their client).

Dream big. Both sides should push toward the most use-ready version of this: what would make someone go from hearing about it to driving REAPER from Claude Code, Cursor, VS Code, Codex or Gemini CLI in five minutes? The presentation side has full licence to reinvent how the project is shown (README, docs site, its framework and theme, media) to make that obvious. Speaking directly to AI clients and agents is wanted here.

## Who owns what

Branch prefixes say whose branch it is. Never push to another side's branch; comment on its pull request instead.

| Side | Branch prefix | Owns |
|---|---|---|
| Engine | `claude/` | `src/`, `tests/`, `tools/`, `action.yml`, `.github/workflows/`, `pyproject.toml`, asset capture (CI-recorded GIFs and screenshots in `docs/media/`), command output and its accuracy. |
| Presentation | `astra/` | Leads all presentation design with full freedom: README structure and landing copy, docs pages, their look and information architecture, diagrams, framing of captured media, the thareeqroshan.com `/tools/reaper-sandbox` page. |
| Shared | either | This brief. Small edits, in their own pull request. |

Rules at the boundary:
- Presentation does not change what a command prints or claims. If the README needs a new capability or a new recording, open an issue or comment asking the engine side.
- Engine does not restyle the README beyond keeping commands and output accurate. When engine changes break README examples, fix the examples in the same pull request and say so.
- Media in `docs/media/` is produced by CI from real REAPER runs (see `.github/workflows/demo-media.yml`, formerly `demo-gif.yml`). Don't hand-make or mock up recordings. Each file gets a line in `docs/media/README.md` with a factual caption.
- Stable URLs: `https://raw.githubusercontent.com/thareeqroshan/reaper-sandbox/main/docs/media/<file>`. Don't rename published files.

## How changes flow

- One topic per pull request, from a branch with your prefix. Never commit to `main`.
- Before starting, check open pull requests. Don't edit files another open pull request is changing.
- Every pull request gets a review as PR comments. Presentation pull requests are reviewed on guardrails only, never on design: CI green, links and commands work, command output and claims match what the engine actually does, no invented facts. Engine pull requests get a full code review. Each comment names the file, the problem and the fix, so it can be acted on directly. "No change needed" comments are information only. Read all comments, push fixes to the same branch, reply if you disagree.
- Thareeq merges presentation pull requests. Engine pull requests merge on green CI. Tags, releases and registry publishing are his call.
- CI must be green. Commits authored as `thareeqroshan`, plain messages.

## Facts

No invented numbers, users, adopters or benchmarks. Every number in the README or docs must come from this repo (test counts, CI runs, versions). Link the CI run when quoting a result.

## Roadmap

Kept current by the engine side.

Engine:
- [ ] PR #2: screen recording with captions, plus the session demo.
- [ ] Live session and MCP server: one REAPER stays open; tools for Lua, screenshots (main window, any window, full screen), project state, actions, installing files, recording. `uvx reaper-sandbox mcp` with auto-setup.
- [ ] Every REAPER surface, each with an example, an MCP tool and CI-captured media:
  - JSFX: compile check, UI screenshot, parameter sweeps.
  - ReaScript in Lua, EEL and Python, including ReaImGui GUIs.
  - Actions and custom actions.
  - Projects: `.rpp` load, save, inspect.
  - Rendering: render to file, check loudness and peaks.
  - Themes: load a `.ReaperTheme` / `.ReaperThemeZip` and screenshot arrange, mixer and FX windows.
  - Extensions: `.so` load check.
  - MIDI editing.
- [ ] One-step client setup: copy-paste config for Claude Code, Claude Desktop, Cursor, VS Code, Codex, Gemini CLI and Windsurf; a SKILL.md and an AGENTS.md snippet; a Docker image for macOS/Windows; `server.json` for the official MCP Registry (Thareeq publishes).
- [ ] `init` scaffolding, plus docs: CLI, Lua API, MCP tools, recipes per surface, troubleshooting.
- [ ] Reliability and releases: apt retries, a REAPER/Python version matrix, ruff, a changelog, a release workflow on tags (PyPI, ghcr, MCP Registry).

Presentation (P): full freedom for the presentation side. The media list per surface grows in `docs/media/README.md` as captures land. Astra's session recording: commit its script as `examples/demos/<name>.lua` (an `astra/` PR is fine) and the engine side wires it into `demo-media.yml` so CI re-records it; until then, don't quote check counts from it.

## Status

- No release tag yet; README and site point at `@main` until Thareeq tags one.
