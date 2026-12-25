"""Single invocation for a cold machine. Never escalate privileges implicitly."""
import argparse
import contextlib
import subprocess
import sys

from . import backend, cli, cli_session, setup_env


def main(argv=None):
    if argv is None:
        cli.configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apt", action="store_true", help="allow setup to use sudo apt-get on Linux")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command to run after setup")
    args = parser.parse_args(argv)
    if not backend.supported():
        parser.error("requires Windows x64, Linux x86_64 or the linux/amd64 container")
    if setup_env.missing_tools() and not args.apt:
        parser.error("missing system packages, rerun with --apt on Ubuntu or install " +
                     " ".join(setup_env.APT_PACKAGES))
    try:
        setup_env.CACHE.mkdir(parents=True, exist_ok=True)
        with (setup_env.CACHE / "setup.lock").open("a+b") as lock, contextlib.redirect_stdout(sys.stderr):
            backend.lock_setup(lock)
            status = setup_env.setup(apt=args.apt)
    except setup_env.DownloadError as e:
        print(f"error: {e}\n  hint: {e.hint}", file=sys.stderr)
        return cli_session.ENVIRONMENT
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        print(f"error: setup failed: {e}", file=sys.stderr)
        return cli_session.ENVIRONMENT
    return status or cli.main(args.command or ["doctor"])


if __name__ == "__main__":
    sys.exit(main())
