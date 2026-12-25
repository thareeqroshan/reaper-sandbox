---
name: reaper-setup
description: Install and check a private REAPER on Windows x64 or Linux x86_64. Use when reaper-sandbox or REAPER is missing, `doctor` reports MISSING, `setup` fails, or a firewall blocks www.reaper.fm.
---

# Get REAPER running

Use 64-bit Python 3.10+ on Windows x64 or Linux x86_64. On Windows, run locally in PowerShell or cmd.
Use only the private portable copy. Never look for the user's REAPER, settings or plug-ins.

## Check what is there

```bash
reaper-sandbox --version
reaper-sandbox doctor            # exit 0 = ready, exit 3 = something required is missing
```

`doctor` prints `MISSING` beside required tools and the REAPER path. A dash (`--`) is optional: SWS,
js_ReaScriptAPI, ReaImGui, a license file, ffmpeg (only for `--record`).

## Install

On Windows:

```powershell
py -m pip install reaper-sandbox
reaper-sandbox setup
reaper-sandbox doctor
```

On Ubuntu (omit `--apt` if the system packages are already installed):

```bash
python3 -m pip install reaper-sandbox
reaper-sandbox setup --apt
reaper-sandbox doctor
```

Setup downloads a pinned REAPER build and extensions and checks their SHA-256. The cache is
`$REAPER_SANDBOX_HOME` (default `~/.cache/reaper-sandbox`). Use the same value in every later shell.

On macOS or ARM, use the Linux container
`ghcr.io/thareeqroshan/reaper-sandbox` (amd64; it downloads REAPER at first use into a cache volume).

## When a download is blocked (firewall, agent sandbox)

`setup` exits 3 and prints a hint naming the host. Do this, in order:

1. Tell the person which hosts must be reachable: `www.reaper.fm`, `github.com`,
   `objects.githubusercontent.com`, `release-assets.githubusercontent.com`, `raw.githubusercontent.com`.
2. Point them to the setup files for their platform, which run before the firewall starts:
   https://github.com/thareeqroshan/reaper-sandbox/tree/main/examples/agent-sandboxes
   (Copilot `copilot-setup-steps.yml`, Codex and Claude Code setup script, devcontainer).
3. For an official file from www.reaper.fm, use `reaper-sandbox setup --from FILE`. Use
   `reaper786_x64-install.exe` on Windows or `reaper786_linux_x86_64.tar.xz` on Linux. The checksum must match.

**Never** download REAPER or its extensions from a mirror, package cache, Docker layer, Git repository or any
other unofficial copy, even if one looks trustworthy. REAPER's license does not allow sharing copies, and an
unofficial copy fails the checksum anyway. Stop and ask instead. Work that doesn't need REAPER (reading
code, writing Lua and tests) can continue meanwhile.

## Exit codes (every command)

0 ok · 1 checks failed · 2 usage error · 3 environment problem (not installed, no session, REAPER exited) ·
4 timeout · 5 Lua error inside REAPER · 130 interrupted.

## Discover the interface instead of guessing

```bash
reaper-sandbox --help
reaper-sandbox COMMAND --help                 # every command opens with examples
python -m reaper_sandbox.capabilities          # all commands, flags and installed optional modules as JSON
```
