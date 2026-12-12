-- reaper-sandbox live session: keeps REAPER open and runs Lua commands sent by the Python side.
-- A command is $OUT/cmd_<n>.lua; its reply is $OUT/resp_<n>.json. The chunk receives S as `...` and may return a
-- value (sent back as JSON) or a function(S), which runs with S.sleep/S.wait available.
local S = dofile(os.getenv("REAPER_SANDBOX_LIB"))
local OUT, SEP = S.OUT, package.config:sub(1, 1)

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
  -- REPL-style: try it as an expression first, then as a chunk
  local fn = load("return " .. code, name, "t")
  if fn then return fn end
  return load(code, name, "t")
end

S.run(function(S)
  write_atomic(OUT .. SEP .. "ready.txt", reaper.GetAppVersion())
  local n = 1
  while true do
    local path = OUT .. SEP .. "cmd_" .. n .. ".lua"
    local code = reaper.file_exists(path) and read(path)
    if code then
      os.remove(path)
      S.checks, S.logs = {}, {}
      local fn, err = compile(code, "=cmd" .. n)
      local ok, ret
      if not fn then
        ok, ret = false, err
      else
        ok, ret = xpcall(fn, debug.traceback, S)
        if ok and type(ret) == "function" then ok, ret = xpcall(ret, debug.traceback, S) end
      end
      reaper.UpdateArrange()
      write_atomic(OUT .. SEP .. "resp_" .. n .. ".json", S._enc({
        ok = ok, result = ok and ret or nil, error = (not ok) and tostring(ret) or nil,
        log = S.logs, checks = S.checks,
      }))
      n = n + 1
    elseif reaper.file_exists(OUT .. SEP .. "quit.txt") then
      return
    end
    coroutine.yield()
  end
end)
