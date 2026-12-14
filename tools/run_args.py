"""Run reaper-sandbox with the arguments in $RUN_ARGS, used by action.yml.

The arguments are split like a shell command line but never handed to a shell,
so `$(...)`, `;` and `$VAR` in a workflow input stay plain text.
"""

import os
import shlex
import sys

args = shlex.split(os.environ.get("RUN_ARGS", ""))
if not args:
    sys.exit("reaper-sandbox action: the `run` input is empty")
os.execvp("reaper-sandbox", ["reaper-sandbox", *args])
