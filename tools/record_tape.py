"""Run shell commands one after another and save each command with its real output, for tools/demo_gif.py.

    python tools/record_tape.py --out tape.json "reaper-sandbox session start" "reaper-sandbox lua '1+1'"
    python tools/record_tape.py --out tape.json --file tools/tapes/agent.txt   # one command per line

Each command runs in bash from the current folder (or --cwd); stdout and stderr are kept together, in order. The tape
stops at the first command that fails unless --keep-going is given, and the exit status is the first
failure's, so a demo can't silently record a broken run.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--keep-going", action="store_true", help="record every command even after a failure")
    p.add_argument("--file", default="", help="read the commands from this file, one per line (# starts a comment)")
    p.add_argument("--cwd", default=None, help="run the commands in this folder")
    p.add_argument("commands", nargs="*")
    a = p.parse_args()
    commands = list(a.commands)
    if a.file:
        with open(a.file) as f:
            commands += [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    tape, status = [], 0
    for cmd in commands:
        r = subprocess.run(["bash", "-c", cmd], cwd=a.cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(f"$ {cmd}\n{r.stdout}[exit {r.returncode}]", flush=True)
        tape.append({"cmd": cmd, "output": r.stdout, "exit": r.returncode})
        if r.returncode and not status:
            status = r.returncode
            if not a.keep_going:
                break
    with open(a.out, "w") as f:
        json.dump(tape, f, indent=2)
    return status


if __name__ == "__main__":
    sys.exit(main())
