"""Native Win64 portable REAPER and private desktop support."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

PLATFORM = "Windows x64"
REAPER_PATH = Path("reaper_windows_x64") / "REAPER"
EXE = "reaper.exe"
INSTALLER = "reaper{version}_x64-install.exe"
REAPER_SHA256 = "02af50cc5c5417b92efde1e8fbdb4f37564e8545c3da409782ecbe7c0e90df76"
EXTENSIONS = {
    "SWS": ("reaper_sws-x64.dll", "b52156735b21e523a755535b1e6f19887c8701cbe8fa96fbf90b6e7b4749d5f8"),
    "js_ReaScriptAPI": ("reaper_js_ReaScriptAPI64.dll", "7231862247efcd935f14a648364f7808631cb99b0fd55eb5ed6af1fbf7405072"),
    "ReaImGui": ("reaper_imgui-x64.dll", "800b216e0937bf5bb6b08ba2767b7b974a746b3fc3b54943b4d3011da0a68f2a"),
}
TOOLS = {}


def install(archive: Path, cache: Path) -> None:
    dest = cache / REAPER_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        app = Path(tmp).resolve() / "REAPER"
        installer = archive.resolve()
        # NSIS needs /D last and unquoted, even with spaces. No shell.
        subprocess.run(f'"{installer}" /S /PORTABLE /D={app}', executable=installer, check=True, timeout=180)
        if not (app / EXE).is_file():
            raise OSError("the portable REAPER installer did not create reaper.exe")
        app.rename(dest)
