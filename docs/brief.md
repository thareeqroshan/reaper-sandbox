# Working brief

How changes to reaper-sandbox are split and reviewed. Read this first, then the review comments on any open pull request. Humans and automated contributors (scripted or agent-driven) follow the same rules.

## Goal

Make reaper-sandbox the obvious way to test REAPER scripts and JSFX: credible engine, a README that shows a real run in seconds, and docs that make adopting it in CI a five-minute job.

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
- Media in `docs/media/` is produced by CI from real REAPER runs (see `.github/workflows/demo-gif.yml`). Don't hand-make or mock up recordings. Each file gets a line in `docs/media/README.md` with a factual caption.
- Stable URLs: `https://raw.githubusercontent.com/thareeqroshan/reaper-sandbox/main/docs/media/<file>`. Don't rename published files.

## How changes flow

- One topic per pull request, from a branch with your prefix. Never commit to `main`.
- Before starting, check open pull requests. Don't edit files another open pull request is changing.
- Every pull request gets a review as PR comments. Presentation pull requests are reviewed on guardrails only, never on design: CI green, links and commands work, command output and claims match what the engine actually does, no invented facts. Engine pull requests get a full code review. Each comment names the file, the problem and the fix, so it can be acted on directly. "No change needed" comments are information only. Read all comments, push fixes to the same branch, reply if you disagree.
- Thareeq merges. Tags and releases are his call.
- CI must be green. Commits authored as `thareeqroshan`, plain messages.

## Facts

No invented numbers, users, adopters or benchmarks. Every number in the README or docs must come from this repo (test counts, CI runs, versions). Link the CI run when quoting a result.

## Roadmap

Kept current by the engine side. Presentation items are tagged (P).

- [ ] Screen recording with captions and a recorded session demo (PR #2, open)
- [ ] (P) README landing pass once PR #2 lands: lead with the recording, tighten "What it checks"
- [ ] Further items: engine side to fill in

## Status

- No release tag yet; README and site point at `@main` until Thareeq tags one.
