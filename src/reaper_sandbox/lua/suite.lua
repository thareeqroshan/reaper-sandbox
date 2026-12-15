-- reaper-sandbox suite runner: runs every test file named in $REAPER_SANDBOX_TESTS one after another.
--
-- Each test file returns function(S). Checks are prefixed with the test name; the project is cleared between tests
-- (a test that opened a project with S.open leaves an empty project behind). S.test is {name, file} of the test.
-- Inside a test, S.skip(reason) stops it and marks it skipped, and S.xfail(reason) marks it as expected to fail.
-- Every test gets a record in S.tests (name, file, status, seconds, and the checks and log lines it produced).
-- When a test fails and $REAPER_SANDBOX_TRACE is set, its project, a screenshot and its log are saved under
-- $REAPER_SANDBOX_OUT/trace/<test name>/. With $REAPER_SANDBOX_EXITFIRST=1 the run stops at the first failure.
local S = dofile(os.getenv("REAPER_SANDBOX_LIB"))
assert(loadfile((os.getenv("REAPER_SANDBOX_LIB"):gsub("sandbox.lua$", "diagnostics.lua"))))(S)
local list = os.getenv("REAPER_SANDBOX_TESTS") or ""
local trace = os.getenv("REAPER_SANDBOX_TRACE") == "1"
local exitfirst = os.getenv("REAPER_SANDBOX_EXITFIRST") == "1"
local SEP = package.config:sub(1, 1)

local SKIP = {}
function S.skip(reason) error({ [SKIP] = true, reason = tostring(reason or "") }, 0) end
function S.xfail(reason) S._xfail = tostring(reason or "") end

S.tests = {}

local function save_trace(rec)
  local dir = S.OUT .. SEP .. "trace" .. SEP .. rec.name
  reaper.RecursiveCreateDirectory(dir, 0)
  reaper.Main_SaveProjectEx(0, dir .. SEP .. "project.rpp", 0)
  if coroutine.isyieldable() then S.shot("trace" .. SEP .. rec.name .. SEP .. "screen", "@main") end
  local f = io.open(dir .. SEP .. "log.txt", "w")
  if f then
    f:write(rec.name, ": ", rec.status, "\n")
    for i = rec.check_from, rec.check_to do
      local c = S.checks[i]
      f:write(c.ok and "PASS " or "FAIL ", c.name, c.detail ~= "" and ("  -- " .. c.detail) or "", "\n")
    end
    for i = rec.log_from, rec.log_to do f:write("[log] ", S.logs[i], "\n") end
    f:close()
  end
end

S.run(function()
  for path in list:gmatch("[^\n]+") do
    local name = path:match("([^/\\]+)%.lua$") or path
    S.clear()
    S._xfail = nil
    local rec = { name = name, file = path, check_from = #S.checks + 1, log_from = #S.logs + 1 }
    S.test = { name = name, file = path }
    local t0 = reaper.time_precise()
    local skipped
    local fn, err = loadfile(path)
    if not fn then
      S.check(name .. ": loads", false, tostring(err))
    else
      local ok, test = pcall(fn)
      if not ok or type(test) ~= "function" then
        S.check(name .. ": returns function(S)", false, tostring(test))
      else
        -- prefix every check this test records
        local check = S.check
        S.check = function(n, okc, detail, data) return check(name .. ": " .. n, okc, detail, data) end
        local tok, terr = xpcall(test, function(e)
          if type(e) == "table" and e[SKIP] then return e end
          return debug.traceback(e, 2)
        end, S)
        S.check = check
        if not tok then
          if type(terr) == "table" and terr[SKIP] then
            skipped = terr.reason
          else
            S.check(name .. ": ran without error", false, tostring(terr))
          end
        end
      end
    end
    rec.check_to, rec.log_to = #S.checks, #S.logs
    rec.seconds = reaper.time_precise() - t0
    local failed = false
    for i = rec.check_from, rec.check_to do
      if not S.checks[i].ok then failed = true end
    end
    if skipped then
      rec.status, rec.reason = "skipped", skipped
    elseif S._xfail then
      rec.status, rec.reason = failed and "xfailed" or "xpassed", S._xfail
    else
      rec.status = failed and "failed" or "passed"
    end
    S.tests[#S.tests + 1] = rec
    if rec.status == "failed" and trace then save_trace(rec) end
    S.test = nil
    if S._opened then  -- the test opened a project: the next one starts from an empty project again
      local empty = S.OUT .. SEP .. "empty.rpp"
      local f = io.open(empty, "w")
      if f then f:write("<REAPER_PROJECT 0.1\n>\n") f:close() end
      reaper.Main_openProject("noprompt:" .. empty)
      S._opened = nil
    end
    if rec.status == "failed" and exitfirst then break end
  end
  S.clear()
end)
