"""Run REAPER headless from the command line or Python: render projects, drive sessions, run scripts, test plugins."""

import os

__version__ = "0.3.0"

if os.name == "nt":
    from . import _windows as backend
else:
    from . import _linux as backend

from .session import LuaError, Session, SessionError, SessionNotFound, SessionTimeout  # noqa: E402

__all__ = ["Session", "SessionError", "SessionNotFound", "SessionTimeout", "LuaError", "__version__"]
