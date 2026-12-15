"""reaper-sandbox: run REAPER headless from the command line: drive live sessions, run scripts, test plugins, render audio."""

from __future__ import annotations

import argparse
import signal
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, cli_session, runners, sandbox, setup_env


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--install", "-i", action="append", default=[], metavar="SRC[:DEST]",
                   help="copy a file or folder into REAPER's resource folder (repeatable), e.g. Effects/MyPlugin:Effects/MyPlugin")
    p.add_argument("--env", action="append", default=[], metavar="KEY[=VALUE]",
                   help="environment variable for REAPER (repeatable); KEY alone passes this shell's value. "
                        "REAPER sees nothing else from your environment besides PATH, locale, TZ, TMPDIR and user")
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
    ap = argparse.ArgumentParser(prog="reaper-sandbox", description=__doc__, epilog=cli_session.EXIT_CODES,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"reaper-sandbox {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    cli_session.add_parsers(sub)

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
    t.add_argument("--isolate", action="store_true", help="start fresh REAPER for each test file")
    t.add_argument("--filter", "-k", default="", help="only tests whose name contains this")
    add_common(t)
    a = sub.add_parser("audio", help="test signals, offline renders through REAPER, analysis and null tests")
    asub = a.add_subparsers(dest="audio_cmd", required=True)
    an = asub.add_parser("analyze", help="loudness, peaks, clipping, silence, DC offset of a WAV, as JSON")
    an.add_argument("file")
    an.add_argument("--spectrogram", default="", metavar="PNG")
    an.add_argument("--waveform", default="", metavar="PNG")
    sg = asub.add_parser("signal", help="write a test signal: sine, sweep, impulse, noise, pink, silence")
    sg.add_argument("kind")
    sg.add_argument("out")
    sg.add_argument("--seconds", type=float, default=2.0)
    sg.add_argument("--sr", type=int, default=48000)
    sg.add_argument("--level", type=float, default=-6.0, help="dBFS (default -6)")
    sg.add_argument("--freq", type=float, default=1000.0, help="sine frequency")
    sg.add_argument("--channels", type=int, default=2)
    nl = asub.add_parser("null", help="null test: subtract B from A; fails if the residual peak is above --threshold")
    nl.add_argument("a")
    nl.add_argument("b")
    nl.add_argument("--threshold", type=float, default=-90.0, help="dBFS (default -90)")
    rn = asub.add_parser("render", help="render audio through FX in a headless REAPER, then analyze it")
    src = rn.add_mutually_exclusive_group()
    src.add_argument("--input", default="", metavar="WAV", help="audio to process")
    src.add_argument("--signal", default="sweep", help="test signal to process when there is no --input (default sweep)")
    rn.add_argument("--seconds", type=float, default=2.0, help="test signal length")
    rn.add_argument("--jsfx", action="append", default=[], metavar="FILE", help="JSFX file to insert (repeatable, in order)")
    rn.add_argument("--fx", action="append", default=[], metavar="NAME", help="REAPER FX by name, e.g. ReaEQ (repeatable)")
    rn.add_argument("--param", action="append", default=[], metavar="FX:IDX=VALUE",
                    help="set a parameter on the FX at position FX (0 = first inserted), e.g. 0:0=6")
    rn.add_argument("--out", required=True, metavar="WAV")
    rn.add_argument("--reference", default="", metavar="WAV", help="null-test the render against this file")
    rn.add_argument("--threshold", type=float, default=-90.0)
    rn.add_argument("--tail", type=int, default=0, metavar="MS", help="render this much tail after the input")
    rn.add_argument("--float", action="store_true", help="render 32-bit float instead of 24-bit")
    rn.add_argument("--spectrogram", default="", metavar="PNG")
    rn.add_argument("--waveform", default="", metavar="PNG")
    add_common(rn)
    return ap


def parse_fx_params(items: list[str]) -> list[tuple[int, int, float]]:
    out = []
    for item in items:
        try:
            left, v = item.split("=", 1)
            fi, p = left.split(":", 1)
            out.append((int(fi), int(p), float(v)))
        except ValueError:
            raise SystemExit(f"--param must be FX:IDX=VALUE, got {item!r}")
    return out


def audio_main(args) -> int:
    import json

    from . import audio

    def pictures(wav: Path, res: dict) -> None:
        for kind in ("spectrogram", "waveform"):
            dest = getattr(args, kind, "")
            if dest:
                res[kind] = {"file": dest, "status": audio.picture(wav, dest, kind)}

    if args.audio_cmd == "signal":
        x = audio.signal(args.kind, args.seconds, args.sr, args.level, args.freq, args.channels)
        audio.write_wav(args.out, x, args.sr)
        print(json.dumps({"file": args.out, **audio.analyze(x, args.sr)}, indent=2))
        return 0
    if args.audio_cmd == "analyze":
        res = audio.analyze_file(args.file)
        pictures(Path(args.file), res)
        print(json.dumps(res, indent=2))
        return 0
    if args.audio_cmd == "null":
        a, _ = audio.read_wav(args.a)
        b, _ = audio.read_wav(args.b)
        res = audio.null_test(a, b, args.threshold)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1

    # render
    tmp = Path(tempfile.mkdtemp(prefix="rs-audio-"))
    if args.input:
        inp = Path(args.input).resolve()
        if not inp.exists():
            print(f"error: file not found: {inp}", file=sys.stderr)
            return 2
    else:
        inp = audio.write_wav(tmp / f"{args.signal}.wav", audio.signal(args.signal, args.seconds, 48000, -6.0, channels=2), 48000)
    _, in_sr = audio.read_wav(inp)
    args.srate = in_sr  # run and render at the input's rate, so nothing is resampled
    installs = [sandbox.parse_install(s) for s in args.install]
    fx = []
    for j in map(Path, args.jsfx):
        if not j.exists():
            print(f"error: file not found: {j}", file=sys.stderr)
            return 2
        installs.append(sandbox.Install(j, "Effects/SandboxTarget"))
        fx.append(f"JS:SandboxTarget/{j.name}")
    fx += args.fx
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    lua = runners.render_harness(lib_path=sandbox.LUA_DIR / "sandbox.lua", input_wav=inp, fx=fx,
                                 params=parse_fx_params(args.param), out_wav=out, srate=in_sr, tail_ms=args.tail,
                                 float_out=args.float)
    rc = report([sandbox.run(config(args, lua, installs, "render", ", ".join(fx) or "dry", 120))], args.json)
    if not out.exists():
        print(f"error: no render at {out}", file=sys.stderr)
        return 1
    res = {"input": audio.analyze_file(inp), "output": audio.analyze_file(out)}
    pictures(out, res["output"])
    if args.reference:
        a, _ = audio.read_wav(out)
        b, _ = audio.read_wav(args.reference)
        res["null_test"] = audio.null_test(a, b, args.threshold)
        rc = rc or (0 if res["null_test"]["passed"] else 1)
    print(json.dumps(res, indent=2))
    return rc


def parse_env(items: list[str]) -> dict[str, str]:
    try:
        return cli_session.parse_env(items)
    except cli_session.CliError as e:
        raise SystemExit(f"error: {e}") from None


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


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # a CI cancel (SIGTERM) or a closed terminal (SIGHUP) cleans up like Ctrl-C: REAPER and its display are stopped
    # and temp folders removed. A second Ctrl-C while stopping kills REAPER without waiting.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _interrupt)
    try:
        return dispatch(args)
    except KeyboardInterrupt:
        sandbox.stop_all()
        print("interrupted", file=sys.stderr)
        return cli_session.INTERRUPTED


def dispatch(args) -> int:
    if cli_session.handles(args.cmd):
        return cli_session.run(args)
    if args.cmd == "setup":
        return setup_env.setup(args.reaper_version, args.sha256, imgui=not args.no_imgui, apt=args.apt)
    if args.cmd == "doctor":
        return setup_env.doctor()
    if args.cmd == "audio" and args.audio_cmd != "render":
        return audio_main(args)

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

    if args.cmd == "audio":
        return audio_main(args)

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
    shards = [[test] for test in tests] if args.isolate else shard(tests, args.jobs)
    workers = min(len(shards), max(1, args.jobs))
    lua = runners.suite_harness(suite_lua=sandbox.LUA_DIR / "suite.lua")

    def one(i_files):
        i, files = i_files
        cfg = config(args, lua, installs, f"shard-{i}", ", ".join(p.stem for p in files), 60 + 60 * len(files))
        # Multiple processes can request the same filename. Keep their artifacts separate.
        if len(shards) > 1:
            if cfg.shots_dir:
                cfg.shots_dir = cfg.shots_dir / cfg.tag
            cfg.record = [p.with_name(f"{p.stem}-{cfg.tag}{p.suffix}") for p in cfg.record]
        cfg.env["REAPER_SANDBOX_TESTS"] = "\n".join(str(p.resolve()) for p in files)
        return sandbox.run(cfg)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            outputs = list(pool.map(one, enumerate(shards, 1)))
        except KeyboardInterrupt:
            sandbox.stop_all()  # the workers see REAPER gone and return, so the pool can close
            raise
    print(f"\n{len(tests)} test file(s) across {len(shards)} REAPER instance(s)")
    return report(outputs, args.json)


if __name__ == "__main__":
    sys.exit(main())
