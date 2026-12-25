"""Temporary feasibility check: run REAPER on a hidden Windows desktop and drive it with the existing Lua server."""
import ctypes as C, hashlib, json, os, shutil, subprocess, sys, threading, time, urllib.request
from ctypes import wintypes as W
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LUA = REPO / "src" / "reaper_sandbox" / "lua"
OUT = Path("probe-out").resolve(); OUT.mkdir(exist_ok=True)
WORK = Path(os.environ.get("RUNNER_TEMP", ".")).resolve() / "winprobe"
DESK = "reaper-sandbox-probe"
u, k, g = C.WinDLL("user32", use_last_error=True), C.WinDLL("kernel32", use_last_error=True), C.WinDLL("gdi32", use_last_error=True)
for f, r, a in [
    (u.CreateDesktopW, W.HANDLE, [W.LPCWSTR, W.LPCWSTR, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]),
    (u.OpenDesktopW, W.HANDLE, [W.LPCWSTR, W.DWORD, W.BOOL, W.DWORD]),
    (u.CloseDesktop, W.BOOL, [W.HANDLE]), (u.SetThreadDesktop, W.BOOL, [W.HANDLE]),
    (u.GetWindowDC, W.HDC, [W.HWND]), (u.ReleaseDC, C.c_int, [W.HWND, W.HDC]),
    (u.PrintWindow, W.BOOL, [W.HWND, W.HDC, W.UINT]),
    (g.CreateCompatibleDC, W.HDC, [W.HDC]), (g.CreateCompatibleBitmap, W.HBITMAP, [W.HDC, C.c_int, C.c_int]),
    (g.SelectObject, W.HGDIOBJ, [W.HDC, W.HGDIOBJ]), (g.DeleteObject, W.BOOL, [W.HGDIOBJ]), (g.DeleteDC, W.BOOL, [W.HDC]),
    (g.GetDIBits, C.c_int, [W.HDC, W.HBITMAP, W.UINT, W.UINT, C.c_void_p, C.c_void_p, W.UINT]),
    (k.CreateJobObjectW, W.HANDLE, [C.c_void_p, W.LPCWSTR]), (k.CloseHandle, W.BOOL, [W.HANDLE]),
    (k.SetInformationJobObject, W.BOOL, [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]),
    (k.AssignProcessToJobObject, W.BOOL, [W.HANDLE, W.HANDLE]),
]:
    f.restype, f.argtypes = r, a
ENUM = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
u.EnumDesktopWindows.argtypes = [W.HANDLE, ENUM, W.LPARAM]
ALL = 0x10000000


def say(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  -- {detail}", flush=True)


def windows(hdesk):
    rows = []
    def cb(h, _):
        if u.IsWindowVisible(h):
            t = C.create_unicode_buffer(300); u.GetWindowTextW(h, t, 300)
            pid = W.DWORD(); u.GetWindowThreadProcessId(h, C.byref(pid))
            rows.append((h, pid.value, t.value))
        return True
    u.EnumDesktopWindows(hdesk, ENUM(cb), 0)
    return rows


def on_desktop(hdesk, fn, *a):
    """PrintWindow only works from a thread that is attached to the window's desktop."""
    box = []
    def go():
        if not u.SetThreadDesktop(hdesk):
            box.append(f"SetThreadDesktop error {C.get_last_error()}"); return
        try: box.append(fn(*a))
        except Exception as e: box.append(repr(e))
    t = threading.Thread(target=go); t.start(); t.join(20)
    return box[0] if box else "hung"


def capture(hwnd, dest):
    from PIL import Image
    r = W.RECT(); u.GetWindowRect(hwnd, C.byref(r)); w, h = r.right - r.left, r.bottom - r.top
    dc = u.GetWindowDC(hwnd); mem = g.CreateCompatibleDC(dc); bmp = g.CreateCompatibleBitmap(dc, w, h); g.SelectObject(mem, bmp)
    ok = u.PrintWindow(hwnd, mem, 2)  # PW_RENDERFULLCONTENT
    hdr = (C.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    buf = C.create_string_buffer(w * h * 4); g.GetDIBits(mem, bmp, 0, h, buf, hdr, 0)
    g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(hwnd, dc)
    img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1); img.save(dest)
    return f"ok={ok} {w}x{h} colours={len(img.getcolors(1 << 24) or [])}"


def controls(h):
    rows = []
    def cb(c, _):
        t = C.create_unicode_buffer(1000); r = C.c_size_t()
        u.SendMessageTimeoutW(W.HWND(c), 0x0D, 1000, t, 2, 1000, C.byref(r))
        cl = C.create_unicode_buffer(60); u.GetClassNameW(W.HWND(c), cl, 60)
        rows.append((u.GetDlgCtrlID(W.HWND(c)), cl.value, t.value)); return True
    u.EnumChildWindows(W.HWND(h), ENUM(cb), 0)
    return rows


seen = set()
def pump(hdesk, pid):
    """Answer plain message boxes by posting their default button, no focus or key presses needed."""
    for w, p, title in windows(hdesk):
        if p != pid or w in seen: continue
        cl = C.create_unicode_buffer(60); u.GetClassNameW(W.HWND(w), cl, 60)
        if cl.value != "#32770" or title.startswith(("REAPER v", "About", "Scanning", "Probe")): continue
        c = controls(w); seen.add(w); print("DIALOG", title, c, file=sys.stderr)
        ids = [i for i, k_, _ in c if k_ == "Button"]
        if ids: u.PostMessageW(W.HWND(w), 0x111, 7 if 7 in ids else 2 if 2 in ids else ids[0], 0)


def dump(png):
    import base64
    print("PNG", png.name, base64.b64encode(png.read_bytes()).decode())


def fetch(url, dest):
    urllib.request.urlretrieve(url, dest)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


def launch(root, base, desk=DESK):
    app, out = root / "REAPER", root / "out"
    shutil.copytree(base, app); (out / "inbox").mkdir(parents=True)
    (app / "Scripts").mkdir(exist_ok=True)
    (app / "Scripts" / "__startup.lua").write_text(f"dofile([[{LUA / 'server.lua'}]])\n")
    (app / "reaper.ini").write_text("[REAPER]\nverchk=0\nwnd_x=0\nwnd_y=0\nwnd_w=1280\nwnd_h=800\nmixwnd_vis=0\nvstpath64=\naudiocloseinactive=0\n[audioconfig]\nmode=4\ndummy_srate=48000\ndummy_blocksize=1024\n")
    si = subprocess.STARTUPINFO()
    env = {**os.environ, "REAPER_SANDBOX_OUT": str(out), "REAPER_SANDBOX_LIB": str(LUA / "sandbox.lua")}
    # subprocess cannot set lpDesktop, so call CreateProcessW directly
    class SI(C.Structure):
        _fields_ = [("cb", W.DWORD), ("r", W.LPWSTR), ("desk", W.LPWSTR), ("title", W.LPWSTR)] + [(f"d{i}", W.DWORD) for i in range(8)] + [("sw", W.WORD), ("cb2", W.WORD), ("r2", C.c_void_p), ("i", W.HANDLE), ("o", W.HANDLE), ("e", W.HANDLE)]
    class PI(C.Structure):
        _fields_ = [("p", W.HANDLE), ("t", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]
    s, p = SI(), PI(); s.cb = C.sizeof(SI); s.desk = desk
    block = "\0".join(f"{a}={b}" for a, b in env.items()) + "\0\0"
    cmd = C.create_unicode_buffer(f'"{app / "reaper.exe"}" -newinst -nosplash -ignoreerrors -new')
    if not k.CreateProcessW(str(app / "reaper.exe"), cmd, None, None, False, 0x400, C.create_unicode_buffer(block), str(app), C.byref(s), C.byref(p)):
        raise C.WinError(C.get_last_error())
    return p.p, p.pid, out


def alive(pid):
    return str(pid) in subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/nh"], capture_output=True, text=True).stdout


def wait(fn, t):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if fn(): return True
        time.sleep(0.05)
    return False


n = 0
def lua(out, code, timeout=30):
    global n; n += 1; i = f"{n:05d}"
    (out / "inbox" / f".{i}.tmp").write_text(code, encoding="utf-8"); (out / "inbox" / f".{i}.tmp").rename(out / "inbox" / f"{i}.lua")
    r = out / f"resp_{i}.json"
    if not wait(r.exists, timeout): return {"ok": False, "error": "timeout"}
    time.sleep(0.02)
    return json.loads(r.read_text(encoding="utf-8"))


def child_start():
    """Started as its own process: open the desktop, launch REAPER, exit. REAPER must outlive this process."""
    h = u.CreateDesktopW(DESK, None, None, 0, ALL, None)
    ph, pid, out = launch(WORK / "live", WORK / "base")
    # stay until REAPER is up: the desktop vanishes if this process exits before REAPER attaches to it
    wait(lambda: pump(h, pid) or (out / "ready.txt").exists(), 60)
    code = W.DWORD(); k.GetExitCodeProcess(W.HANDLE(ph), C.byref(code))
    print("exit code (259 = running)", code.value, "windows", windows(h), file=sys.stderr)
    if not (out / "ready.txt").exists():
        for i, w in enumerate(windows(h)): print(w, on_desktop(h, capture, w[0], OUT / f"stuck{i}.png"), file=sys.stderr)
    print(json.dumps({"desk": bool(h), "pid": pid, "out": str(out)}))


def main():
    shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir(parents=True)
    t = time.monotonic(); sha = fetch("https://www.reaper.fm/files/7.x/reaper786_x64-install.exe", WORK / "r.exe")
    print("installer sha256", sha)
    base = WORK / "base"
    rc = subprocess.run(f'"{WORK / "r.exe"}" /S /PORTABLE /D={base}', timeout=180).returncode
    wait((base / "reaper.exe").exists, 30); time.sleep(2)
    say("silent portable install", (base / "reaper.exe").exists(), f"rc={rc} {time.monotonic() - t:.1f}s files={sorted(p.name for p in base.iterdir())[:12] if base.exists() else None}")
    reg = subprocess.run(["reg", "query", r"HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\REAPER"], capture_output=True, text=True).returncode
    say("no uninstall entry in the registry", reg != 0)
    up = base / "UserPlugins"; up.mkdir(exist_ok=True)
    for url in ("https://raw.githubusercontent.com/juliansader/ReaExtensions/master/js_ReaScriptAPI/v1.310/reaper_js_ReaScriptAPI64.dll",
                "https://github.com/reaper-oss/sws/releases/download/v2.14.0.7/reaper_sws-x64.dll",
                "https://github.com/cfillion/reaimgui/releases/download/v0.10.0.5/reaper_imgui-x64.dll"):
        print(url.rsplit("/", 1)[1], fetch(url, up / url.rsplit("/", 1)[1]))

    t = time.monotonic()
    r = subprocess.run([sys.executable, __file__, "child"], capture_output=True, text=True, timeout=120)
    print(r.stdout, r.stderr); info = json.loads(r.stdout); out, pid = Path(info["out"]), info["pid"]
    h = u.OpenDesktopW(DESK, 0, False, ALL)
    say("REAPER and its desktop outlive the process that started them", bool(h) and alive(pid))
    ready = wait((out / "ready.txt").exists, 60)
    say("existing Lua server ready", ready, f"{time.monotonic() - t:.1f}s {(out / 'ready.txt').read_text() if ready else ''}")
    print("hidden desktop windows:", windows(h))
    cur = u.OpenDesktopW("Default", 0, False, ALL)
    mine = [w for w in windows(cur) if w[1] == pid]
    say("nothing on the user's desktop", bool(cur) and not mine, str(mine))
    if not ready:
        for i, w in enumerate(windows(h)): print(w, on_desktop(h, capture, w[0], OUT / f"stuck{i}.png"))
        return
    t = time.monotonic()
    for _ in range(20): lua(out, "1+1")
    print(f"round trip {(time.monotonic() - t) * 50:.0f} ms")
    print("audio:", lua(out, 'local a,b=reaper.GetAudioDeviceInfo("MODE","") local c,d=reaper.GetAudioDeviceInfo("SRATE","") return {ok=a,mode=b,srate=d,running=reaper.Audio_IsRunning(),os=reaper.GetOS()}'))
    print("extensions:", lua(out, "return {sws=reaper.CF_GetSWSVersion~=nil, js=reaper.JS_Window_Find~=nil, imgui=reaper.ImGui_CreateContext~=nil}"))
    x = lua(out, 'reaper.InsertTrackAtIndex(0,true) local t=reaper.GetTrack(0,0) reaper.GetSetMediaTrackInfo_String(t,"P_NAME","Lead",true) '
        'local it=reaper.CreateNewMIDIItemInProj(t,0,2) local k=reaper.GetActiveTake(it) for i,p in ipairs{60,64,67} do reaper.MIDI_InsertNote(k,false,false,(i-1)*480,i*480,0,p,100,false) end '
        'local s=reaper.TrackFX_AddByName(t,"ReaSynth",false,-1) local e=reaper.TrackFX_AddByName(t,"JS: 3-Band EQ",false,-1) reaper.TrackFX_Show(t,0,3) return {synth=s,jsfx=e}')
    say("track, MIDI, VST and JSFX", x.get("ok") and x["result"]["synth"] >= 0 and x["result"]["jsfx"] >= 0, json.dumps(x))
    print(lua(out, """return function(S) local c=reaper.ImGui_CreateContext('probe') local n=0
      local function loop() reaper.ImGui_SetNextWindowSize(c,400,200) local v,o=reaper.ImGui_Begin(c,'ImGui probe',true) if v then reaper.ImGui_Text(c,'hello '..n) reaper.ImGui_Button(c,'A button') reaper.ImGui_End(c) end n=n+1 if n<600 then reaper.defer(loop) end end
      loop() S.sleep(2) return n end"""))
    for i, w in enumerate(windows(h)):
        if w[1] == pid: print("shot", w[2], on_desktop(h, capture, w[0], OUT / f"shot{i}.png"))
    rd = WORK / "render"; rd.mkdir()
    x = lua(out, f"""reaper.GetSetProjectInfo_String(0,"RENDER_FILE",[[{rd}]],true) reaper.GetSetProjectInfo_String(0,"RENDER_PATTERN","mix",true)
      reaper.GetSetProjectInfo_String(0,"RENDER_FORMAT","ZXZhdxgA",true) reaper.GetSetProjectInfo(0,"RENDER_BOUNDSFLAG",1,true) reaper.Main_OnCommand(42230,0) return true""")
    f = rd / "mix.wav"
    data = f.read_bytes() if f.exists() else b""
    say("offline render has sound", len(data) > 100000 and sum(1 for b in data[2000:60000] if b) > 20000, f"{len(data)} bytes {x.get('error')}")
    lua(out, f"reaper.Main_SaveProjectEx(0,[[{WORK / 'p.rpp'}]],0) return 1"); say("save", (WORK / "p.rpp").exists())
    # a blocking dialog, closed from outside with a posted message
    (out / "inbox" / "zz.lua").write_text('return reaper.MB("Probe question","Probe dialog",4)')
    dlg = []
    wait(lambda: dlg.extend(w for w in windows(h) if w[2] == "Probe dialog") or dlg, 10)
    if dlg:
        print("dialog shot", on_desktop(h, capture, dlg[0][0], OUT / "dialog.png")); u.PostMessageW(W.HWND(dlg[0][0]), 0x111, 6, 0)
    ok = wait((out / "resp_zz.json").exists, 10); time.sleep(.1)
    say("dialog answered from outside", ok, (out / "resp_zz.json").read_text() if ok else str(dlg))
    (out / "quit.txt").write_text("quit"); say("clean quit", wait(lambda: not alive(pid), 10))

    # job object: closing the handle must end REAPER
    job = k.CreateJobObjectW(None, None); lim = (C.c_byte * 144)(); C.c_uint32.from_buffer(lim, 16).value = 0x2000
    k.SetInformationJobObject(job, 9, lim, 144)
    p, pid2, out2 = launch(WORK / "job", WORK / "base"); k.AssignProcessToJobObject(job, p)
    p3, pid3, out3 = launch(WORK / "job2", WORK / "base"); k.AssignProcessToJobObject(job, p3)
    hh = u.OpenDesktopW(DESK, 0, False, ALL)
    r = wait(lambda: pump(hh, pid2) or pump(hh, pid3) or ((out2 / "ready.txt").exists() and (out3 / "ready.txt").exists()), 60)
    say("two REAPERs at once", r)
    k.CloseHandle(job); say("closing the job ends both", wait(lambda: not alive(pid2) and not alive(pid3), 10))


try:
    child_start() if sys.argv[1:] == ["child"] else main()
finally:
    pass
if sys.argv[1:] != ["child"]:
    for f in OUT.glob("*.png"): dump(f)
