-- reaper-sandbox session server: keeps REAPER open and runs Lua sent from outside, one command at a time.
--
-- A command is a file $OUT/inbox/<id>.lua (written atomically); the reply is $OUT/resp_<id>.json.
-- Ids sort in the order they were sent. Any process can send a command, so there is no daemon:
-- REAPER itself is the long-lived process, and this loop runs inside its defer loop.
--
-- The chunk gets S (the helper library) as `...` and may return a value, sent back as JSON, or a
-- function(S), which runs as a coroutine so S.sleep, S.wait and S.shot work. A bare expression such as
-- `reaper.CountTracks(0)` is returned as is, REPL-style.
-- $OUT/quit.txt ends the loop.
local S = dofile(os.getenv("REAPER_SANDBOX_LIB"))
local OUT, SEP = S.OUT, package.config:sub(1, 1)
local INBOX = OUT .. SEP .. "inbox"

local function read(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local s = f:read("a")
  f:close()
  return s
end

local function write_atomic(path, text)
  local f = assert(io.open(path .. ".tmp", "w"))
  f:write(text)
  f:close()
  os.rename(path .. ".tmp", path)
end

local function compile(code, name)
  local fn = load("return " .. code, name, "t")
  if fn then return fn end
  return load(code, name, "t")
end

-- the ids waiting in the inbox, oldest first
local function pending()
  reaper.EnumerateFiles(INBOX, -1) -- drop REAPER's cached listing
  local ids, i = {}, 0
  while true do
    local name = reaper.EnumerateFiles(INBOX, i)
    if not name then break end
    local id = name:match("^(.+)%.lua$")
    if id then ids[#ids + 1] = id end
    i = i + 1
  end
  table.sort(ids)
  return ids
end

-- the error and the user's frames, without this server's own frames below them
local function traceback(e)
  local tb = debug.traceback(tostring(e), 2)
  local cut = tb:find("\n%s*%[C%]: in function 'xpcall'")
  return cut and tb:sub(1, cut - 1) or tb
end

local function run_command(id)
  local path = INBOX .. SEP .. id .. ".lua"
  local code = read(path)
  os.remove(path)
  if not code then return end
  S.checks, S.logs = {}, {}
  local started = reaper.time_precise()
  local fn, err = compile(code, "=lua")
  local ok, ret
  if not fn then
    ok, ret = false, err
  else
    ok, ret = xpcall(fn, traceback, S)
    if ok and type(ret) == "function" then ok, ret = xpcall(ret, traceback, S) end
  end
  reaper.UpdateArrange()
  local result, err_text = nil, nil
  if ok then result = ret else err_text = tostring(ret) end
  write_atomic(OUT .. SEP .. "resp_" .. id .. ".json", S._enc({
    ok = ok, result = result, error = err_text,
    log = S.logs, checks = S.checks, seconds = reaper.time_precise() - started,
  }))
end

S.run(function(S)
  -- close the evaluation reminder first, or it stays on top of the window in every screenshot
  if reaper.JS_Window_Find then S.wait_ready() end
  write_atomic(OUT .. SEP .. "ready.txt", reaper.GetAppVersion())
  while not reaper.file_exists(OUT .. SEP .. "quit.txt") do
    for _, id in ipairs(pending()) do run_command(id) end
    coroutine.yield()
  end
end)
