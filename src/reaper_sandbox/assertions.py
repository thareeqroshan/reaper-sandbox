"""Render assertions used by Lua tests and Python callers."""
import argparse
import math
import sys

from . import audio


def metric(path, name, expected, tolerance=0.0):
    """Check a scalar audio metric within an inclusive absolute tolerance."""
    value = audio.analyze_file(path).get(name)
    if type(value) not in (int, float):
        raise ValueError(f"unknown or non-numeric metric: {name}")
    if not math.isfinite(expected) or not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("expected and tolerance must be finite, tolerance nonnegative")
    return abs(value - expected) <= tolerance, f"{name}={value}, expected {expected} +/- {tolerance}"


def reference(actual, baseline, threshold=-90.0):
    """Require identical sample layout before measuring the residual peak."""
    if not math.isfinite(threshold):
        raise ValueError("threshold must be finite")
    a, rate_a = audio.read_wav(actual)
    b, rate_b = audio.read_wav(baseline)
    if not a.size or a.shape != b.shape or rate_a != rate_b:
        return False, f"incompatible renders: {a.shape} at {rate_a} Hz vs {b.shape} at {rate_b} Hz"
    diff = audio.null_test(a, b, threshold)
    return diff["passed"], f"residual={diff['residual_peak_dbfs']} dBFS, limit={threshold}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="check", required=True)
    m = commands.add_parser("metric")
    m.add_argument("path")
    m.add_argument("name")
    m.add_argument("expected", type=float)
    m.add_argument("tolerance", type=float)
    r = commands.add_parser("reference")
    r.add_argument("actual")
    r.add_argument("baseline")
    r.add_argument("threshold", type=float)
    options = vars(parser.parse_args())
    fn = metric if options.pop("check") == "metric" else reference
    try:
        ok, message = fn(**options)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
