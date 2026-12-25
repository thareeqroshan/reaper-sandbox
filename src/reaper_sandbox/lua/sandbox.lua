-- reaper-sandbox helper library, loaded inside the sandboxed REAPER before your harness runs.
--
-- Everything a test needs lives on the table S:
--   S.check(name, ok, detail)   record a pass/fail check (returns ok)
--   S.log(...)                  add a line to the run log
--   S.sleep(seconds)            wait while REAPER keeps running (only inside S.run)
--   S.wait(fn, timeout)         wait until fn() is true (returns false on timeout)
--   S.shot(name, title)         screenshot the newest REAPER window, or one whose title contains `title`
--   S.screen(name)              screenshot the whole virtual screen
--   S.caption(text)             show a caption in the --record video from now on ("" clears it)
--   S.record_start()            start the --record video here (drops the startup before it)
--   S.wait_ready(timeout)       wait until REAPER's startup windows (evaluation reminder) are gone
--   S.new_track(name)           append a track and return it
--   S.clear()                   delete every track in the project
--   S.run(fn)                   run fn(S) as a coroutine inside REAPER's defer loop, then write the results
--   S.env(name)                 read an environment variable passed with --env
--   S.render(path, opts)        offline-render the project (master mix) to a WAV; opts: srate, channels, tail_ms, float
--   S.main_shot(name)           screenshot REAPER's main window
--   S.check(name, ok, detail, data)  data: a table of measured values, kept in the JSON results
--   S.here(path)                a path relative to the running test file (absolute paths are kept)
--   S.open(path)                open a project (.rpp) without prompts; relative paths are from the test file
--   S.render(opts)              render the project; returns the list of files. opts: dir, stems, regions,
--                               format (wav, flac, mp3, ogg), pattern, srate, tail_ms
--   S.cli(...)                  run a reaper-sandbox command and return its JSON as a table, exit code, stderr
--   S.analyze(file)             loudness, peaks, clipping, silence of a WAV (reaper-sandbox audio analyze)
--   S.use(name)                 load a bundled Lua library, e.g. S.use("checks")
--   S.json(text)                decode JSON into Lua tables
-- Results go to $REAPER_SANDBOX_OUT/result.json, which the Python side reads.
local S = {}
local SEP = package.config:sub(1, 1)

function S.env(name)
  if SEP == "\\" then
    local hex = os.getenv("REAPER_SANDBOX_UTF8_" .. name)
    if hex then return (hex:gsub("%x%x", function(pair) return string.char(tonumber(pair, 16)) end)) end
  end
  return os.getenv(name)
end

local OUT = S.env("REAPER_SANDBOX_OUT") or reaper.GetResourcePath()
S.OUT = OUT
S.checks, S.logs = {}, {}

function S.log(...)
  local t = {}
  for i = 1, select("#", ...) do t[#t + 1] = tostring(select(i, ...)) end
  S.logs[#S.logs + 1] = table.concat(t, " ")
end

function S.check(name, ok, detail, data)
  S.checks[#S.checks + 1] = { name = name, ok = not not ok, detail = detail ~= nil and tostring(detail) or "",
                              data = type(data) == "table" and data or nil }
  return ok
end

function S.sleep(s)
  local t = reaper.time_precise() + s
  repeat coroutine.yield() until reaper.time_precise() >= t
end

function S.wait(fn, timeout)
  local t = reaper.time_precise() + (timeout or 5)
  repeat
    if fn() then return true end
    coroutine.yield()
  until reaper.time_precise() >= t
  return false
end

local function file_op(fn, ...)
  local deadline = reaper.time_precise() + 1
  while true do
    local ok, err, code = fn(...)
    if ok then return ok end
    if SEP ~= "\\" or code ~= 13 or not coroutine.isyieldable() or reaper.time_precise() >= deadline then
      error(err, 2)
    end
    coroutine.yield()
  end
end

local function replace(src, dest)
  if SEP == "\\" and reaper.file_exists(dest) then file_op(os.remove, dest) end
  file_op(os.rename, src, dest)
end

local function write_atomic(path, text)
  local f = file_op(io.open, path .. ".tmp", "w")
  assert(f:write(text))
  assert(f:close())
  replace(path .. ".tmp", path)
end
S._write_atomic = write_atomic

-- Python owns the hidden display. Wait for a readable reply, not just a directory entry.
local shotn = 0
function S.shot(name, title)
  shotn = shotn + 1
  local req = OUT .. SEP .. "shotreq_" .. shotn .. ".txt"
  write_atomic(req, name .. "\n" .. (title or "*") .. "\n")
  local ack = OUT .. SEP .. "shotack_" .. shotn .. ".txt"
  local s
  S.wait(function()
    local a = io.open(ack)
    if not a then return false end
    s = a:read("l")
    a:close()
    return s ~= nil
  end, 10)
  s = s or "no ack"
  S.log("shot", name, s)
  return s
end

function S.screen(name) return S.shot(name, "@screen") end
function S.main_shot(name) return S.shot(name, "@main") end

function S.record_start()
  write_atomic(OUT .. SEP .. "recordstart.txt", "start")
  S.sleep(0.15)
end

-- The evaluation reminder only takes input after a countdown; press its "Still Evaluating" button from here too.
local function press_still_evaluating(dlg)
  local btn = reaper.JS_Window_FindChild and reaper.JS_Window_FindChild(dlg, "Still Evaluating", true)
  if btn and reaper.JS_Window_IsWindow(btn) then
    local id = reaper.JS_Window_GetLong(btn, "ID")
    if id and id > 0 then reaper.JS_WindowMessage_Send(dlg, "WM_COMMAND", math.floor(id), 0, 0, 0) end
  end
end

function S.wait_ready(timeout)
  if SEP == "\\" then
    -- The Win32 pump sees only this process. Never search other REAPERs on the user's desktop.
    local ready = OUT .. SEP .. "ui-ready.txt"
    if reaper.file_exists(ready) then return true end
    write_atomic(OUT .. SEP .. "ui-waiting.txt", "")
    return S.wait(function() return reaper.file_exists(ready) end, timeout or 15)
  end
  if not reaper.JS_Window_Find then S.sleep(6) return true end
  local t0 = reaper.time_precise()
  return S.wait(function()
    local dlg = reaper.JS_Window_Find("About REAPER", false)
    if not dlg then return true end
    if reaper.time_precise() - t0 > 5.5 then press_still_evaluating(dlg) end
    return false
  end, timeout or 15)
end

local capn = 0
function S.caption(text)
  capn = capn + 1
  write_atomic(OUT .. SEP .. "captionreq_" .. capn .. ".txt", tostring(text or ""))
  S.log("caption", text)
end

local function is_abs(p) return p:match("^[/\\]") or p:match("^%a:[/\\]") end

function S.here(path)
  if is_abs(path) then return path end
  local file = S.test and S.test.file or ""
  local dir = file:match("^(.*)[/\\]") or "."
  return dir .. SEP .. path
end

function S.open(path)
  local p = S.here(path)
  if not reaper.file_exists(p) then error("S.open: no such project: " .. p, 2) end
  reaper.Main_openProject("noprompt:" .. p)
  S._opened = p
  S.log("open", p)
  return p
end

-- S.render(opts) renders the project into a folder and returns the files; S.render("/abs/out.wav", opts) is the
-- older form: the master mix to one WAV, returning true when it was written.
local FORMATS = { wav = "ZXZhdxgA", flac = "calf", mp3 = "l3pm", ogg = "vggo" }
local stagen = 0
local analyzed = {} -- S.analyze results by file, until the next S.render
function S.render(path, opts)
  if type(path) == "table" or path == nil then
    opts = path or {}
    local dir = opts.dir and S.here(opts.dir) or S.results_dir("renders")
    local fmt = FORMATS[opts.format or "wav"] or error("S.render: unknown format " .. tostring(opts.format), 2)
    stagen = stagen + 1
    local stage = dir .. SEP .. ".stage" .. stagen
    reaper.RecursiveCreateDirectory(stage, 0)
    local pattern = opts.pattern
    if not pattern then
      local parts = {}
      if opts.regions then parts[#parts + 1] = "$region" end
      if opts.stems then parts[#parts + 1] = "$track" end
      pattern = #parts > 0 and table.concat(parts, "-") or "$project"
    end
    local sel = {}
    if opts.stems then
      for i = 0, reaper.CountTracks(0) - 1 do
        local tr = reaper.GetTrack(0, i)
        sel[i] = reaper.IsTrackSelected(tr)
        reaper.SetTrackSelected(tr, true)
      end
    end
    reaper.GetSetProjectInfo_String(0, "RENDER_FILE", stage, true)
    reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", pattern, true)
    reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", fmt, true)
    reaper.GetSetProjectInfo(0, "RENDER_SETTINGS", opts.stems and 3 or 0, true)
    reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", opts.regions and 3 or 1, true)
    reaper.GetSetProjectInfo(0, "RENDER_SRATE", opts.srate or 0, true)
    reaper.GetSetProjectInfo(0, "RENDER_TAILFLAG", (opts.tail_ms or 0) > 0 and 0xFF or 0, true)
    reaper.GetSetProjectInfo(0, "RENDER_TAILMS", opts.tail_ms or 0, true)
    reaper.Main_OnCommand(42230, 0) -- File: Render project, using the most recent render settings, auto-close
    analyzed = {}
    for i, was in pairs(sel) do reaper.SetTrackSelected(reaper.GetTrack(0, i), was) end
    local files = {}
    reaper.EnumerateFiles(stage, -1) -- drop REAPER's cached listing
    local i = 0
    while true do
      local name = reaper.EnumerateFiles(stage, i)
      if not name then break end
      local dest = dir .. SEP .. name
      replace(stage .. SEP .. name, dest)
      files[#files + 1] = dest
      i = i + 1
    end
    os.remove(stage)
    table.sort(files)
    S.log("render", #files .. " file(s) in " .. dir)
    if #files == 0 then return nil, "REAPER rendered nothing (is the project empty?)" end
    return files
  end
  opts = opts or {}
  local dir, name = path:match("^(.*)[/\\]([^/\\]+)%.[wW][aA][vV]$")
  if not dir then error("S.render: path must be an absolute .wav path: " .. tostring(path)) end
  reaper.GetSetProjectInfo_String(0, "RENDER_FILE", dir, true)
  reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", name, true)
  -- "evaw" + bit depth: 24-bit PCM, or 32-bit float with opts.float
  reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", opts.float and "ZXZhdyAA" or "ZXZhdxgA", true)
  reaper.GetSetProjectInfo(0, "RENDER_SETTINGS", 0, true)        -- master mix
  reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", 1, true)      -- entire project
  reaper.GetSetProjectInfo(0, "RENDER_SRATE", opts.srate or 0, true)
  reaper.GetSetProjectInfo(0, "RENDER_CHANNELS", opts.channels or 2, true)
  reaper.GetSetProjectInfo(0, "RENDER_TAILFLAG", (opts.tail_ms or 0) > 0 and 0xFF or 0, true)
  reaper.GetSetProjectInfo(0, "RENDER_TAILMS", opts.tail_ms or 0, true)
  os.remove(path)
  analyzed = {}
  reaper.Main_OnCommand(42230, 0) -- File: Render project, using the most recent render settings, auto-close
  local ok = S.wait(function() return reaper.file_exists(path) end, opts.timeout or 30)
  S.log("render", path, ok and "ok" or "missing")
  return ok
end

function S.new_track(name)
  local n = reaper.CountTracks(0)
  reaper.InsertTrackAtIndex(n, true)
  local tr = reaper.GetTrack(0, n)
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", name or "test", true)
  return tr
end

function S.clear()
  for i = reaper.CountTracks(0) - 1, 0, -1 do reaper.DeleteTrack(reaper.GetTrack(0, i)) end
end

-- Where a test's files go: <results>/<test name>/<sub>, created on first use.
function S.results_dir(sub)
  local root = S.env("REAPER_SANDBOX_RESULTS") or (OUT .. SEP .. "results")
  local dir = root .. SEP .. (S.test and S.test.name or "run") .. (sub and (SEP .. sub) or "")
  reaper.RecursiveCreateDirectory(dir, 0)
  return dir
end

local function shell_quote(v) return "'" .. tostring(v):gsub("'", "'\\''") .. "'" end

local function read_all(path)
  local f = io.open(path, "rb")
  if not f then return "" end
  local s = f:read("a")
  f:close()
  return s
end

-- Avoid cmd.exe parsing entirely: only a fixed command and the interpreter path go on the
-- command line. The per-instance JSON file preserves quotes, percent signs and Unicode paths.
function S._windows_python(command, ...)
  local args = {command}
  for i = 1, select("#", ...) do args[#args + 1] = tostring(select(i, ...)) end
  local py = command == "assertions" and S.env("ASSERT_PYTHON") or S.env("REAPER_SANDBOX_PYTHON")
  local output = OUT .. SEP .. "cli-stdout.txt"
  if reaper.file_exists(output) then file_op(os.remove, output) end
  write_atomic(OUT .. SEP .. "cli-args.json", S._enc(args))
  local response = reaper.ExecProcess('"' .. py .. '" -X utf8 -c "from reaper_sandbox._windows import lua_cli; lua_cli()"', 0)
  local code, err = response:match("^(%-?%d+)\r?\n(.*)$")
  if not code then error("could not start Python: " .. response, 2) end
  return read_all(output), tonumber(code), (err:gsub("%s+$", ""))
end

-- Run the reaper-sandbox command line from inside REAPER: S.cli("audio", "analyze", wav) returns the decoded
-- JSON it printed, its exit code and its stderr. Every command with JSON output works this way. Under
-- `reaper-sandbox test` it runs in the folder the tests were started from.
function S.cli(...)
  if SEP == "\\" then
    local out, code, err = S._windows_python("cli", ...)
    local ok, data = pcall(S.json, out)
    return ok and data or nil, code, err ~= "" and err or out
  end
  local py = os.getenv("REAPER_SANDBOX_PYTHON") or "python3"
  local pypath = os.getenv("REAPER_SANDBOX_PYTHONPATH")
  local cwd = os.getenv("REAPER_SANDBOX_CWD") -- run in the folder `reaper-sandbox test` was started from
  local parts = { cwd and ("cd " .. shell_quote(cwd) .. " &&") or "", pypath and ("PYTHONPATH=" .. shell_quote(pypath)) or "",
                  shell_quote(py), "-m", "reaper_sandbox" }
  for i = 1, select("#", ...) do parts[#parts + 1] = shell_quote(select(i, ...)) end
  local errf = os.tmpname()
  local pipe = assert(io.popen(table.concat(parts, " ") .. " 2>" .. shell_quote(errf)))
  local out = pipe:read("a")
  local _, _, code = pipe:close()
  local err = read_all(errf):gsub("%s+$", "")
  os.remove(errf)
  local ok, data = pcall(S.json, out)
  return ok and data or nil, code or 0, err ~= "" and err or out
end

function S.analyze(file)
  if analyzed[file] then return analyzed[file] end
  local data, _, err = S.cli("audio", "analyze", file)
  if not data then error("S.analyze: " .. tostring(err), 2) end
  analyzed[file] = data
  return data
end

-- Bundled Lua libraries (lua/<name>.lua next to this file), loaded once with S.
local libs = {}
function S.use(name)
  if not libs[name] then
    local dir = (S.env("REAPER_SANDBOX_LIB") or ""):match("^(.*)[/\\]") or "."
    libs[name] = assert(loadfile(dir .. SEP .. name .. ".lua"))(S)
  end
  return libs[name]
end

-- minimal JSON decoder (objects, arrays, strings, numbers, true/false/null)
function S.json(text)
  local pos = 1
  local function ws() pos = text:find("[^ \t\r\n]", pos) or #text + 1 end
  local value
  local function str()
    local out, i = {}, pos + 1
    while true do
      local c = text:sub(i, i)
      if c == "" then error("unterminated string") end
      if c == '"' then pos = i + 1 return table.concat(out) end
      if c == "\\" then
        local e = text:sub(i + 1, i + 1)
        if e == "u" then
          local cp = tonumber(text:sub(i + 2, i + 5), 16)
          if cp >= 0xD800 and cp <= 0xDBFF and text:sub(i + 6, i + 7) == "\\u" then
            cp = 0x10000 + (cp - 0xD800) * 0x400 + (tonumber(text:sub(i + 8, i + 11), 16) - 0xDC00)
            i = i + 6
          end
          out[#out + 1] = utf8.char(cp)
          i = i + 6
        else
          out[#out + 1] = ({ b = "\b", f = "\f", n = "\n", r = "\r", t = "\t" })[e] or e
          i = i + 2
        end
      else
        local j = text:find('["\\]', i) or #text + 1
        out[#out + 1] = text:sub(i, j - 1)
        i = j
      end
    end
  end
  function value()
    ws()
    local c = text:sub(pos, pos)
    if c == "{" then
      local t = {}
      pos = pos + 1 ws()
      if text:sub(pos, pos) == "}" then pos = pos + 1 return t end
      repeat
        ws()
        local k = str()
        ws()
        if text:sub(pos, pos) ~= ":" then error("expected ':' at " .. pos) end
        pos = pos + 1
        t[k] = value()
        ws()
        c = text:sub(pos, pos)
        pos = pos + 1
      until c ~= ","
      if c ~= "}" then error("expected '}' at " .. pos - 1) end
      return t
    elseif c == "[" then
      local t = {}
      pos = pos + 1 ws()
      if text:sub(pos, pos) == "]" then pos = pos + 1 return t end
      repeat
        t[#t + 1] = value()
        ws()
        c = text:sub(pos, pos)
        pos = pos + 1
      until c ~= ","
      if c ~= "]" then error("expected ']' at " .. pos - 1) end
      return t
    elseif c == '"' then
      return str()
    end
    -- The audio CLI reports -Infinity for silence or too little audio to measure loudness.
    if text:sub(pos, pos + 8) == "-Infinity" then pos = pos + 9 return -math.huge end
    if text:sub(pos, pos + 7) == "Infinity" then pos = pos + 8 return math.huge end
    local lit = text:match("^%-?[%d%.eE%+%-]+", pos)
    if lit then pos = pos + #lit return tonumber(lit) end
    for _, w in ipairs({ { "true", true }, { "false", false }, { "null", nil } }) do
      if text:sub(pos, pos + #w[1] - 1) == w[1] then pos = pos + #w[1] return w[2] end
    end
    error("unexpected " .. (c == "" and "end of JSON" or ("'" .. c .. "' at " .. pos)))
  end
  local v = value()
  ws()
  if pos <= #text then error("trailing text at " .. pos) end
  return v
end

-- minimal JSON encoder for the results file
local function enc(v)
  local t = type(v)
  if t == "table" then
    if #v > 0 or next(v) == nil then
      local p = {}
      for i, x in ipairs(v) do p[i] = enc(x) end
      return "[" .. table.concat(p, ",") .. "]"
    end
    local p = {}
    for k, x in pairs(v) do p[#p + 1] = enc(tostring(k)) .. ":" .. enc(x) end
    return "{" .. table.concat(p, ",") .. "}"
  elseif t == "string" then
    return '"' .. v:gsub('[%c"\\]', function(c) return string.format("\\u%04x", c:byte()) end) .. '"'
  elseif t == "boolean" then
    return tostring(v)
  elseif t == "number" then
    return (v ~= v or v == math.huge or v == -math.huge) and "null" or string.format("%.10g", v)
  elseif t == "userdata" or t == "function" then
    return enc(tostring(v))
  end
  return "null"
end
S._enc = enc

-- After the results are written, REAPER stays open until the Python side asks it to quit (quit.txt).
-- Quitting from inside closes REAPER cleanly: the project is swapped for an empty one first, so
-- "File: Quit" has nothing to ask about.
local quit_watch = false
function S._watch_for_quit()
  if quit_watch then return end
  quit_watch = true
  local function poll()
    if reaper.file_exists(OUT .. SEP .. "quit.txt") then
      local empty = OUT .. SEP .. "empty.rpp"
      write_atomic(empty, "<REAPER_PROJECT 0.1\n>\n")
      reaper.Main_openProject("noprompt:" .. empty)
      reaper.Main_OnCommand(40004, 0) -- File: Quit REAPER
      return
    end
    S.defer(poll)
  end
  S.defer(poll)
end

function S.finish()
  write_atomic(OUT .. SEP .. "result.json", enc({ checks = S.checks, log = S.logs }))
  S._watch_for_quit()
end

-- Start audio (Dummy Audio) and log what is available, so every run's log says what it ran on.
function S.boot()
  if SEP == "\\" then assert(S.wait_ready(), "REAPER's startup window did not clear") end
  if reaper.Audio_IsRunning() == 0 then reaper.Audio_Init() end
  S.wait(function() return reaper.Audio_IsRunning() == 1 end, 5)
  S.log("reaper", reaper.GetAppVersion(), "audio", reaper.Audio_IsRunning(),
    "js_api", reaper.JS_Window_Find ~= nil, "imgui", reaper.ImGui_CreateContext ~= nil)
end

-- Run fn(S) inside REAPER's defer loop. Errors become a failed "runner" check instead of a hang.
-- The original reaper.defer is kept in S.defer so harnesses that patch reaper.defer still finish.
S.defer = reaper.defer
function S.run(fn)
  local co = coroutine.create(function()
    S.sleep(0.4)
    S.boot()
    fn(S)
  end)
  local function step()
    local ok, err = coroutine.resume(co)
    if not ok then
      S.check("runner", false, tostring(err) .. "\n" .. debug.traceback(co))
      S.finish()
      return
    end
    if coroutine.status(co) == "dead" then
      S.finish()
      return
    end
    S.defer(step)
  end
  S.defer(step)
end

return S
