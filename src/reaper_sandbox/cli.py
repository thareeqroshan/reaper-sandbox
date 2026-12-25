"""Run a private REAPER on Windows x64 or Linux x86_64: edit sessions, test plugins and render audio."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, backend, cli_session, runners, sandbox, setup_env


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--install", "-i", action="append", default=[], metavar="SRC[:DEST]",
                   help="copy a file or folder into REAPER's resource folder (repeatable), e.g. Effects/MyPlugin:Effects/MyPlugin")
    p.add_argument("--env", action="append", default=[], metavar="KEY[=VALUE]",
                   help="environment variable for REAPER (repeatable); KEY alone passes this shell's value. "
                        "REAPER sees nothing else from your environment besides PATH, locale, TZ, TMPDIR and user")
    p.add_argument("--shots-dir", default="shots", help="where screenshots go (default: ./shots)")
    p.add_argument("--sheet", default="", metavar="NAME", help="tile all screenshots into NAME.png (FFmpeg on Windows)")
    p.add_argument("--timeout", type=float, default=0, help="seconds before a run is stopped")
    p.add_argument("--srate", type=int, default=44100)
    p.add_argument("--block-size", type=int, default=1024)
    p.add_argument("--screen", default="1280x900x24", help="virtual screen size, WxHxDEPTH")
    cli_session.show_arg(p)
    p.add_argument("--reaper-dir", default=str(setup_env.REAPER_DIR), help="Linux only: override the REAPER folder")
    p.add_argument("--plugins-dir", default=str(setup_env.PLUGINS_DIR), help="Linux only: override the extensions folder")
    p.add_argument("--license", default=str(setup_env.LICENSE_PATH), help="optional license (custom path on Linux only)")
    p.add_argument("--keep", action="store_true", help="keep the temp REAPER folder for inspection")
    p.add_argument("--json", nargs="?", const="-", default="", metavar="FILE",
                   help="print the results as JSON on stdout (the readable report goes to stderr). "
                        "--json FILE.json writes them to a file instead, as before")
    p.add_argument("--record", action="append", default=[], metavar="FILE",
                   help="record the virtual screen to FILE, .mp4 or .gif (repeatable); S.caption() text is burned in. Needs ffmpeg")
    p.add_argument("--fps", type=int, default=15, help="frames per second for --record")
    p.add_argument("--answers", default="", metavar="FILE",
                   help="dialog answers, one per line: <title substring><TAB><text or button:ok|cancel>")


COMPLETION_HELP = """print a shell completion script for bash, zsh or fish

examples:
  reaper-sandbox completion bash > ~/.local/share/bash-completion/completions/reaper-sandbox
  reaper-sandbox completion zsh > ~/.zfunc/_reaper-sandbox      # with fpath+=(~/.zfunc) before compinit
  reaper-sandbox completion fish > ~/.config/fish/completions/reaper-sandbox.fish
  eval "$(reaper-sandbox completion bash)"                      # just this shell

Open a new shell afterwards. Commands, options and choices complete; session names complete after
`session stop`, `session use` and --session."""


TEST_HELP = """run test files across parallel REAPER instances

examples:
  reaper-sandbox test tests/                  # every t_*.lua and test_*.lua in tests/
  reaper-sandbox test tests/ -j auto -x       # one REAPER per core, stop at the first failure
  reaper-sandbox test tests/ --lf             # only what failed last time
  reaper-sandbox test tests/ --junit report.xml

A test file returns function(S). Inside it: S.check(name, ok, detail) records a check, S.skip(reason) skips the
test, S.xfail(reason) marks it as expected to fail. Each failed test leaves its project (.rpp), a screenshot,
its log and the command to rerun it in test-results/<test>/. Files a test writes (S.render's renders) go there
too, and a Markdown summary goes to test-results/summary.md (and to the job summary on GitHub Actions).

Checks for projects and renders: local C = S.use("checks"), then C.mix{project = "song.rpp", snapshot = true},
C.loudness(file, {min = -16, max = -12}), C.true_peak(file, {max = -1}) and more. Snapshots are compared
with `reaper-sandbox audio snapshot`; -u accepts the changes."""


SNAPSHOT_HELP = """compare a WAV with its snapshot: how far it drifted and where (-u writes it)

examples:
  reaper-sandbox audio snapshot mix.wav snapshots/mix.json        # compare (writes it the first time)
  reaper-sandbox audio snapshot mix.wav snapshots/mix.json -u     # accept the new render
  reaper-sandbox audio snapshot mix.wav snapshots/mix.json --tolerance 1

A snapshot is a small JSON file to commit instead of the audio: overall loudness and peaks, a hash of the
samples, and one line per second with its loudness, left/right balance and six band levels. A render that moved
more than --tolerance anywhere fails (exit 1) and says where, e.g. "0:32-0:45 low (60-250 Hz) +3.1 dB".
A missing snapshot is written and passes, except under CI (when $CI is set), where it fails."""


def jobs_arg(value: str) -> int:
    if value == "auto":
        return os.cpu_count() or 1
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a number or 'auto', got {value!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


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
    s.add_argument("--apt", action="store_true", help="Linux only: install missing packages with apt (uses sudo)")
    s.add_argument("--from", dest="archive", default=None, metavar="FILE",
                   help="use an official Windows installer or Linux archive downloaded elsewhere (checked against the pinned "
                        "SHA-256), for networks that block www.reaper.fm")

    sub.add_parser("doctor", help="check that everything a run needs is installed")

    co = sub.add_parser("completion", help="print a shell completion script for bash, zsh or fish",
                        description=COMPLETION_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    co.add_argument("shell", choices=["bash", "zsh", "fish"])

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

    t = sub.add_parser("test", help="run test files (each returns function(S)) across parallel REAPER instances",
                       description=TEST_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    t.add_argument("paths", nargs="+", help="test files or folders (folders: every t_*.lua / test_*.lua)")
    t.add_argument("--jobs", "-j", type=jobs_arg, default=1, metavar="N|auto",
                   help="parallel REAPER instances (auto: one per CPU core)")
    t.add_argument("--isolate", action="store_true", help="start fresh REAPER for each test file")
    t.add_argument("--filter", "-k", default="", help="only tests whose name contains this")
    t.add_argument("--exitfirst", "-x", action="store_true", help="stop at the first failing test")
    t.add_argument("--last-failed", "--lf", action="store_true",
                   help="run only the tests that failed last time (all of them if none did)")
    t.add_argument("--junit", default="", metavar="FILE.xml", help="also write a JUnit XML report for CI")
    t.add_argument("--trace-dir", default="test-results", metavar="DIR",
                   help="where each failed test's project, screenshot, log and rerun command go (default: test-results)")
    t.add_argument("--no-trace", action="store_true", help="do not save failure traces")
    t.add_argument("--update-snapshots", "-u", action="store_true",
                   help="write or accept every snapshot the tests compare against, instead of failing on a change")
    t.add_argument("--verbose", "-v", action="store_true", help="show every check and log line, not only failures")
    add_common(t)
    a = sub.add_parser("audio", help="test signals, offline renders through REAPER, analysis and null tests")
    asub = a.add_subparsers(dest="audio_cmd", required=True)
    an = asub.add_parser("analyze", help="loudness, peaks, clipping, silence, DC offset of a WAV, as JSON")
    an.add_argument("--json", nargs="?", const="-", default="", metavar="FILE",
                    help="JSON is always printed on stdout; --json FILE.json also writes it to a file")
    an.add_argument("file")
    an.add_argument("--spectrogram", default="", metavar="PNG")
    an.add_argument("--waveform", default="", metavar="PNG")
    sg = asub.add_parser("signal", help="write a test signal: sine, sweep, impulse, noise, pink, silence")
    sg.add_argument("--json", nargs="?", const="-", default="", metavar="FILE",
                    help="JSON is always printed on stdout; --json FILE.json also writes it to a file")
    sg.add_argument("kind")
    sg.add_argument("out")
    sg.add_argument("--seconds", type=float, default=2.0)
    sg.add_argument("--sr", type=int, default=48000)
    sg.add_argument("--level", type=float, default=-6.0, help="dBFS (default -6)")
    sg.add_argument("--freq", type=float, default=1000.0, help="sine frequency")
    sg.add_argument("--channels", type=int, default=2)
    nl = asub.add_parser("null", help="null test: subtract B from A; fails if the residual peak is above --threshold")
    nl.add_argument("--json", nargs="?", const="-", default="", metavar="FILE",
                    help="JSON is always printed on stdout; --json FILE.json also writes it to a file")
    nl.add_argument("a")
    nl.add_argument("b")
    nl.add_argument("--threshold", type=float, default=-90.0, help="dBFS (default -90)")
    sn = asub.add_parser("snapshot", help="compare a WAV with its snapshot: how far it drifted and where (-u writes it)",
                         description=SNAPSHOT_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    sn.add_argument("--json", nargs="?", const="-", default="", metavar="FILE",
                    help="JSON is always printed on stdout; --json FILE.json also writes it to a file")
    sn.add_argument("file", metavar="FILE.wav")
    sn.add_argument("snapshot", metavar="SNAPSHOT.json")
    sn.add_argument("--update", "-u", action="store_true", help="write the snapshot from FILE.wav (accept a change)")
    sn.add_argument("--tolerance", type=float, default=0.5, metavar="DB",
                    help="largest change allowed in any second's loudness, balance or band level (default 0.5 dB)")
    sn.add_argument("--floor", type=float, default=-60.0, metavar="DB",
                    help="ignore levels below this in both renders, as noise (default -60 dB)")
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
            raise cli_session.CliError(f"--param must be FX:IDX=VALUE, got {item!r}", cli_session.USAGE) from None
    return out


def _wav(path: str):
    """Read a WAV for the audio commands; a missing or unreadable file is a usage error."""
    from . import audio

    try:
        return audio.read_wav(path)
    except FileNotFoundError:
        raise cli_session.CliError(f"file not found: {path}", cli_session.USAGE) from None
    except (ValueError, OSError) as e:
        raise cli_session.CliError(f"cannot read {path}: {e}", cli_session.USAGE) from None


def _emit_audio(args, kind: str, data: dict) -> None:
    """Audio commands always print JSON on stdout; --json FILE also writes it to FILE."""
    import json

    text = json.dumps({"schema": f"reaper-sandbox/audio-{kind}/v{cli_session.JSON_SCHEMA}", **data}, indent=2)
    print(text)
    if getattr(args, "json", "") not in ("", "-") and kind != "render":
        Path(args.json).write_text(text)


def audio_main(args) -> int:
    from . import audio

    def pictures(wav: Path, res: dict) -> None:
        for kind in ("spectrogram", "waveform"):
            dest = getattr(args, kind, "")
            if dest:
                res[kind] = {"file": dest, "status": audio.picture(wav, dest, kind)}

    if args.audio_cmd == "signal":
        try:
            x = audio.signal(args.kind, args.seconds, args.sr, args.level, args.freq, args.channels)
        except ValueError as e:
            raise cli_session.CliError(str(e), cli_session.USAGE) from None
        audio.write_wav(args.out, x, args.sr)
        _emit_audio(args, "signal", {"file": args.out, **audio.analyze(x, args.sr)})
        return cli_session.OK
    if args.audio_cmd == "analyze":
        x, sr = _wav(args.file)
        res = {"file": args.file, **audio.analyze(x, sr)}
        pictures(Path(args.file), res)
        _emit_audio(args, "analyze", res)
        return cli_session.OK
    if args.audio_cmd == "null":
        a, _ = _wav(args.a)
        b, _ = _wav(args.b)
        res = audio.null_test(a, b, args.threshold)
        _emit_audio(args, "null", res)
        return cli_session.OK if res["passed"] else cli_session.CHECKS_FAILED

    if args.audio_cmd == "snapshot":
        return snapshot_main(args)

    # render: the analysis JSON goes to stdout, the run report to stderr
    tmp = Path(tempfile.mkdtemp(prefix="rs-audio-"))
    try:
        if args.input:
            inp = Path(args.input).resolve()
            _, in_sr = _wav(str(inp))
        else:
            try:
                sig = audio.signal(args.signal, args.seconds, 48000, -6.0, channels=2)
            except ValueError as e:
                raise cli_session.CliError(str(e), cli_session.USAGE) from None
            inp, in_sr = audio.write_wav(tmp / f"{args.signal}.wav", sig, 48000), 48000
        args.srate = in_sr  # run and render at the input's rate, so nothing is resampled
        installs = cli_session.parse_installs(args.install)
        fx = []
        for j in map(Path, args.jsfx):
            if not j.exists():
                raise cli_session.CliError(f"file not found: {j}", cli_session.USAGE)
            installs.append(sandbox.Install(j, "Effects/SandboxTarget"))
            fx.append(f"JS:SandboxTarget/{j.name}")
        fx += args.fx
        if args.reference:
            _wav(args.reference)
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        lua = runners.render_harness(lib_path=sandbox.LUA_DIR / "sandbox.lua", input_wav=inp, fx=fx,
                                     params=parse_fx_params(args.param), out_wav=out, srate=in_sr, tail_ms=args.tail,
                                     float_out=args.float)
        t0 = time.monotonic()
        run_json = args.json if args.json != "-" else ""
        rc = report([sandbox.run(config(args, lua, installs, "render", ", ".join(fx) or "dry", 120))], run_json,
                    "audio render", time.monotonic() - t0, human=sys.stderr)
        if not out.exists():
            cli_session.err(f"error: no render at {out}")
            return rc or cli_session.CHECKS_FAILED
        res = {"input": audio.analyze_file(inp), "output": audio.analyze_file(out)}
        pictures(out, res["output"])
        if args.reference:
            a, _ = audio.read_wav(out)
            b, _ = audio.read_wav(args.reference)
            res["null_test"] = audio.null_test(a, b, args.threshold)
            rc = rc or (cli_session.OK if res["null_test"]["passed"] else cli_session.CHECKS_FAILED)
        _emit_audio(args, "render", {"ok": rc == 0, "exit_code": rc, "file": str(out), **res})
        return rc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def snapshot_main(args) -> int:
    from . import fingerprint

    x, sr = _wav(args.file)
    fp = fingerprint.fingerprint(x, sr)
    snap = Path(args.snapshot)
    try:  # say paths as the user would type them
        shown = os.path.relpath(snap)
        shown = str(snap) if shown.startswith("..") else shown
    except ValueError:
        shown = str(snap)
    res: dict = {"file": args.file, "snapshot": str(snap)}
    old = None
    if snap.exists():
        try:
            old = fingerprint.load(snap)
        except (ValueError, OSError) as e:
            raise cli_session.CliError(f"cannot read snapshot {snap}: {e}", cli_session.USAGE) from None
    if old is None and not args.update and os.environ.get("CI"):
        res.update(ok=False, status="missing", summary=f"no snapshot yet ({shown})")
        _emit_audio(args, "compare", res)
        cli_session.err(f"FAIL {args.file}: no snapshot yet ({shown})")
        cli_session.err("  hint: under CI a missing snapshot fails; write it with --update and commit it")
        return cli_session.CHECKS_FAILED
    if old is None:
        fingerprint.save(fp, snap)
        res.update(ok=True, status="written", summary=f"wrote {shown}")
    else:
        res.update(fingerprint.compare(old, fp, args.tolerance, args.floor))
        if args.update and res["status"] != "identical":
            fingerprint.save(fp, snap)
            res.update(ok=True, status="updated", summary=f"updated {shown} (was: {res['summary']})")
    _emit_audio(args, "compare", res)
    mark = "ok  " if res["ok"] else "FAIL"
    cli_session.err(f"{mark} {args.file}: {res['summary']}")
    if not res["ok"]:
        cli_session.err("  hint: if the change is intended, accept it with --update")
    return cli_session.OK if res["ok"] else cli_session.CHECKS_FAILED


parse_env = cli_session.parse_env


def parse_params(items: list[str]) -> list[tuple[int, float]]:
    out = []
    for item in items:
        try:
            k, v = item.split("=", 1)
            out.append((int(k), float(v)))
        except ValueError:
            raise cli_session.CliError(f"--param must be IDX=VALUE, got {item!r}", cli_session.USAGE) from None
    return out


def collect_tests(paths: list[str], filt: str = "") -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(set(p.glob("t_*.lua")) | set(p.glob("test_*.lua")))
        elif p.suffix == ".lua":
            files.append(p)
        else:
            raise cli_session.CliError(f"not a test file or folder: {p}", cli_session.USAGE)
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
        show=args.show,
    )


def exit_code(outputs: list[dict], command: str = "") -> int:
    """The exit code for one or more runs, by the fixed table in --help (worst problem wins):
    a run that timed out (4), REAPER that exited or never started (3), a Lua error (5), a failed check (1),
    no checks at all (1), else 0. For `test`, a test that raised is a failed test (1), as in pytest."""
    statuses = [o["status"] for o in outputs]
    if "timeout" in statuses:
        return cli_session.TIMEOUT
    if any(st != "done" for st in statuses):
        return cli_session.ENVIRONMENT
    checks = [c for o in outputs for c in o["result"].get("checks", [])]
    if command != "test" and any(e.get("kind") == "lua" for o in outputs for e in o["result"].get("errors") or []):
        return cli_session.SCRIPT_ERROR
    if not checks or not all(c.get("ok") for c in checks):
        return cli_session.CHECKS_FAILED
    return cli_session.OK


def report(outputs: list[dict], json_path: str = "", command: str = "", seconds: float | None = None,
           human=None) -> int:
    """Print the runs' checks and logs and return the exit code. json_path "-" prints JSON on stdout and the
    readable report on stderr; any other path also writes the JSON there."""
    import json

    out_stream = human or (sys.stderr if json_path == "-" else sys.stdout)
    passed = failed = 0
    for out in outputs:
        print(f"\n[{out['tag']}] status: {out['status']}", file=out_stream)
        for c in out["result"].get("checks", []):
            ok = bool(c.get("ok"))
            passed += ok
            failed += not ok
            det = f"  -- {c['detail']}" if c.get("detail") else ""
            print(f"  {'PASS' if ok else 'FAIL'} {c.get('name')}{det}", file=out_stream)
        for line in out["result"].get("log", []):
            print(f"  [log] {line}", file=out_stream)
    rc = exit_code(outputs, command)
    unfinished = any(o["status"] != "done" for o in outputs)
    print(f"\n[summary] {passed} passed, {failed} failed" + (" (a run did not finish)" if unfinished else "")
          + ("" if passed or failed or unfinished else " (no checks ran)"), file=out_stream)
    if json_path:
        data = {"schema": f"reaper-sandbox/run/v{cli_session.JSON_SCHEMA}", "command": command, "ok": rc == 0,
                "exit_code": rc, "passed": passed, "failed": failed, "runs": outputs}
        if seconds is not None:
            data["seconds"] = round(seconds, 2)
        text = json.dumps(data, indent=2)
        if json_path == "-":
            print(text)
        else:
            Path(json_path).write_text(text)
    return rc


def _interrupt(signum, frame):
    raise KeyboardInterrupt


# Commands whose --json takes an optional FILE (the older one-shot commands, which wrote JSON to a file).
OPTIONAL_JSON_FILE = {"jsfx", "reascript", "script", "test", "audio"}


def fix_json_flag(argv: list[str]) -> list[str]:
    """`--json` followed by anything but a FILE.json means JSON on stdout, so `jsfx --json fx.jsfx` keeps fx.jsfx
    as the input file. `--json out.json` and `--json=out.json` still write a file, as in 0.1."""
    cmd = next((a for a in argv if not a.startswith("-")), None)
    if cmd not in OPTIONAL_JSON_FILE:
        return argv
    out = []
    for i, a in enumerate(argv):
        out.append(a)
        if a == "--json":
            nxt = argv[i + 1] if i + 1 < len(argv) else None
            if nxt is None or nxt.startswith("-") or not nxt.lower().endswith(".json"):
                out.append("-")
    return out


def configure_stdio() -> None:
    """Keep redirected Windows CLI input and output in UTF-8, including the quick launcher."""
    if os.name == "nt":
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        configure_stdio()
    argv = sys.argv[1:] if argv is None else list(argv)
    args = build_parser().parse_args(fix_json_flag(argv))
    # a CI cancel (SIGTERM) or a closed terminal (SIGHUP) cleans up like Ctrl-C: REAPER and its display are stopped
    # and temp folders removed. A second Ctrl-C while stopping kills REAPER without waiting.
    signal.signal(signal.SIGTERM, _interrupt)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _interrupt)
    try:
        return dispatch(args)
    except cli_session.CliError as e:
        cli_session.err(f"error: {e}")
        if e.hint:
            cli_session.err(f"  hint: {e.hint}")
        return e.code
    except OSError as e:
        cli_session.err(f"error: {e}")
        return cli_session.ENVIRONMENT
    except KeyboardInterrupt:
        sandbox.stop_all()
        cli_session.err("interrupted")
        return cli_session.INTERRUPTED


def _existing_file(path: str) -> Path:
    f = Path(path)
    if not f.exists():
        raise cli_session.CliError(f"file not found: {f}", cli_session.USAGE)
    return f


def dispatch(args) -> int:
    if getattr(args, "show", False) and os.name != "nt":
        raise cli_session.CliError("--show is only available on Windows", cli_session.USAGE)
    if cli_session.handles(args.cmd):
        return cli_session.run(args)
    if args.cmd == "setup":
        archive = _existing_file(args.archive) if args.archive else None
        try:
            return setup_env.setup(args.reaper_version, args.sha256, imgui=not args.no_imgui, apt=args.apt,
                                   archive=archive)
        except setup_env.DownloadError as e:
            raise cli_session.CliError(str(e), cli_session.ENVIRONMENT, e.hint) from None
        except ValueError as e:  # checksum mismatch, or --from without a known checksum
            raise cli_session.CliError(str(e), cli_session.USAGE if args.archive else cli_session.ENVIRONMENT) from None
        except (OSError, subprocess.SubprocessError) as e:
            raise cli_session.CliError(f"could not install REAPER: {e}", cli_session.ENVIRONMENT) from None
    if args.cmd == "completion":
        from . import completion

        sys.stdout.write(completion.SHELLS[args.shell](build_parser()))
        return cli_session.OK
    if args.cmd == "doctor":
        return cli_session.OK if setup_env.doctor() == 0 else cli_session.ENVIRONMENT
    if args.cmd == "audio":
        return audio_main(args)
    if os.name != "nt" and not (Path(args.reaper_dir) / backend.EXE).is_file():
        raise cli_session.CliError(f"REAPER is not installed (looked in {args.reaper_dir})", cli_session.ENVIRONMENT,
                                   "install it with: reaper-sandbox setup")

    lib = sandbox.LUA_DIR / "sandbox.lua"
    installs = cli_session.parse_installs(args.install)
    t0 = time.monotonic()

    def finish(outputs: list[dict]) -> int:
        return report(outputs, args.json, args.cmd, time.monotonic() - t0)

    if args.cmd == "jsfx":
        f = _existing_file(args.file)
        params = parse_params(args.param)
        installs.append(sandbox.Install(f, "Effects/SandboxTarget"))
        probe_name, probe_sections = "", []
        probed = sandbox.jsfx_probe_source(f.read_text(encoding="utf-8", errors="replace"))
        probe_dir = Path(tempfile.mkdtemp(prefix="rs-probe-"))
        try:
            if probed is not None:
                probe_src, probe_sections = probed
                probe = probe_dir / f"{f.stem}.sandbox-probe.jsfx"
                probe.write_text(probe_src, encoding="utf-8")
                installs.append(sandbox.Install(probe, "Effects/SandboxTarget"))
                probe_name = f"SandboxTarget/{probe.name}"
            lua = runners.jsfx_harness(
                lib_path=lib, jsfx_name=f"SandboxTarget/{f.name}", params=params,
                duration=args.duration, shot_name=args.shot,
                eval_lua=Path(args.eval).resolve() if args.eval else None, probe_name=probe_name,
                probe_sections=probe_sections, sliders=sandbox.jsfx_slider_count(f),
            )
            return finish([sandbox.run(config(args, lua, installs, "jsfx", str(f), 90))])
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)

    if args.cmd == "reascript":
        f = _existing_file(args.file)
        lua = runners.reascript_harness(
            lib_path=lib, script_path=f.resolve(), setup_path=Path(args.setup).resolve() if args.setup else None,
            wait_sec=args.wait, shot_name=args.shot, shot_title=args.shot_title,
        )
        return finish([sandbox.run(config(args, lua, installs, "reascript", str(f), 90))])

    if args.cmd == "script":
        f = _existing_file(args.file)
        lua = runners.script_harness(lib_path=lib, script_path=f.resolve())
        return finish([sandbox.run(config(args, lua, installs, "script", str(f), 120))])

    return run_tests(args, installs, t0)


def run_tests(args, installs: list[sandbox.Install], t0: float) -> int:
    from . import harness

    tests = collect_tests(args.paths, args.filter)
    if not tests:
        raise cli_session.CliError("no test files found", cli_session.USAGE,
                                   "test files are named t_*.lua or test_*.lua and return function(S)")
    if args.last_failed:
        last = harness.read_lastfailed()
        chosen = [t for t in tests if str(t.resolve()) in last]
        cli_session.err(f"--lf: {len(chosen)} test(s) failed last time" + ("" if chosen else "; running all"))
        tests = chosen or tests
    shards = [[test] for test in tests] if args.isolate else shard(tests, args.jobs)
    workers = min(len(shards), max(1, args.jobs))
    lua = runners.suite_harness(suite_lua=sandbox.LUA_DIR / "suite.lua")
    env = parse_env(args.env)
    trace_dir = Path(args.trace_dir).resolve()
    for test in tests:  # each test starts with an empty results folder
        shutil.rmtree(trace_dir / test.stem, ignore_errors=True)
    env["REAPER_SANDBOX_RESULTS"] = str(trace_dir)
    env["REAPER_SANDBOX_CWD"] = os.getcwd()
    if args.update_snapshots:
        env["REAPER_SANDBOX_UPDATE_SNAPSHOTS"] = "1"
    if os.environ.get("CI"):  # under CI a missing snapshot fails instead of being written
        env.setdefault("CI", os.environ["CI"])
    stop = threading.Event()

    def one(i_files):
        i, files = i_files
        resolved = [str(p.resolve()) for p in files]
        if stop.is_set():  # -x and something already failed: these never run
            return {"tag": f"shard-{i}", "status": "done", "result": {"checks": [], "log": [], "tests": []},
                    "files": resolved}
        cfg = config(args, lua, installs, f"shard-{i}", ", ".join(p.stem for p in files), 60 + 60 * len(files))
        cfg.env = dict(env)
        # Multiple processes can request the same filename. Keep their artifacts separate.
        if len(shards) > 1:
            if cfg.shots_dir:
                cfg.shots_dir = cfg.shots_dir / cfg.tag
            cfg.record = [p.with_name(f"{p.stem}-{cfg.tag}{p.suffix}") for p in cfg.record]
        cfg.env["REAPER_SANDBOX_TESTS"] = "\n".join(resolved)
        cfg.env["REAPER_SANDBOX_TRACE"] = "0" if args.no_trace else "1"
        cfg.env["REAPER_SANDBOX_EXITFIRST"] = "1" if args.exitfirst else "0"
        out = sandbox.run(cfg)
        out["files"] = resolved
        if args.exitfirst and any(t["status"] in harness.FAILED for t in harness.tests_of([out], True)):
            stop.set()
        return out

    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            outputs = list(pool.map(one, enumerate(shards, 1)))
        except KeyboardInterrupt:
            sandbox.stop_all()  # the workers see REAPER gone and return, so the pool can close
            raise
    secs = time.monotonic() - t0
    results = harness.tests_of(outputs, args.exitfirst)
    traces = {} if args.no_trace else harness.save_traces(outputs, results, Path(args.trace_dir), "reaper-sandbox test")
    harness.write_lastfailed(results)
    if args.junit:
        Path(args.junit).parent.mkdir(parents=True, exist_ok=True)
        Path(args.junit).write_text(harness.junit_xml(results, secs), encoding="utf-8")

    statuses = [o["status"] for o in outputs]
    if "timeout" in statuses:
        rc = cli_session.TIMEOUT
    elif any(st != "done" for st in statuses):
        rc = cli_session.ENVIRONMENT
    elif any(t["status"] in harness.FAILED for t in results):
        rc = cli_session.CHECKS_FAILED
    else:
        rc = cli_session.OK

    human = sys.stderr if args.json == "-" else sys.stdout
    marks = {"passed": "PASS", "failed": "FAIL", "error": "ERROR", "skipped": "SKIP", "xfailed": "XFAIL",
             "xpassed": "XPASS"}
    for o in outputs:
        if o["status"] != "done":
            human.write(f"[{o['tag']}] {o['status']}\n")
    for t in results:
        why = f": {t['reason']}" if t["reason"] else ""
        human.write(f"{marks.get(t['status'], t['status'].upper()):<5} {t['name']}{why}  ({t['seconds']:.2f} s)\n")
        show_all = args.verbose or t["status"] in harness.FAILED
        for c in t["checks"]:
            if show_all and (args.verbose or not c.get("ok")):
                det = f"  -- {c['detail']}" if c.get("detail") else ""
                human.write(f"      {'PASS' if c.get('ok') else 'FAIL'} {c.get('name')}{det}\n")
        if show_all:
            for line in t["log"]:
                human.write(f"      [log] {line}\n")
        if t["name"] in traces:
            human.write(f"      trace: {traces[t['name']]}/\n")
    human.write(f"\n{harness.summary(results, secs)} ({len(shards)} REAPER instance{'s' if len(shards) != 1 else ''})\n")
    if args.exitfirst and len(results) < len(tests):
        human.write(f"stopped at the first failure (-x): {len(tests) - len(results)} test(s) not run\n")
    snaps = harness.snapshot_counts(results)
    if snaps:
        order = ("written", "updated", "changed", "missing")
        human.write("snapshots: " + ", ".join(f"{snaps[k]} {k}" for k in order if snaps.get(k)) +
                    (", " if any(snaps.get(k) for k in order) else "") + f"{snaps.get('unchanged', 0)} unchanged\n")
        if snaps.get("written") or snaps.get("updated"):
            human.write("commit the snapshot files so CI compares against them\n")
        if snaps.get("changed") or snaps.get("missing"):
            human.write("accept intended changes: reaper-sandbox test " + " ".join(args.paths) + " -u\n")
    if any(t["status"] in harness.FAILED for t in results):
        human.write("rerun the failures: reaper-sandbox test " + " ".join(args.paths) + " --lf\n")
    human.flush()
    write_summary(harness.markdown(results, secs, "reaper-sandbox test " + " ".join(args.paths)),
                  None if args.no_trace else trace_dir)

    if args.json:
        import json

        c = harness.counts(results)
        data = {"schema": f"reaper-sandbox/run/v{cli_session.JSON_SCHEMA}", "command": "test", "ok": rc == 0,
                "exit_code": rc, "passed": sum(1 for o in outputs for ch in o["result"].get("checks", []) if ch.get("ok")),
                "failed": sum(1 for o in outputs for ch in o["result"].get("checks", []) if not ch.get("ok")),
                "tests": [{k: v for k, v in t.items()} for t in results], "summary": c,
                "seconds": round(secs, 2), "runs": outputs}
        text = json.dumps(data, indent=2)
        if args.json == "-":
            print(text)
        else:
            Path(args.json).write_text(text)
    return rc


def write_summary(md: str, trace_dir: Path | None) -> None:
    """test-results/summary.md (unless --no-trace), and the job summary when running on GitHub Actions."""
    if trace_dir is not None:
        trace_dir.mkdir(parents=True, exist_ok=True)
        (trace_dir / "summary.md").write_text(md, encoding="utf-8")
    step = os.environ.get("GITHUB_STEP_SUMMARY")
    if step:
        try:
            with open(step, "a", encoding="utf-8") as f:
                f.write(md + "\n")
        except OSError as e:
            cli_session.err(f"warning: could not write the job summary: {e}")


if __name__ == "__main__":
    sys.exit(main())
