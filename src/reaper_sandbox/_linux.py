"""Linux portable REAPER and X11 support."""

from __future__ import annotations

import tarfile
from pathlib import Path

PLATFORM = "linux x86_64"
REAPER_PATH = Path("reaper_linux_x86_64") / "REAPER"
EXE = "reaper"
INSTALLER = "reaper{version}_linux_x86_64.tar.xz"
REAPER_SHA256 = "c2f9d8616bd1dc6175993b82451e1c6e352c6761e7ae6d72400a3f3dfb03bedb"
EXTENSIONS = {
    "SWS": ("reaper_sws-x86_64.so", "4cf0629aeeff346c1ed9a355ce826febfacf9775bd6f49f09b1b4f9f053b8644"),
    "js_ReaScriptAPI": ("reaper_js_ReaScriptAPI64.so", "5b06fd605ebcfed82cea39dabec180fa9905edc58a0d08c629d0672eba5f49ae"),
    "ReaImGui": ("reaper_imgui-x86_64.so", "b967a30b356f1c689ab457f2ce393b936267e4287939ece616e10d74399e2997"),
}
TOOLS = {"Xvfb": "xvfb", "xdotool": "xdotool", "wmctrl": "wmctrl", "import": "imagemagick"}


def install(archive: Path, cache: Path) -> None:
    with tarfile.open(archive) as tar:
        tar.extractall(cache, filter="tar")
