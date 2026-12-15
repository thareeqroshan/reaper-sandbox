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
-- Results go to $REAPER_SANDBOX_OUT/result.json, which the Python side reads.
local S = {}
local OUT = os.getenv("REAPER_SANDBOX_OUT") or reaper.GetResourcePath()
local SEP = package.config:sub(1, 1)
S.OUT = OUT
S.checks, S.logs = {}, {}

function S.env(name) return os.getenv(name) end

function S.log(...)
  local t = {}
  for i = 1, select("#", ...) do t[#t + 1] = tostring(select(i, ...)) end
  S.logs[#S.logs + 1] = table.concat(t, " ")
end

function S.check(name, ok, detail)
  S.checks[#S.checks + 1] = { name = name, ok = not not ok, detail = detail ~= nil and tostring(detail) or "" }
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

local function write_atomic(path, text)
  local f = assert(io.open(path .. ".tmp", "w"))
  f:write(text)
  f:close()
  os.rename(path .. ".tmp", path)
end

-- Screenshots are taken by the Python side (it owns the X display): we write a request file and wait for the ack.
local shotn = 0
function S.shot(name, title)
  shotn = shotn + 1
  local req = OUT .. SEP .. "shotreq_" .. shotn .. ".txt"
  write_atomic(req, name .. "\n" .. (title or "*") .. "\n")
  local ack = OUT .. SEP .. "shotack_" .. shotn .. ".txt"
  S.wait(function() return reaper.file_exists(ack) end, 10)
  local a = io.open(ack)
  local s = a and a:read("l") or "no ack"
  if a then a:close() end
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

function S.render(path, opts)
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
local function watch_for_quit()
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
  watch_for_quit()
end

-- Start audio (Dummy Audio) and log what is available, so every run's log says what it ran on.
function S.boot()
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
