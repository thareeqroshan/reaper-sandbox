#!/usr/bin/env bash
# Install reaper-sandbox, its system packages and the pinned REAPER build.
#
# Run it where the sandbox still has internet access, before an agent's firewall starts:
#   Codex cloud            environment settings > Setup script (paste this file)
#   Claude Code cloud      environment settings > Setup script, and add www.reaper.fm to Allowed domains
#   Dev containers         postCreateCommand (see devcontainer.json)
#   GitHub Copilot         see copilot-setup-steps.yml, which runs the same steps
#
# Downloads come only from PyPI, Ubuntu/Debian package mirrors, www.reaper.fm and GitHub. REAPER is checked
# against a pinned SHA-256. Never replace www.reaper.fm with a mirror: REAPER may not be redistributed.
set -euo pipefail

SUDO=""
if [ "$(id -u)" != 0 ]; then SUDO="sudo"; fi

# The hidden display, window tools and screenshots, plus the libraries REAPER links against (missing from slim
# images). ffmpeg is optional and only used for --record.
$SUDO apt-get update -qq || true
# Ubuntu 24.04 renamed some libraries with a t64 suffix: use whichever name this release has.
pick() { for p in "$1t64" "$1"; do
  if apt-cache policy "$p" 2>/dev/null | grep -q 'Candidate: [^(]'; then echo "$p"; return; fi
done; }
$SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
  xvfb openbox xdotool wmctrl x11-utils imagemagick ffmpeg fonts-dejavu-core \
  "$(pick libgtk-3-0)" "$(pick libasound2)" "$(pick libcurl4)" \
  libgl1 libgl1-mesa-dri libpulse0 libjack-jackd2-0 >/dev/null

# Use REAPER_SANDBOX_VERSION=0.3.0 to pin a release.
pkg="reaper-sandbox${REAPER_SANDBOX_VERSION:+==$REAPER_SANDBOX_VERSION}"
if command -v pipx >/dev/null; then
  pipx install --force "$pkg"
else
  python3 -m pip install -q --user "$pkg" 2>/dev/null \
    || python3 -m pip install -q --user --break-system-packages "$pkg"
fi
export PATH="$HOME/.local/bin:$PATH"
# setup scripts run in their own shell: make the command visible to the agent's shell too
grep -qs '.local/bin' "$HOME/.bashrc" || echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"

reaper-sandbox setup
reaper-sandbox doctor
