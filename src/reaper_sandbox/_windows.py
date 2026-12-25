"""Native Win64 portable REAPER and private desktop support."""

from __future__ import annotations

import ctypes as C
import errno
import json
import msvcrt
import os
import platform
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import ExitStack, contextmanager, redirect_stdout
from ctypes import wintypes as W
from dataclasses import dataclass
from pathlib import Path

from . import dialogs

PLATFORM = "Windows x64"
REAPER_PATH = Path("reaper_windows_x64") / "REAPER"
EXE = "reaper.exe"
INSTALLER = "reaper{version}_x64-install.exe"
REAPER_SHA256 = "02af50cc5c5417b92efde1e8fbdb4f37564e8545c3da409782ecbe7c0e90df76"
EXTENSIONS = {
    "SWS": ("reaper_sws-x64.dll", "b52156735b21e523a755535b1e6f19887c8701cbe8fa96fbf90b6e7b4749d5f8"),
    "js_ReaScriptAPI": ("reaper_js_ReaScriptAPI64.dll", "7231862247efcd935f14a648364f7808631cb99b0fd55eb5ed6af1fbf7405072"),
    "ReaImGui": ("reaper_imgui-x64.dll", "800b216e0937bf5bb6b08ba2767b7b974a746b3fc3b54943b4d3011da0a68f2a"),
}
TOOLS = {}
# External audio bridges have no role with Dummy Audio and can leave shared mappings open.
EXCLUDE = ("rearoute.dll", "rearoute32.dll", "reaperrewiredev.dll", "userplugins", "reaper-license.rk")
QUIT_GRACE = 12.0
_FX_CACHE = "reaper-vstplugins64.ini"
CAPTION_FONTS = tuple(Path(os.environ["WINDIR"]) / "Fonts" / name for name in ("arialbd.ttf", "segoeui.ttf"))


def supported() -> bool:
    return platform.machine().lower() in ("amd64", "x86_64") and C.sizeof(C.c_void_p) == 8


def lock_setup(file) -> None:
    # The lock is released when the setup file closes, including on process exit.
    file.seek(0)
    while True:
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno != errno.EACCES:
                raise
            time.sleep(0.1)


def retry_io(operation, *args, **kwargs):
    """A scanner or a just-exited process can keep a file open for a moment."""
    deadline = time.monotonic() + 1.5
    while True:
        try:
            return operation(*args, **kwargs)
        except OSError as exc:
            locked = isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (32, 33)
            if not locked or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def remove_tree(root: Path) -> None:
    if root.exists():
        retry_io(shutil.rmtree, root)


def _installer_path(directory: Path) -> Path | None:
    # The pinned NSIS stub can hang on a modal error before parsing /S if its path
    # cannot be represented in the system code page. Only staging needs this restriction.
    if str(directory).isascii():
        return directory
    short = C.create_unicode_buffer(32768)
    size = _k.GetShortPathNameW(str(directory), short, len(short))
    if 0 < size < len(short) and short.value.isascii():
        return Path(short.value)
    return None


def install(archive: Path, cache: Path, sha256: str) -> None:
    from .setup_env import sha256_file

    dest = cache / REAPER_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp, ExitStack() as cleanup:
        stage = Path(tmp)
        work = _installer_path(stage)
        if work is None:
            work = _installer_path(Path(cleanup.enter_context(tempfile.TemporaryDirectory())))
        if work is None:
            raise OSError("REAPER setup needs a writable TEMP folder with an ASCII path")
        installer = work / "setup.exe"
        shutil.copyfile(archive, installer)
        if sha256_file(installer) != sha256:
            raise ValueError("checksum mismatch for the staged Windows installer")
        app = work / "REAPER"
        # NSIS needs /D last and unquoted, even with spaces. No shell.
        cmd = f'"{installer}" /S /PORTABLE /D={app}'
        proc, _ = _spawn(installer, cmd, _environment(work, work, {}), show=False, detach=False)
        try:
            deadline = time.monotonic() + 180
            while not _exited(proc.handle, 0.1):
                if time.monotonic() >= deadline or any(
                    _title(w) == "NSIS Error" for w in _handles(proc.desktop, proc.pid)
                ):
                    raise OSError("portable REAPER installation stalled or reported an NSIS error")
            if proc.poll() != 0:
                raise OSError(f"portable REAPER installer exited with code {proc.returncode}")
        finally:
            close([proc])
        if not (app / EXE).is_file():
            raise OSError("the portable REAPER installer did not create reaper.exe")
        if not work.samefile(stage):
            shutil.copytree(app, stage / "REAPER")
        retry_io((stage / "REAPER").rename, dest)


def plugins(folder: Path):
    from .setup_env import sha256_file

    for filename, sha in EXTENSIONS.values():
        dll = folder / filename
        if dll.is_file():
            if sha256_file(dll) != sha:
                raise OSError(f"checksum mismatch for {filename}; run `reaper-sandbox setup` again")
            yield dll


def settings(sample_rate: int, block_size: int, app: Path | None) -> list[str]:
    # REAPER 7.86 adds the system VST3 paths on first launch unless vstfullstate is initialized.
    empty = (app or Path(".")) / "NoPlugins"
    cached = app is not None and (app / _FX_CACHE).is_file()
    return [
        f"vstpath={empty}", f"vstpath64={empty}", f"clap_path_win64={empty}", f"lv2path_win64={empty}",
        "vstfullstate=49989", f"vst_scan={2 if cached else 0}", "disabledxscan=1", "audioclosestop=0",
    ]


def cache_fx(app: Path, base: Path) -> None:
    """Reuse only the bundled FX index, never settings from a session or an installed REAPER."""
    target = base / _FX_CACHE
    if target.exists():
        return
    data = retry_io((app / _FX_CACHE).read_bytes)
    bundled = {p.name.lower() for p in (base / "Plugins" / "FX").glob("*.dll")}
    names = {line.split("=", 1)[0].lower() for line in data.decode("utf-8-sig").splitlines() if "=" in line}
    if not {"reaeq.dll", "reasynth.dll"} <= names <= bundled:
        raise OSError("unexpected plug-ins or missing stock effects in the private REAPER index")
    with tempfile.TemporaryDirectory(dir=base.parent) as tmp:
        staged = Path(tmp) / _FX_CACHE
        staged.write_bytes(data)
        retry_io(staged.replace, target)


def reserved_name(name: str) -> bool:
    reserved = os.path.isreserved(name) if hasattr(os.path, "isreserved") else Path(name).is_reserved()
    return reserved or name.lower() == "current" or name.endswith(".")


class _StartupInfo(C.Structure):
    _fields_ = [
        ("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
        ("geometry_and_flags", W.DWORD * 8), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
        ("lpReserved2", W.LPVOID), ("std_handles", W.HANDLE * 3),
    ]


class _ProcessInfo(C.Structure):
    _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


class _JobAccounting(C.Structure):
    _fields_ = [("times", C.c_longlong * 4), ("page_faults", W.DWORD), ("total", W.DWORD),
                ("active", W.DWORD), ("terminated", W.DWORD)]


_k = C.WinDLL("kernel32", use_last_error=True)
_u = C.WinDLL("user32", use_last_error=True)
_g = C.WinDLL("gdi32", use_last_error=True)
_enum = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def _bind(fn, result, *args):
    fn.restype, fn.argtypes = result, args


_bind(_k.CreateProcessW, W.BOOL, W.LPCWSTR, W.LPWSTR, W.LPVOID, W.LPVOID, W.BOOL, W.DWORD,
      W.LPVOID, W.LPCWSTR, C.POINTER(_StartupInfo), C.POINTER(_ProcessInfo))
_bind(_k.GetCurrentProcess, W.HANDLE)
_bind(_k.GetShortPathNameW, W.DWORD, W.LPCWSTR, W.LPWSTR, W.DWORD)
_bind(_k.GetCurrentThreadId, W.DWORD)
_bind(_k.OpenProcess, W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_bind(_k.GetProcessTimes, W.BOOL, W.HANDLE, *([C.POINTER(W.FILETIME)] * 4))
_bind(_k.QueryFullProcessImageNameW, W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, W.LPDWORD)
_bind(_k.GetExitCodeProcess, W.BOOL, W.HANDLE, W.LPDWORD)
_bind(_k.ResumeThread, W.DWORD, W.HANDLE)
_bind(_k.WaitForSingleObject, W.DWORD, W.HANDLE, W.DWORD)
_bind(_k.TerminateProcess, W.BOOL, W.HANDLE, W.UINT)
_bind(_k.CreateJobObjectW, W.HANDLE, W.LPVOID, W.LPCWSTR)
_bind(_k.OpenJobObjectW, W.HANDLE, W.DWORD, W.BOOL, W.LPCWSTR)
_bind(_k.AssignProcessToJobObject, W.BOOL, W.HANDLE, W.HANDLE)
_bind(_k.IsProcessInJob, W.BOOL, W.HANDLE, W.HANDLE, C.POINTER(W.BOOL))
_bind(_k.QueryInformationJobObject, W.BOOL, W.HANDLE, C.c_int, W.LPVOID, W.DWORD, W.LPDWORD)
_bind(_k.TerminateJobObject, W.BOOL, W.HANDLE, W.UINT)
_bind(_k.DuplicateHandle, W.BOOL, W.HANDLE, W.HANDLE, W.HANDLE, C.POINTER(W.HANDLE), W.DWORD, W.BOOL, W.DWORD)
_bind(_k.CloseHandle, W.BOOL, W.HANDLE)
_bind(_u.CreateDesktopW, W.HANDLE, W.LPCWSTR, W.LPCWSTR, W.LPVOID, W.DWORD, W.DWORD, W.LPVOID)
_bind(_u.OpenDesktopW, W.HANDLE, W.LPCWSTR, W.DWORD, W.BOOL, W.DWORD)
_bind(_u.CloseDesktop, W.BOOL, W.HANDLE)
_bind(_u.GetThreadDesktop, W.HANDLE, W.DWORD)
_bind(_u.SetThreadDesktop, W.BOOL, W.HANDLE)
_bind(_u.EnumDesktopWindows, W.BOOL, W.HANDLE, _enum, W.LPARAM)
_bind(_u.GetWindowThreadProcessId, W.DWORD, W.HWND, W.LPDWORD)
_bind(_u.IsWindowVisible, W.BOOL, W.HWND)
_bind(_u.GetWindowTextW, C.c_int, W.HWND, W.LPWSTR, C.c_int)
_bind(_u.GetClassNameW, C.c_int, W.HWND, W.LPWSTR, C.c_int)
_bind(_u.FindWindowExW, W.HWND, W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
_bind(_u.GetDlgItem, W.HWND, W.HWND, C.c_int)
_bind(_u.GetDlgCtrlID, C.c_int, W.HWND)
_bind(_u.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_bind(_u.SendMessageTimeoutW, W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.POINTER(C.c_size_t))
_bind(_u.GetWindowRect, W.BOOL, W.HWND, C.POINTER(W.RECT))
_bind(_u.GetWindowDC, W.HDC, W.HWND)
_bind(_u.ReleaseDC, C.c_int, W.HWND, W.HDC)
_bind(_u.PrintWindow, W.BOOL, W.HWND, W.HDC, W.UINT)
_bind(_g.CreateCompatibleDC, W.HDC, W.HDC)
_bind(_g.CreateDIBSection, W.HBITMAP, W.HDC, W.LPVOID, W.UINT, C.POINTER(W.LPVOID), W.HANDLE, W.DWORD)
_bind(_g.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_bind(_g.DeleteObject, W.BOOL, W.HGDIOBJ)
_bind(_g.DeleteDC, W.BOOL, W.HDC)
_bind(_g.GdiFlush, W.BOOL)

_GENERIC_ALL = 0x10000000
_JOB_QUERY, _JOB_TERMINATE = 0x0004, 0x0008
_WAIT_TIMEOUT, _FAILED = 258, 0xFFFFFFFF
_DESKTOP = re.compile("reaper-sandbox-[0-9a-f]{32}")
_CAPTURE_TIMEOUT = 5.0


def _check(result):
    if not result:
        raise C.WinError(C.get_last_error())
    return result


def _created(process: int) -> str:
    created, exited, kernel, user = (W.FILETIME() for _ in range(4))
    _check(_k.GetProcessTimes(process, C.byref(created), C.byref(exited), C.byref(kernel), C.byref(user)))
    return str((created.dwHighDateTime << 32) | created.dwLowDateTime)


def _active(job: int) -> int:
    info = _JobAccounting()
    _check(_k.QueryInformationJobObject(job, 1, C.byref(info), C.sizeof(info), None))
    return info.active


def _stop_job(job: int) -> None:
    if not _active(job):
        return
    _check(_k.TerminateJobObject(job, 1))
    deadline = time.monotonic() + 3
    while _active(job):
        if time.monotonic() >= deadline:
            raise OSError("REAPER's job did not stop")
        time.sleep(0.025)


def _exited(process: int, timeout: float | None) -> bool:
    ms = 0xFFFFFFFF if timeout is None else max(0, int(timeout * 1000))
    status = _k.WaitForSingleObject(process, ms)
    if status == _FAILED:
        raise C.WinError(C.get_last_error())
    return status != _WAIT_TIMEOUT


class Process:
    """The handles held by the launcher, including the desktop until REAPER attaches."""

    def __init__(self, info: _ProcessInfo, job: int, desktop: int | None):
        self.pid, self.handle = info.pid, info.process
        self.start = _created(self.handle)
        self.job, self.desktop = job, desktop
        self.returncode = None

    def poll(self) -> int | None:
        if self.returncode is None and _exited(self.handle, 0):
            code = W.DWORD()
            _check(_k.GetExitCodeProcess(self.handle, C.byref(code)))
            self.returncode = code.value
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            if not _exited(self.handle, timeout):
                raise subprocess.TimeoutExpired(EXE, timeout)
            self.poll()
        return self.returncode


def _environment(app: Path, home: Path, env: dict) -> C.Array:
    empty = app / "NoPlugins"
    empty.mkdir(exist_ok=True)
    values = {key.upper(): value for key, value in env.items()}
    for key in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT"):
        if key in os.environ:
            values[key] = os.environ[key]
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
        values[key] = str(home)
    for key in ("COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432",
                "VST_PATH", "VST3_PATH", "CLAP_PATH", "LV2_PATH"):
        values[key] = str(empty)
    if "REAPER_SANDBOX_PYTHONPATH" in values:
        values["PYTHONUTF8"] = "1"
        values["PYTHONPATH"] = values["REAPER_SANDBOX_PYTHONPATH"]
    if any("\0" in k or "=" in k or "\0" in v for k, v in values.items()):
        raise ValueError("invalid Windows environment variable")
    # REAPER's Lua getenv converts through the ANSI code page, unlike CreateProcessW.
    values.update({"REAPER_SANDBOX_UTF8_" + k: v.encode().hex() for k, v in values.items() if not v.isascii()})
    return C.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(values.items())))


def lua_cli() -> None:
    """Run one S.cli or assertion call. ExecProcess merges the streams, so keep stdout separate."""
    out = Path(os.environ["REAPER_SANDBOX_OUT"])
    if "REAPER_SANDBOX_CWD" in os.environ:
        os.chdir(os.environ["REAPER_SANDBOX_CWD"])
    command, *args = json.loads(retry_io((out / "cli-args.json").read_text, encoding="utf-8"))
    if command == "assertions":
        from .assertions import main
    elif command == "cli":
        from .cli import main
    else:
        raise ValueError(f"unknown Lua helper: {command}")
    sys.argv = ["reaper-sandbox", *args]
    with (out / "cli-stdout.txt").open("w", encoding="utf-8") as output, redirect_stdout(output):
        sys.exit(main())


def _spawn(exe: Path, command: str, block: C.Array, *, show: bool, detach: bool) -> tuple[Process, str]:
    # Even a shown session needs a unique identity for its job and session record.
    display = "reaper-sandbox-" + secrets.token_hex(16)
    cmd = C.create_unicode_buffer(command)
    si = _StartupInfo(cb=C.sizeof(_StartupInfo), lpDesktop="Default" if show else display)
    pi = _ProcessInfo()
    with ExitStack() as cleanup:
        desktop = None
        if not show:
            desktop = _check(_u.CreateDesktopW(display, None, None, 0, _GENERIC_ALL, None))
            cleanup.callback(_u.CloseDesktop, desktop)
        C.set_last_error(0)
        job = _check(_k.CreateJobObjectW(None, "Local\\" + display))
        cleanup.callback(_k.CloseHandle, job)
        if C.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            raise OSError("REAPER job name already in use")
        flags = 0x00000004 | 0x00000400 | subprocess.CREATE_NEW_PROCESS_GROUP  # suspended, Unicode environment
        _check(_k.CreateProcessW(str(exe), cmd, None, None, False, flags, block, str(exe.parent), C.byref(si), C.byref(pi)))
        cleanup.callback(_k.CloseHandle, pi.process)
        try:
            _check(_k.AssignProcessToJobObject(job, pi.process))
            # Keep the job name open across CLI exits, without a daemon or kill-on-close.
            if detach:
                remote = W.HANDLE()
                _check(_k.DuplicateHandle(_k.GetCurrentProcess(), job, pi.process, C.byref(remote), _JOB_QUERY, False, 0))
            proc = Process(pi, job, desktop)
            if _k.ResumeThread(pi.thread) == _FAILED:
                raise C.WinError(C.get_last_error())
        except BaseException:
            _k.TerminateProcess(pi.process, 1)  # the handle we just created, never a PID lookup
            _k.WaitForSingleObject(pi.process, 3000)
            raise
        finally:
            _k.CloseHandle(pi.thread)
        cleanup.pop_all()
    return proc, display


def launch(app: Path, out: Path, home: Path, env: dict, screen: str, detach: bool, show: bool,
           procs: list[Process]) -> tuple[Process, str]:
    args = [app / EXE, "-newinst", "-cfgfile", app / "reaper.ini", "-nosplash", "-ignoreerrors", "-new"]
    (out / "reaper.log").touch()
    proc, display = _spawn(app / EXE, subprocess.list2cmdline(args), _environment(app, home, env),
                           show=show, detach=detach)
    procs.append(proc)
    env["DISPLAY"] = display
    env["REAPER_SANDBOX_SCREEN"] = screen
    env["REAPER_SANDBOX_SHOW"] = "1" if show else "0"
    return proc, display


def process_info(procs: list[Process]) -> dict:
    proc = procs[0]
    return {"pids": {"reaper": proc.pid}, "starts": {"reaper": proc.start}}


def _matches(record: dict, job: int, process: int) -> bool:
    if _exited(process, 0) or _created(process) != record["starts"]["reaper"]:
        return False
    member = W.BOOL()
    _check(_k.IsProcessInJob(process, job, C.byref(member)))
    if not member:
        return False
    path = C.create_unicode_buffer(32768)
    size = W.DWORD(len(path))
    if not _k.QueryFullProcessImageNameW(process, 0, path, C.byref(size)):
        error = C.get_last_error()
        if _exited(process, 0.1):
            return False
        raise C.WinError(error)
    return Path(path.value) == Path(record["app"]) / EXE


@contextmanager
def _session_handles(record: dict, stop: bool = False):
    display = record["display"]
    if not _DESKTOP.fullmatch(display):
        yield None
        return
    job = _k.OpenJobObjectW(_JOB_QUERY | (_JOB_TERMINATE if stop else 0), False, "Local\\" + display)
    if not job:
        if C.get_last_error() != 2:  # ERROR_FILE_NOT_FOUND
            raise C.WinError(C.get_last_error())
        yield None
        return
    with ExitStack() as cleanup:
        cleanup.callback(_k.CloseHandle, job)
        # SYNCHRONIZE and PROCESS_QUERY_LIMITED_INFORMATION only. Never terminate by PID.
        process = _k.OpenProcess(0x100000 | 0x1000, False, record["pids"]["reaper"])
        if process:
            cleanup.callback(_k.CloseHandle, process)
        elif C.get_last_error() != 87:  # ERROR_INVALID_PARAMETER: process is gone
            raise C.WinError(C.get_last_error())
        if process and _matches(record, job, process):
            yield job, process
        elif stop and _active(job):
            raise OSError("refusing to stop a session whose REAPER process identity changed")
        else:
            yield None


def alive(record: dict) -> bool:
    with _session_handles(record) as handles:
        return handles is not None


def stop_session(record: dict, request_quit) -> None:
    # Hold the verified job across graceful quit so we can also reap surviving children.
    with _session_handles(record, stop=True) as handles:
        if handles:
            job, process = handles
            try:
                request_quit(lambda timeout: _exited(process, timeout))
            finally:
                _stop_job(job)


def terminate(proc: Process) -> str:
    _stop_job(proc.job)
    proc.wait(timeout=3)
    return "terminated"


def kill(procs: list[Process]) -> None:
    for proc in procs:
        _stop_job(proc.job)


def close(procs: list[Process]) -> None:
    for proc in procs:
        try:
            terminate(proc)
        finally:
            _k.CloseHandle(proc.handle)
            _k.CloseHandle(proc.job)
            if proc.desktop:
                _u.CloseDesktop(proc.desktop)
    procs.clear()


def _owned(hwnd: int, pid: int) -> bool:
    owner = W.DWORD()
    _u.GetWindowThreadProcessId(hwnd, C.byref(owner))
    return owner.value == pid


def _title(hwnd: int) -> str:
    text = C.create_unicode_buffer(1024)
    _u.GetWindowTextW(hwnd, text, len(text))
    return text.value


def _class(hwnd: int) -> str:
    name = C.create_unicode_buffer(128)
    _u.GetClassNameW(hwnd, name, len(name))
    return name.value


def is_dialog(hwnd: int) -> bool:
    return _class(hwnd) == "#32770"


def _message(hwnd: int, msg: int, text: C.Array) -> None:
    result = C.c_size_t()
    # Bound cross-process WM_GETTEXT/WM_SETTEXT; a stalled plug-in must not hang the CLI.
    _check(_u.SendMessageTimeoutW(hwnd, msg, len(text) if msg == 13 else 0, C.addressof(text),
                                  2, 250, C.byref(result)))


def _control_text(hwnd: int) -> str:
    text = C.create_unicode_buffer(1024)
    _message(hwnd, 13, text)
    return text.value


@contextmanager
def _desktop(name: str, show: bool = False):
    if not _DESKTOP.fullmatch(name):
        raise OSError("not a private REAPER desktop")
    desk = _check(_u.OpenDesktopW("Default" if show else name, 0, False, _GENERIC_ALL))
    try:
        yield desk
    finally:
        _u.CloseDesktop(desk)


def _handles(desk: int, pid: int) -> list[int]:
    handles = []

    @_enum
    def visit(hwnd, _):
        # REAPER adds a separate 16x16 topmost pin above every floating FX.
        if _owned(hwnd, pid) and _u.IsWindowVisible(hwnd) and _class(hwnd) != "RPTopmostButton":
            handles.append(hwnd)
        return True

    # A new desktop with no windows returns FALSE without setting an error.
    C.set_last_error(0)
    if not _u.EnumDesktopWindows(desk, visit, 0) and C.get_last_error():
        raise C.WinError(C.get_last_error())
    return handles


@contextmanager
def windows(env: dict, pid: int, out: Path):
    from .setup_env import REAPER_DIR

    # An attaching CLI loses access to the HWNDs as soon as it closes its desktop handle.
    with _desktop(env["DISPLAY"], env.get("REAPER_SANDBOX_SHOW") == "1") as desk:
        wins = []
        # EnumDesktopWindows returns the topmost first. The shared "newest" selector takes the last.
        for hwnd in reversed(_handles(desk, pid)):
            if not _owned(hwnd, pid):
                continue
            title = _title(hwnd)
            if title == "REAPER" and _class(hwnd) == "#32770" and _u.GetDlgItem(hwnd, 7):
                label = _u.FindWindowExW(hwnd, None, "Static", None)
                if label and _control_text(label).startswith("You have not yet selected an audio device"):
                    title = "You have not yet selected an audio device."
            if title:
                wins.append((hwnd, pid, title))
        request = out / "ui-waiting.txt"
        if request.exists() and any(_class(w) == "REAPERwnd" for w, _, _ in wins):
            if not any(dialogs.is_evaluation(t) for _, _, t in wins):
                cache_fx(out.parent / "REAPER", REAPER_DIR)
                retry_io(request.replace, out / "ui-ready.txt")
        yield wins


def press(env: dict, pid: int, wid: int, key: str) -> None:
    if not _owned(wid, pid) or not is_dialog(wid):
        return
    if key == "Close":
        _check(_u.PostMessageW(wid, 0x0010, 0, 0))
        return
    if dialogs.is_evaluation(_title(wid)):
        button = None
        while button := _u.FindWindowExW(wid, button, "Button", None):
            if "still evaluating" in _control_text(button).replace("&", "").lower():
                _check(_u.PostMessageW(wid, 0x0111, _u.GetDlgCtrlID(button), button))
                return
        return
    ids = {"No": (7,), "Return": (1, 6), "Escape": (2, 7)}
    for ident in ids[key]:
        button = _u.GetDlgItem(wid, ident)
        if button:
            _check(_u.PostMessageW(wid, 0x0111, ident, button))  # WM_COMMAND
            return
    _check(_u.PostMessageW(wid, 0x0010, 0, 0))  # WM_CLOSE


def type_text(env: dict, pid: int, wid: int, text: str) -> None:
    if _owned(wid, pid):
        edit = _check(_u.FindWindowExW(wid, None, "Edit", None))
        _message(edit, 12, C.create_unicode_buffer(text))


def _pixels(hwnd: int, pid: int):
    """Print one owned window into a top-down BGRX bitmap."""
    import numpy as np

    if not _owned(hwnd, pid):
        raise OSError("REAPER window disappeared")
    rect = W.RECT()
    _check(_u.GetWindowRect(hwnd, C.byref(rect)))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        raise OSError("REAPER window has no drawable area")
    header = struct.pack("<IiiHH6I", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = W.LPVOID()
    with ExitStack() as cleanup:
        dc = _check(_u.GetWindowDC(hwnd))
        cleanup.callback(_u.ReleaseDC, hwnd, dc)
        mem = _check(_g.CreateCompatibleDC(dc))
        cleanup.callback(_g.DeleteDC, mem)
        bmp = _check(_g.CreateDIBSection(dc, header, 0, C.byref(bits), None, 0))
        cleanup.callback(_g.DeleteObject, bmp)
        old = _check(_g.SelectObject(mem, bmp))
        cleanup.callback(_g.SelectObject, mem, old)
        _check(_u.PrintWindow(hwnd, mem, 2))  # PW_RENDERFULLCONTENT
        _check(_g.GdiFlush())
        raw = C.string_at(bits, w * h * 4)
    return rect, np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)[:, :, 2::-1]


def _capture(env: dict, pid: int, wid: int | str):
    import numpy as np

    from .sandbox import screen_size

    with _desktop(env["DISPLAY"], env.get("REAPER_SANDBOX_SHOW") == "1") as desk:
        original = _check(_u.GetThreadDesktop(_k.GetCurrentThreadId()))
        _check(_u.SetThreadDesktop(desk))
        try:
            handles = _handles(desk, pid)
            if wid != "root":
                if wid not in handles:
                    raise OSError("window is not on this REAPER desktop")
                return _pixels(wid, pid)[1]
            # Composite only REAPER's windows, back to front. Never read the physical screen.
            w, h = screen_size(env["REAPER_SANDBOX_SCREEN"])
            canvas = np.zeros((h, w, 3), dtype=np.uint8)
            for hwnd in reversed(handles):
                if not _owned(hwnd, pid) or not _title(hwnd):
                    continue
                try:
                    r, rgb = _pixels(hwnd, pid)
                except OSError:
                    if not _owned(hwnd, pid):  # a transient dialog closed during capture
                        continue
                    raise
                x, y = max(0, r.left), max(0, r.top)
                right, bottom = min(w, r.right), min(h, r.bottom)
                if x < right and y < bottom:
                    canvas[y:bottom, x:right] = rgb[y-r.top:bottom-r.top, x-r.left:right-r.left]
            return canvas
        finally:
            _check(_u.SetThreadDesktop(original))


def _png(rgb) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    h, w, _ = rgb.shape
    header = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    rows = b"".join(b"\0" + row.tobytes() for row in rgb)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _worker(fn, *args) -> Future:
    # PrintWindow is synchronous. Only the worker changes desktops; the caller can time out.
    result = Future()

    def capture():
        try:
            result.set_result(fn(*args))
        except BaseException as exc:
            result.set_exception(exc)

    threading.Thread(target=capture, daemon=True).start()
    return result


def capture_window(env: dict, pid: int, wid: int | str, out_png: Path) -> str:
    try:
        rgb = _worker(_capture, env, pid, wid).result(timeout=_CAPTURE_TIMEOUT)
        if not (rgb != rgb[0, 0]).any():
            return "PrintWindow returned a blank image; GPU-drawn windows such as ReaImGui may not be capturable"
        retry_io(out_png.write_bytes, _png(rgb))
        return f"ok {rgb.shape[1]}x{rgb.shape[0]}"
    except FutureTimeout:
        return "PrintWindow timed out"
    except OSError as exc:
        return f"capture failed: {exc}"


@dataclass
class Recorder:
    proc: subprocess.Popen
    stop: threading.Event
    done: Future


def start_recording(env: dict, pid: int, size: tuple[int, int], fps: int, dest: Path) -> Recorder:
    """Feed FFmpeg just our windows, never a desktop or screen grab."""
    if fps <= 0:
        raise ValueError("recording frame rate must be positive")
    w, h = size
    proc = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgb24", "-framerate", str(fps),
         "-video_size", f"{w}x{h}", "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", str(dest)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    stop = threading.Event()

    def feed():
        start = time.monotonic()
        frame = 0
        while not stop.is_set():
            pixels = _capture(env, pid, "root").tobytes()
            # Duplicate a slow frame rather than letting captions drift.
            while frame <= (time.monotonic() - start) * fps and not stop.is_set():
                proc.stdin.write(pixels)
                frame += 1
            stop.wait(start + frame / fps - time.monotonic())

    return Recorder(proc, stop, _worker(feed))


def stop_recording(recorder: Recorder) -> str:
    recorder.stop.set()
    proc = recorder.proc
    try:
        recorder.done.result(timeout=_CAPTURE_TIMEOUT)
        _, err = proc.communicate(timeout=15)
        if proc.returncode:
            raise OSError(f"ffmpeg: {err.decode(errors='replace')[-300:]}")
        return "ok"
    except (FutureTimeout, subprocess.TimeoutExpired) as exc:
        raise OSError("REAPER recording timed out") from exc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def contact_sheet(pngs: list[Path], dest: Path, cols: int = 3, width: int = 490) -> str:
    if not shutil.which("ffmpeg"):
        raise OSError("install FFmpeg for --sheet on Windows")
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["ffmpeg", "-loglevel", "error", "-y"]
        filters, layout = [], []
        font = next((f.as_posix().replace(":", r"\:") for f in CAPTION_FONTS if f.exists()), None)
        if not font:
            raise OSError("no Windows caption font available")
        h = width * 9 // 16
        for i, image in enumerate(pngs):
            cmd += ["-i", str(image.absolute())]
            (Path(tmp) / f"{i}.txt").write_text(image.stem, encoding="utf-8")
            filters.append(f"[{i}:v]scale={width}:{h}:force_original_aspect_ratio=decrease,"
                           f"pad={width+12}:{h+32}:(ow-iw)/2:6:color=0x16181c,"
                           f"drawtext=fontfile='{font}':textfile={i}.txt:expansion=none:fontsize=14:"
                           f"fontcolor=white:x=(w-text_w)/2:y=h-20[v{i}]")
            layout.append(f"{(i % cols) * (width+12)}_{(i // cols) * (h+32)}")
        if len(pngs) > 1:
            inputs = "".join(f"[v{i}]" for i in range(len(pngs)))
            filters.append(f"{inputs}xstack=inputs={len(pngs)}:layout={'|'.join(layout)}:fill=0x16181c[sheet]")
        cmd += ["-filter_complex", ";".join(filters), "-map", "[sheet]" if len(pngs) > 1 else "[v0]",
                "-frames:v", "1", str(dest.absolute())]
        res = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, errors="replace", timeout=60)
        if res.returncode:
            raise OSError(f"ffmpeg: {res.stderr.strip()[-300:]}")
    return "ok"


def compare_images(actual: Path, baseline: Path, diff: Path, limit: int) -> dict:
    """Decode both PNGs with FFmpeg, including baselines from another platform."""
    import numpy as np

    def rgb(path):
        result = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path.absolute()), "-frames:v", "1",
                                 "-vcodec", "ppm", "-f", "image2pipe", "-"], capture_output=True, timeout=30)
        if result.returncode:
            raise OSError(result.stderr.decode(errors="replace").strip())
        _, size, _, pixels = result.stdout.split(b"\n", 3)
        w, h = map(int, size.split())
        return np.frombuffer(pixels, dtype=np.uint8).reshape(h, w, 3)

    try:
        a, b = rgb(actual), rgb(baseline)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"passed": False, "error": f"FFmpeg could not read the images: {exc}"}
    if a.shape != b.shape:
        return {"passed": False, "error": "size mismatch"}
    mask = (a != b).any(axis=2)
    changed = int(mask.sum())
    marked = a // 2
    marked[mask] = [255, 0, 0]
    diff.write_bytes(_png(marked))
    return {"changed_pixels": changed, "passed": changed <= limit, "diff": str(diff)}
