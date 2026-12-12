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

Engine, in priority order (agreed with Thareeq 2026-12-12). Items 2 to 8 are owned by Astra (engine work included, on `astra/` branches). The live session and MCP server are being built by Claude (`claude/live-session`); don't duplicate them.
- [x] Screen recording with captions, plus the session demo (PR #2).
- [x] 1. Audio for agents: offline renders through REAPER, analysis (LUFS, peak, true peak, clipping, silence, DC), test signals, null tests, spectrogram/waveform PNGs (PR #7). Next capture: input and rendered WAVs plus a ReaEQ sweep with its measurements.
- [ ] 2. Project state as JSON: tracks, FX and parameters, items, routing, tempo, markers.
- [ ] 3. Isolation: reset and snapshot between steps, parallel instances, killing hung REAPER and stuck modal dialogs.
- [ ] 4. Structured errors: JSFX compile errors, Lua tracebacks, console output, a screenshot on failure.
- [ ] 5. An assertions library for Lua tests.
- [ ] 6. Zero-setup install: `uvx reaper-sandbox`, a Docker image for macOS/Windows, SWS, ReaImGui and js_ReaScriptAPI installed automatically. SKILL.md, AGENTS.md snippet, MCP Registry `server.json` (Thareeq publishes). The live session, MCP server (`reaper-sandbox mcp`) and client config snippets come from Claude.
- [ ] 7. Themes: load a `.ReaperTheme`/`.ReaperThemeZip`, screenshot arrange, mixer and FX windows, visual diffs against a baseline.
- [ ] 8. Agent-readable docs: CLI, Lua API, MCP tools, recipes per surface (JSFX, ReaScript Lua/EEL/Python, actions, projects, rendering, themes, extensions, MIDI), troubleshooting.
- [ ] Later: `init` scaffolding; a REAPER/Python version matrix, ruff, a changelog, a release workflow on tags (PyPI, ghcr, MCP Registry).

Presentation (P): full freedom for the presentation side. The media list per surface grows in `docs/media/README.md` as captures land. Astra's session recording: commit its script as `examples/demos/<name>.lua` (an `astra/` PR is fine) and the engine side wires it into `demo-media.yml` so CI re-records it; until then, don't quote check counts from it.

## Status

- No release tag yet; README and site point at `@main` until Thareeq tags one.
