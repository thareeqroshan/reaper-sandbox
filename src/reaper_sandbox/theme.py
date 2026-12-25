"""Load a REAPER theme and optionally compare its standard views."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil

from . import backend, cli, sandbox

VIEWS = ("arrange", "mixer", "fx")


def dimensions(path):
    return subprocess.check_output(
        ["identify", "-format", "%wx%h", str(path.resolve())], text=True, timeout=15
    )


def compare(actual, baseline, diff, limit):
    if not baseline.is_file():
        return {"passed": False, "error": "missing baseline"}
    if os.name == "nt":
        return backend.compare_images(actual, baseline, diff, limit)
    if dimensions(actual) != dimensions(baseline):
        return {"passed": False, "error": "size mismatch"}
    run = subprocess.run(
        ["compare", "-metric", "AE", str(baseline.resolve()), str(actual.resolve()), str(diff.resolve())],
        capture_output=True, text=True, timeout=30
    )
    if run.returncode not in (0, 1):
        return {"passed": False, "error": run.stderr.strip()}
    changed = int(float(run.stderr.split()[0]))
    return {"changed_pixels": changed, "passed": changed <= limit, "diff": str(diff)}


def main(argv=None):
    if argv is None:
        cli.configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("theme", type=Path)
    parser.add_argument("--out", type=Path, default=Path("theme-shots"))
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--max-pixels", type=int, default=0)
    args = parser.parse_args(argv)
    if not args.theme.is_file() or args.theme.suffix.lower() not in (".reapertheme", ".reaperthemezip"):
        parser.error("expected a .ReaperTheme or .ReaperThemeZip file")
    if args.max_pixels < 0:
        parser.error("max-pixels must be nonnegative")
    if args.baseline and args.baseline.resolve() == args.out.resolve():
        parser.error("output must be separate from the baseline")
    args.out.mkdir(parents=True, exist_ok=True)
    views = {}
    with tempfile.TemporaryDirectory() as work:
        with contextlib.redirect_stdout(sys.stderr):
            status = cli.main(["script", str(sandbox.LUA_DIR / "theme.lua"), "--shots-dir", work,
                               "--env", f"THEME_PATH={args.theme.resolve()}", "--screen", "1280x720x24"])
        if status:
            return status
        for view in VIEWS:
            file = view + ".png"
            image = args.out / file
            if image.is_symlink():
                parser.error("output images cannot be symlinks")
            shutil.copyfile(Path(work) / file, image)
            entry = {"image": str(image), "passed": True}
            if args.baseline:
                diff = args.out / (view + "-diff.png")
                if diff.is_symlink():
                    parser.error("diff images cannot be symlinks")
                entry.update(compare(image, args.baseline / file, diff, args.max_pixels))
            views[view] = entry
    print(json.dumps(views, indent=2))
    return int(not all(item["passed"] for item in views.values()))


if __name__ == "__main__":
    sys.exit(main())
