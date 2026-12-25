"""Export a REAPER project or the result of a Lua setup script as JSON."""
import argparse
import contextlib
import json
from pathlib import Path
import sys
import tempfile

from . import cli, sandbox


def main(argv=None):
    if argv is None:
        cli.configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", type=Path)
    parser.add_argument("--setup", type=Path, help="Lua script or harness to run before inspection")
    parser.add_argument("--install", action="append", default=[])
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as work:
        result = Path(work) / "state.json"
        command = ["script", str(sandbox.LUA_DIR / "export_project.lua"), "--env", f"STATE_OUTPUT={result}"]
        for key, path in [("STATE_PROJECT", args.project), ("STATE_SETUP", args.setup)]:
            if path:
                if not path.is_file():
                    parser.error(f"missing file: {path}")
                command.extend(["--env", f"{key}={path.resolve()}"])
        for spec in args.install:
            command.extend(["--install", spec])
        with contextlib.redirect_stdout(sys.stderr):
            status = cli.main(command)
        if result.exists():
            print(json.dumps(json.loads(result.read_text(encoding="utf-8")), ensure_ascii=False))
        return status or int(not result.exists())


if __name__ == "__main__":
    sys.exit(main())
