"""Single invocation for a cold machine. Never escalate privileges implicitly."""
import argparse
import contextlib
import platform
import sys

from . import cli, cli_session, setup_env


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apt", action="store_true", help="allow setup to use sudo apt-get")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command to run after setup")
    args = parser.parse_args(argv)
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        parser.error("requires Linux x86_64 or the linux/amd64 container")
    if setup_env.missing_tools() and not args.apt:
        parser.error("missing system packages, rerun with --apt on Ubuntu or install " +
                     " ".join(setup_env.APT_PACKAGES))
    import fcntl

    setup_env.CACHE.mkdir(parents=True, exist_ok=True)
    with (setup_env.CACHE / "setup.lock").open("a") as lock, contextlib.redirect_stdout(sys.stderr):
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            status = setup_env.setup(apt=args.apt)
        except setup_env.DownloadError as e:
            print(f"error: {e}\n  hint: {e.hint}", file=sys.stderr)
            return cli_session.ENVIRONMENT
    return status or cli.main(args.command or ["doctor"])


if __name__ == "__main__":
    sys.exit(main())
