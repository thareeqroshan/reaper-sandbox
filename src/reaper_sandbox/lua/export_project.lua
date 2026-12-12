return function(S)
  local snapshot = dofile((S.env("REAPER_SANDBOX_LIB"):gsub("sandbox.lua$", "project.lua")))
  local path = S.env("STATE_PROJECT")
  if path then
    reaper.Main_openProject("noprompt:" .. path)
    local _, loaded = reaper.EnumProjects(-1)
    assert(loaded == path, "REAPER did not open " .. path)
  end
  local setup = S.env("STATE_SETUP")
  if setup then
    local fn = dofile(setup)
    if type(fn) == "function" then fn(S) end
  end
  local f = assert(io.open(assert(S.env("STATE_OUTPUT")), "w"))
  assert(f:write(S._enc(snapshot()), "\n"))
  assert(f:close())
  S.check("project exported", true)
end
