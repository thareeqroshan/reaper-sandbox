"""Download a pinned, checksum-verified portable REAPER for Linux and the native extensions tests usually need."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

CACHE = Path(os.environ.get("REAPER_SANDBOX_HOME", Path.home() / ".cache" / "reaper-sandbox"))
REAPER_DIR = CACHE / "reaper_linux_x86_64" / "REAPER"
PLUGINS_DIR = CACHE / "UserPlugins"
LICENSE_PATH = CACHE / "reaper-license.rk"
VERSION_FILE = REAPER_DIR.parent / ".reaper-version"

# Pinned builds: every machine and CI run gets the same verified binaries.
REAPER_VERSION = "786"
REAPER_SHA256 = "c2f9d8616bd1dc6175993b82451e1c6e352c6761e7ae6d72400a3f3dfb03bedb"
EXTENSIONS = {
    "SWS": (
        "https://github.com/reaper-oss/sws/releases/download/v2.14.0.7/reaper_sws-x86_64.so",
        "reaper_sws-x86_64.so",
        "4cf0629aeeff346c1ed9a355ce826febfacf9775bd6f49f09b1b4f9f053b8644",
    ),
    "js_ReaScriptAPI": (
        "https://raw.githubusercontent.com/juliansader/ReaExtensions/master/js_ReaScriptAPI/v1.310/reaper_js_ReaScriptAPI64.so",
        "reaper_js_ReaScriptAPI64.so",
        "5b06fd605ebcfed82cea39dabec180fa9905edc58a0d08c629d0672eba5f49ae",
    ),
    "ReaImGui": (
        "https://github.com/cfillion/reaimgui/releases/download/v0.10.0.5/reaper_imgui-x86_64.so",
        "reaper_imgui-x86_64.so",
        "b967a30b356f1c689ab457f2ce393b936267e4287939ece616e10d74399e2997",
    ),
}
APT_PACKAGES = ["xvfb", "openbox", "xdotool", "wmctrl", "x11-utils", "imagemagick"]
TOOLS = {"Xvfb": "xvfb", "xdotool": "xdotool", "wmctrl": "wmctrl", "import": "imagemagick"}


def reaper_url(version: str) -> str:
    return f"https://www.reaper.fm/files/{version[0]}.x/reaper{version}_linux_x86_64.tar.xz"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path, sha256: str = "", retries: int = 3) -> None:
    """Download to a temp file, verify the checksum when given, then move into place."""
    import urllib.request  # only when downloading: keeps `--help` fast

    dest.parent.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for _ in range(retries):
        fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".")
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            if sha256 and sha256_file(tmp) != sha256:
                raise ValueError(f"checksum mismatch for {url}")
            tmp.replace(dest)
            return
        except ValueError:
            tmp.unlink(missing_ok=True)
            raise
        except Exception as exc:  # network trouble: retry
            last = exc
            tmp.unlink(missing_ok=True)
    raise RuntimeError(f"download failed: {url}: {last}")


def missing_tools() -> list[str]:
    return sorted({pkg for tool, pkg in TOOLS.items() if shutil.which(tool) is None})


def installed_version() -> str | None:
    """The REAPER build in the cache, or None. A cache from before the version was recorded reads as "unknown"."""
    if not (REAPER_DIR / "reaper").exists():
        return None
    return VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else "unknown"


def setup(version: str = REAPER_VERSION, sha256: str | None = None, imgui: bool = True, apt: bool = False) -> int:
    pkgs = missing_tools()
    if pkgs:
        cmd = ["sudo", "apt-get", "install", "-y", *APT_PACKAGES]
        if apt:
            print("[setup] installing system packages:", " ".join(pkgs))
            subprocess.run(["sudo", "apt-get", "update", "-qq"], check=True)
            subprocess.run(cmd, check=True)
        else:
            print("[setup] missing system tools; install them with:\n  " + " ".join(cmd))
    if sha256 is None:
        sha256 = REAPER_SHA256 if version == REAPER_VERSION else ""
    current = installed_version()
    if current is not None and current != version:
        print(f"[setup] replacing cached REAPER {current} with {version}")
        shutil.rmtree(REAPER_DIR.parent)
        current = None
    if current is None:
        print(f"[setup] downloading REAPER {version} (linux x86_64)" + ("" if sha256 else " without a checksum"))
        tar_path = CACHE / f"reaper{version}_linux_x86_64.tar.xz"
        fetch(reaper_url(version), tar_path, sha256)
        with tarfile.open(tar_path) as tar:
            tar.extractall(CACHE, filter="tar")
        tar_path.unlink(missing_ok=True)
        VERSION_FILE.write_text(version + "\n")
    else:
        print(f"[setup] REAPER {version} already at {REAPER_DIR}")
    for name, (url, filename, sha) in EXTENSIONS.items():
        if name == "ReaImGui" and not imgui:
            continue
        dest = PLUGINS_DIR / filename
        if not dest.exists() or sha256_file(dest) != sha:
            print(f"[setup] downloading {name}")
            fetch(url, dest, sha)
    print(f"[setup] ready: {REAPER_DIR}")
    return 0


def doctor() -> int:
    ok = True
    for tool, pkg in TOOLS.items():
        found = shutil.which(tool)
        print(f"  {'ok ' if found else 'MISSING'} {tool:<8} ({pkg})")
        ok &= bool(found)
    has_reaper = (REAPER_DIR / "reaper").exists()
    print(f"  {'ok ' if has_reaper else 'MISSING'} REAPER   ({REAPER_DIR})")
    for name, (_, filename, _) in EXTENSIONS.items():
        print(f"  {'ok ' if (PLUGINS_DIR / filename).exists() else '-- '} {name}")
    print(f"  {'ok ' if LICENSE_PATH.exists() else '-- '} license  ({LICENSE_PATH}, optional)")
    print(f"  {'ok ' if shutil.which('ffmpeg') else '-- '} ffmpeg   (optional, for --record)")
    return 0 if ok and has_reaper else 1
