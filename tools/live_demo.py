"""One fixed REAPER performance per POST. See docs/live-demo.md."""
import base64
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time

DEMO = Path(__file__).resolve().parents[1] / "examples/demos/session.lua"
SHOTS = ("demo_session", "demo_midi_editor", "demo_reaeq")
lock = threading.Lock()
next_start = 0.0


def perform():
    with tempfile.TemporaryDirectory(prefix="mix-") as work:
        args = [sys.executable, "-m", "reaper_sandbox.cli", "script", str(DEMO),
                "--screen", "1280x720x24", "--timeout", "75", "--json", "result.json"]
        with subprocess.Popen(args, cwd=work, start_new_session=True,
                              stdin=subprocess.DEVNULL) as proc:
            try:
                status = proc.wait(timeout=90)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                raise
        report = json.loads((Path(work) / "result.json").read_text())
        run, = report["runs"]
        checks = [{"name": c["name"], "ok": bool(c["ok"])}
                  for c in run["result"]["checks"]]
        if run["status"] != "done" or not checks or status != int(any(not c["ok"] for c in checks)):
            raise ValueError("Incomplete run")
        frames = []
        for shot in SHOTS:
            data = (Path(work) / "shots" / (shot + ".png")).read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 2_000_000:
                raise ValueError("Invalid screenshot")
            frames.append(base64.b64encode(data).decode("ascii"))
        return {"checks": checks, "frames": frames}


def application(env, start_response):
    global next_start
    headers = [("Cache-Control", "no-store"), ("Vary", "Origin"),
               ("Content-Type", "application/json")]

    def respond(status, data=None):
        body = json.dumps(data).encode() if data is not None else b""
        start_response(status, headers + [("Content-Length", str(len(body)))])
        return [body]

    origin = os.environ.get("DEMO_ORIGIN")
    if not origin or env.get("HTTP_ORIGIN") != origin:
        return respond("403 Forbidden")
    headers += [("Access-Control-Allow-Origin", origin),
                ("Access-Control-Allow-Methods", "POST"),
                ("Access-Control-Allow-Headers", "X-Reaper-Demo")]
    if env.get("PATH_INFO") != "/mix" or env.get("QUERY_STRING"):
        return respond("404 Not Found")
    if env.get("REQUEST_METHOD") == "OPTIONS":
        return respond("204 No Content")
    if env.get("REQUEST_METHOD") != "POST":
        return respond("405 Method Not Allowed")
    if (env.get("HTTP_X_REAPER_DEMO") != "1" or env.get("CONTENT_LENGTH") not in (None, "", "0")
            or env.get("HTTP_TRANSFER_ENCODING")):
        return respond("400 Bad Request")
    if not lock.acquire(blocking=False):
        return respond("409 Conflict")
    try:
        if time.monotonic() < next_start:
            return respond("429 Too Many Requests")
        next_start = time.monotonic() + 60
        try:
            result = perform()
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            return respond("503 Service Unavailable")
        return respond("200 OK", result)
    finally:
        lock.release()
