"""Local stdio MCP tools. Only approve trusted Lua: it runs with the host user's permissions."""

from __future__ import annotations

import base64
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, ImageContent, TextContent

from . import sandbox, setup_env

server = FastMCP("reaper-sandbox", instructions=(
    "Run REAPER in a fresh portable installation per call. No project persists between calls. "
    "Show the user any Lua before running it. Only run trusted code."
))


def error(message: str) -> CallToolResult:
    return CallToolResult(isError=True, content=[TextContent(type="text", text=message)])


def execute(script: Path, folder: Path, image: str | None) -> CallToolResult:
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        return error("Run this server on a Linux x86_64 host.")
    if setup_env.missing_tools():
        return error("Install the display tools on the host first: sudo apt install " +
                     " ".join(setup_env.APT_PACKAGES))
    python = [sys.executable] + (["-I"] if sys.flags.isolated else [])
    if not (setup_env.REAPER_DIR / "reaper").is_file() or any(
        not (setup_env.PLUGINS_DIR / filename).is_file()
        for _, filename, _ in setup_env.EXTENSIONS.values()
    ):
        setup = subprocess.run([*python, "-m", "reaper_sandbox", "setup"],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if setup.returncode:
            return error((setup.stderr or setup.stdout or "Setup failed")[-3000:])
    report = folder / "result.json"
    # Keep runner diagnostics and child process output off the MCP transport.
    process = subprocess.run([
        *python, "-m", "reaper_sandbox", "script", str(script),
        "--screen", "1280x720x24", "--shots-dir", str(folder), "--json", str(report),
        "--timeout", "90",
    ], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    if not report.exists():
        return error((process.stderr or process.stdout or "Runner returned no report")[-3000:])
    result = json.loads(report.read_text())
    failed = process.returncode != 0
    content = [TextContent(type="text", text=json.dumps(result))]
    if image:
        shot = folder / image
        if shot.is_file() and 0 < shot.stat().st_size <= 3_000_000:
            data = base64.b64encode(shot.read_bytes()).decode("ascii")
            content.append(ImageContent(type="image", mimeType="image/png", data=data))
        else:
            failed = True
            content.append(TextContent(type="text", text="Screenshot missing or larger than 3 MB."))
    return CallToolResult(content=content, structuredContent=result, isError=failed)


@server.tool()
def build_session() -> CallToolResult:
    """Run the bundled six-track MIDI demo in real REAPER. Return checks and the mixer screenshot."""
    with tempfile.TemporaryDirectory() as tmp:
        return execute(sandbox.LUA_DIR / "session.lua", Path(tmp), "demo_session.png")


@server.tool()
def run_lua(code: str, screenshot: bool = True) -> CallToolResult:
    """Run trusted Lua in a new REAPER project. Pass a plain Lua body, with reaper.* and S
    available. Use S.sleep(seconds), S.check(name, condition), S.log(...) and synchronous
    REAPER calls. Return checks, log and optionally a screenshot. Code has host file access.
    """
    if not code.strip():
        return error("Supply a Lua body.")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "task.lua").write_text(code, encoding="utf-8")
        script = folder / "run.lua"
        script.write_text('''local root = debug.getinfo(1, "S").source:sub(2):match("(.*/)")
return function(S)
  assert(S.wait_ready(), "REAPER did not become ready")
  local fn = assert(loadfile(root .. "task.lua", "t", setmetatable({S=S}, {__index=_G})))
  fn()
  S.check("Lua completed", true)
  reaper.TrackList_AdjustWindows(false)
  reaper.UpdateArrange()
  S.log("tracks", reaper.CountTracks(0))
''' + ('  S.sleep(0.35)\n  S.screen("editor")\n' if screenshot else '') + 'end\n', encoding="utf-8")
        return execute(script, folder, "editor.png" if screenshot else None)


if __name__ == "__main__":
    server.run(transport="stdio")
