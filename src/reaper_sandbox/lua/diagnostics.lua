-- Attach only to batch checks. Live sessions own their own result protocol.
local S = ...
local console, errors = {}, {}
local original = reaper.ShowConsoleMsg
local bytes = 0
local truncated = false
reaper.ShowConsoleMsg = function(message)
  local text = tostring(message)
  if bytes + #text <= 65536 and #console < 1024 then
    console[#console+1] = text
    bytes = bytes + #text
  else
    truncated = true
  end
  if original then return original(message) end
end
local function describe(check)
  local text = check.detail
  local err = {kind="check", check=check.name, message=text}
  if check.name == "JSFX compiled (every code section ran)" then
    err.kind = "jsfx_compile"
    err.sections = {}
    for section in text:gmatch("@%w+") do table.insert(err.sections, section) end
  elseif text:find("stack traceback:", 1, true) or check.name:match("compiles$")
      or check.name:match(": loads$") or check.name:match("deferred callbacks$") then
    err.kind = "lua"
    err.traceback = text:match("(stack traceback:.*)")
    local file, line = text:match("([^\n]-%.lua):(%d+):")
    err.file, err.line = file, tonumber(line)
  end
  return err
end

local screenshot, attempted
local function capture()
  attempted = true
  local ack = S.screen("failure")
  if ack:match("^ok ") then screenshot = "failure.png" end
end

local check = S.check
function S.check(name, ok, detail, data)
  check(name, ok, detail, data)
  if not ok then
    errors[#errors+1] = describe(S.checks[#S.checks])
    if not attempted and coroutine.isyieldable() then capture() end
  end
  return ok
end

local function publish()
  local data = {checks=S.checks, log=S.logs, errors=errors, console=console, tests=S.tests,
                console_truncated=truncated, failure_screenshot=screenshot}
  local path = S.OUT .. "/result.json"
  local f = assert(io.open(path .. ".tmp", "w"))
  assert(f:write(S._enc(data)))
  assert(f:close())
  assert(os.rename(path .. ".tmp", path))
  S._watch_for_quit()
end

function S.finish()
  if #errors == 0 or attempted then return publish() end
  -- A compile error or a crashed test coroutine cannot yield for a screenshot.
  local co = coroutine.create(capture)
  local function step()
    local ok, err = coroutine.resume(co)
    if not ok then S.log("failure capture", err) end
    if coroutine.status(co) == "dead" then publish() else S.defer(step) end
  end
  step()
end
