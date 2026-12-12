"""reaper-sandbox: run REAPER scripts, JSFX and test suites in a throwaway headless REAPER."""

from __future__ import annotations

import argparse
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, runners, sandbox, setup_env


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--install", "-i", action="append", default=[], metavar="SRC[:DEST]",
                   help="copy a file or folder into REAPER's resource folder (repeatable), e.g. Effects/MyPlugin:Effects/MyPlugin")
    p.add_argument("--env", action="append", default=[], metavar="KEY=VALUE", help="environment variable for REAPER (repeatable)")
    p.add_argument("--shots-dir", default="shots", help="where screenshots go (default: ./shots)")
    p.add_argument("--sheet", default="", metavar="NAME", help="also tile all screenshots into NAME.png")
    p.add_argument("--timeout", type=float, default=0, help="seconds before a run is stopped")
    p.add_argument("--srate", type=int, default=44100)
    p.add_argument("--block-size", type=int, default=1024)
    p.add_argument("--screen", default="1280x900x24", help="virtual screen size, WxHxDEPTH")
    p.add_argument("--reaper-dir", default=str(setup_env.REAPER_DIR))
    p.add_argument("--plugins-dir", default=str(setup_env.PLUGINS_DIR))
    p.add_argument("--license", default=str(setup_env.LICENSE_PATH), help="reaper-license.rk to use (optional)")
    p.add_argument("--keep", action="store_true", help="keep the temp REAPER folder for inspection")
    p.add_argument("--json", default="", metavar="FILE", help="also write the results as JSON")
    p.add_argument("--record", action="append", default=[], metavar="FILE",
                   help="record the virtual screen to FILE, .mp4 or .gif (repeatable); S.caption() text is burned in. Needs ffmpeg")
    p.add_argument("--fps", type=int, default=15, help="frames per second for --record")
    p.add_argument("--answers", default="", metavar="FILE",
                   help="dialog answers, one per line: <title substring><TAB><text or button:ok|cancel>")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="reaper-sandbox", description=__doc__)
    ap.add_argument("--version", action="version", version=f"reaper-sandbox {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="download a pinned, checksum-verified REAPER and extensions")
    s.add_argument("--reaper-version", default=setup_env.REAPER_VERSION)
    s.add_argument("--sha256", default=None, help="checksum for a non-default REAPER version")
    s.add_argument("--no-imgui", action="store_true", help="skip ReaImGui")
    s.add_argument("--apt", action="store_true", help="install missing system packages with apt (uses sudo)")

    sub.add_parser("doctor", help="check that everything a run needs is installed")

    j = sub.add_parser("jsfx", help="load a JSFX on a track, run audio, check it compiles, optionally screenshot it")
    j.add_argument("file")
    j.add_argument("--param", action="append", default=[], metavar="IDX=VALUE", help="set a parameter (repeatable)")
    j.add_argument("--duration", type=float, default=0.8, help="seconds of audio before sampling parameters")
    j.add_argument("--eval", default="", metavar="LUA", help="Lua file returning function(S, track, fx) with your own checks")
    j.add_argument("--shot", default="", metavar="NAME", help="screenshot the JSFX window as NAME.png")
    add_common(j)

    r = sub.add_parser("reascript", help="run a ReaScript (ReaImGui GUIs too) and catch errors, optionally screenshot it")
    r.add_argument("file")
    r.add_argument("--setup", default="", metavar="LUA", help="Lua file run before the script (create tracks, items...)")
    r.add_argument("--wait", type=float, default=1.2, help="seconds to let the script's loops run")
    r.add_argument("--shot", default="", metavar="NAME")
    r.add_argument("--shot-title", default="*", help="window title to capture (default: newest window)")
    add_common(r)

    c = sub.add_parser("script", help="run your own Lua harness (it receives the helper library S)")
    c.add_argument("file")
    add_common(c)

    t = sub.add_parser("test", help="run test files (each returns function(S)) across parallel REAPER instances")
    t.add_argument("paths", nargs="+", help="test files or folders (folders: every t_*.lua / test_*.lua)")
    t.add_argument("--jobs", "-j", type=int, default=1, help="parallel REAPER instances")
    t.add_argument("--filter", "-k", default="", help="only tests whose name contains this")
    add_common(t)
    return ap


def parse_env(items: list[str]) -> dict[str, str]:
    env = {}
    for item in items:
        if "=" not in item:
            raise SystemExit(f"--env must be KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        env[k] = v
    return env


def parse_params(items: list[str]) -> list[tuple[int, float]]:
    out = []
    for item in items:
        if "=" not in item:
            raise SystemExit(f"--param must be IDX=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        out.append((int(k), float(v)))
    return out


def collect_tests(paths: list[str], filt: str = "") -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(set(p.glob("t_*.lua")) | set(p.glob("test_*.lua")))
        elif p.suffix == ".lua":
            files.append(p)
        else:
            raise SystemExit(f"not a test file or folder: {p}")
    if filt:
        files = [f for f in files if filt in f.stem]
    return files


def shard(items: list, jobs: int) -> list[list]:
    jobs = max(1, min(jobs, len(items)))
    out: list[list] = [[] for _ in range(jobs)]
    for i, x in enumerate(items):
        out[i % jobs].append(x)
    return out


def config(args, startup_lua: str, installs, tag: str, label: str, default_timeout: float) -> sandbox.RunConfig:
    return sandbox.RunConfig(
        reaper_dir=Path(args.reaper_dir),
        plugins_dir=Path(args.plugins_dir),
        startup_lua=startup_lua,
        installs=installs,
        license_path=Path(args.license) if args.license else None,
        sample_rate=args.srate,
        block_size=args.block_size,
        timeout=args.timeout or default_timeout,
        screen=args.screen,
        shots_dir=Path(args.shots_dir) if args.shots_dir else None,
        sheet_name=args.sheet,
        keep=args.keep,
        env=parse_env(args.env),
        tag=tag,
        label=label,
        answers=Path(args.answers) if args.answers else None,
        record=[Path(r) for r in args.record],
        record_fps=args.fps,
    )


def report(outputs: list[dict], json_path: str = "") -> int:
    passed = failed = 0
    ok_runs = True
    for out in outputs:
        print(f"\n[{out['tag']}] status: {out['status']}")
        ok_runs &= out["status"] == "done"
        for c in out["result"].get("checks", []):
            ok = bool(c.get("ok"))
            passed += ok
            failed += not ok
            det = f"  -- {c['detail']}" if c.get("detail") else ""
            print(f"  {'PASS' if ok else 'FAIL'} {c.get('name')}{det}")
        for line in out["result"].get("log", []):
            print(f"  [log] {line}")
    print(f"\n[summary] {passed} passed, {failed} failed" + ("" if ok_runs else " (a run did not finish)"))
    if json_path:
        import json

        Path(json_path).write_text(json.dumps({"passed": passed, "failed": failed, "runs": outputs}, indent=2))
    return 0 if ok_runs and failed == 0 and passed > 0 else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return setup_env.setup(args.reaper_version, args.sha256, imgui=not args.no_imgui, apt=args.apt)
    if args.cmd == "doctor":
        return setup_env.doctor()

    lib = sandbox.LUA_DIR / "sandbox.lua"
    installs = [sandbox.parse_install(s) for s in args.install]
    for inst in installs:
        if not inst.src.exists():
            print(f"error: --install source not found: {inst.src}", file=sys.stderr)
            return 2

    if args.cmd in ("jsfx", "reascript", "script"):
        f = Path(args.file)
        if not f.exists():
            print(f"error: file not found: {f}", file=sys.stderr)
            return 2

    if args.cmd == "jsfx":
        installs.append(sandbox.Install(f, "Effects/SandboxTarget"))
        probe_name, probe_sections = "", []
        probed = sandbox.jsfx_probe_source(f.read_text(encoding="utf-8", errors="replace"))
        if probed is not None:
            probe_src, probe_sections = probed
            probe = Path(tempfile.mkdtemp(prefix="rs-probe-")) / f"{f.stem}.sandbox-probe.jsfx"
            probe.write_text(probe_src, encoding="utf-8")
            installs.append(sandbox.Install(probe, "Effects/SandboxTarget"))
            probe_name = f"SandboxTarget/{probe.name}"
        lua = runners.jsfx_harness(
            lib_path=lib, jsfx_name=f"SandboxTarget/{f.name}", params=parse_params(args.param),
            duration=args.duration, shot_name=args.shot,
            eval_lua=Path(args.eval).resolve() if args.eval else None, probe_name=probe_name, probe_sections=probe_sections,
            sliders=sandbox.jsfx_slider_count(f),
        )
        return report([sandbox.run(config(args, lua, installs, "jsfx", str(f), 90))], args.json)

    if args.cmd == "reascript":
        lua = runners.reascript_harness(
            lib_path=lib, script_path=f.resolve(), setup_path=Path(args.setup).resolve() if args.setup else None,
            wait_sec=args.wait, shot_name=args.shot, shot_title=args.shot_title,
        )
        return report([sandbox.run(config(args, lua, installs, "reascript", str(f), 90))], args.json)

    if args.cmd == "script":
        lua = runners.script_harness(lib_path=lib, script_path=f.resolve())
        return report([sandbox.run(config(args, lua, installs, "script", str(f), 120))], args.json)

    # test suite
    tests = collect_tests(args.paths, args.filter)
    if not tests:
        print("error: no test files found", file=sys.stderr)
        return 2
    shards = shard(tests, args.jobs)
    lua = runners.suite_harness(suite_lua=sandbox.LUA_DIR / "suite.lua")

    def one(i_files):
        i, files = i_files
        cfg = config(args, lua, installs, f"shard-{i}", ", ".join(p.stem for p in files), 60 + 60 * len(files))
        cfg.env["REAPER_SANDBOX_TESTS"] = "\n".join(str(p.resolve()) for p in files)
        return sandbox.run(cfg)

    with ThreadPoolExecutor(max_workers=len(shards)) as pool:
        outputs = list(pool.map(one, enumerate(shards, 1)))
    print(f"\n{len(tests)} test file(s) across {len(shards)} REAPER instance(s)")
    return report(outputs, args.json)


if __name__ == "__main__":
    sys.exit(main())
