"""Fail unless a release tag (v1.2.3) names the version the package will build as."""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def package_version() -> str:
    tree = ast.parse((ROOT / "src" / "reaper_sandbox" / "__init__.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "__version__" for t in node.targets):
            return node.value.value
    raise SystemExit("no __version__ in src/reaper_sandbox/__init__.py")


def normalize(v: str) -> str:
    return v.lower().replace("-", "").replace(".rc", "rc")


def main() -> int:
    tag = sys.argv[1]
    version = package_version()
    if not tag.startswith("v") or normalize(tag[1:]) != normalize(version):
        print(f"tag {tag} does not match the package version {version}; bump __version__ first")
        return 1
    print(f"tag {tag} matches version {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
