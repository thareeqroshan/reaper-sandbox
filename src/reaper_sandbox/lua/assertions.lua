-- Load with assert(loadfile(path))(S) inside a test.
local S = ...
local A = {}

function A.near(name, actual, expected, tolerance)
  tolerance = tolerance or 1e-6
  local ok = type(actual) == "number" and tolerance >= 0 and tolerance < math.huge
    and math.abs(actual - expected) <= tolerance
  return S.check(name, ok, ("actual=%s expected=%s +/- %s"):format(actual, expected, tolerance))
end

function A.param(name, tr, fx, index, expected, tolerance)
  if fx < 0 or fx >= reaper.TrackFX_GetCount(tr)
    or index < 0 or index >= reaper.TrackFX_GetNumParams(tr, fx) then
    return S.check(name, false, "missing FX or parameter")
  end
  local value = reaper.TrackFX_GetParam(tr, fx, index)
  return A.near(name, value, expected, tolerance)
end

local function quote(v)
  return "'" .. tostring(v):gsub("'", "'\\''") .. "'"
end

-- Keep all WAV parsing and measurement in the package's existing Python implementation.
local function measure(name, mode, ...)
  if package.config:sub(1, 1) == "\\" then
    local report, code, err = S._windows_python("assertions", mode, "--", ...)
    return S.check(name, code == 0, (report .. err):gsub("%s+$", ""))
  end
  local parts = {quote(S.env("ASSERT_PYTHON") or "python3"), "-m reaper_sandbox.assertions", mode, "--"}
  for i = 1, select("#", ...) do parts[#parts+1] = quote(select(i, ...)) end
  local pipe, why = io.popen(table.concat(parts, " ") .. " 2>&1")
  if not pipe then return S.check(name, false, why) end
  local report = pipe:read("a")
  local ok = pipe:close()
  return S.check(name, ok == true, report:gsub("%s+$", ""))
end

function A.metric(name, wav, metric, expected, tolerance)
  return measure(name, "metric", wav, metric, expected, tolerance or 0)
end

function A.reference(name, wav, baseline, threshold)
  return measure(name, "reference", wav, baseline, threshold or -90)
end

return A
