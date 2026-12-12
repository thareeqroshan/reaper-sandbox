-- reaper-sandbox suite runner: runs every test file named in $REAPER_SANDBOX_TESTS one after another.
-- Each test file returns function(S). Checks are prefixed with the test name; the project is cleared between tests.
local S = dofile(os.getenv("REAPER_SANDBOX_LIB"))
assert(loadfile((os.getenv("REAPER_SANDBOX_LIB"):gsub("sandbox.lua$", "diagnostics.lua"))))(S)
local list = os.getenv("REAPER_SANDBOX_TESTS") or ""

S.run(function()
  for path in list:gmatch("[^\n]+") do
    local name = path:match("([^/\\]+)%.lua$") or path
    S.clear()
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
        S.check = function(n, okc, detail) return check(name .. ": " .. n, okc, detail) end
        local tok, terr = xpcall(test, debug.traceback, S)
        S.check = check
        if not tok then S.check(name .. ": ran without error", false, tostring(terr)) end
      end
    end
  end
  S.clear()
end)
