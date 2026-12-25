"""Describe the installed runner without starting REAPER or installing packages."""
import argparse
import importlib.util
import json
import platform
import shutil
import sys

from . import __version__, backend, cli, setup_env


def describe(parser):
    """Use the actual parser so clients see flags from this checkout."""
    commands, arguments = {}, []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            commands.update({key: describe(child) for key, child in action.choices.items()})
        elif action.dest not in ("help", "version"):
            arguments.append({
                "name": action.dest, "flags": action.option_strings,
                "required": action.required, "arity": action.nargs if action.nargs is not None else 1,
                "repeatable": isinstance(action, argparse._AppendAction),
                "type": getattr(action.type, "__name__", "str") if action.nargs != 0 else "switch",
                "help": action.help,
            })
    return {"arguments": arguments, "commands": commands}


def capabilities():
    commands = describe(cli.build_parser())["commands"]
    return {
        "schema": 1,
        "package_version": __version__,
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "commands": commands,
        "modules": {name: importlib.util.find_spec("reaper_sandbox." + name) is not None
                    for name in ("state", "assertions", "theme", "quick")},
        "host": {
            "cached_reaper": (setup_env.REAPER_DIR / backend.EXE).is_file(),
            "cached_extensions": {name: (setup_env.PLUGINS_DIR / file).is_file()
                                  for name, (_, file, _) in setup_env.EXTENSIONS.items()},
            "missing_packages": setup_env.missing_tools(),
            "ffmpeg": bool(shutil.which("ffmpeg")),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require", nargs="+", help="exit 1 for an unknown command path, e.g. audio render")
    args = parser.parse_args(argv)
    data = capabilities()
    node = data
    for word in args.require or []:
        if word not in node["commands"]:
            print(json.dumps({"available": False, "path": args.require}))
            return 1
        node = node["commands"][word]
    if args.require:
        node = {"available": True, "path": args.require, **node}
    print(json.dumps(node, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
