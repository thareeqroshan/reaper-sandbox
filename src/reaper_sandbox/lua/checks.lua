-- Ready-made checks for test files, built only on the public helpers in sandbox.lua (S.check, S.analyze, S.cli,
-- S.render, S.open, S.here). Load them with `local C = S.use("checks")`. Copy this file into your repo and load
-- it with `assert(loadfile(S.here("my_checks.lua")))(S)` to change or extend it.
--
-- Every check records one S.check with the measured values as data, and returns ok, value.
--
--   Audio (file = a WAV, e.g. one that S.render returned):
--   C.loudness(file, {min = -16, max = -12})   integrated loudness (LUFS) within a range
--   C.true_peak(file, {max = -1})              true peak (dBTP) at or below max
--   C.no_clipping(file)                        no samples at full scale
--   C.not_silent(file)                         there is sound in it
--   C.no_dropouts(file, {max_s = 1})           no silence longer than max_s between the first and last sound
--   C.snapshot(file, {tolerance = 0.5})        matches its committed snapshot (reaper-sandbox audio snapshot);
--                                              `reaper-sandbox test -u` writes or accepts snapshots
--   Project (the open project):
--   C.media_online()                           every item's media file exists
--   C.fx_online()                              no FX is offline or failed to load
--   C.no_solo()                                no track is left soloed
--   All together:
--   C.mix{project = "song.rpp", stems = true, loudness = {-16, -12}, true_peak = -1, snapshot = true}
local S = ...
local C = {}

local function base(file) return (file:match("([^/\\]+)$") or file) end
local function fmt(v) return type(v) == "number" and string.format("%.1f", v) or tostring(v) end

function C.loudness(file, o)
  o = o or {}
  local v = S.analyze(file).integrated_lufs
  local lo, hi = o.min or -math.huge, o.max or math.huge
  local ok = type(v) == "number" and v >= lo and v <= hi
  return S.check("loudness " .. base(file), ok, ("%s LUFS (allowed %s to %s)"):format(fmt(v), fmt(o.min or "any"), fmt(o.max or "any")),
    { value = v, unit = "LUFS", min = o.min, max = o.max, file = file }), v
end

function C.true_peak(file, o)
  local max = (o and o.max) or -1
  local v = S.analyze(file).true_peak_dbtp
  local ok = type(v) == "number" and v <= max
  return S.check("true peak " .. base(file), ok, ("%s dBTP (max %s)"):format(fmt(v), fmt(max)),
    { value = v, unit = "dBTP", max = max, file = file }), v
end

function C.no_clipping(file)
  local v = S.analyze(file).clipped_samples
  return S.check("no clipping " .. base(file), v == 0, v == 0 and "no clipped samples" or (v .. " clipped samples"),
    { value = v, unit = "samples", file = file }), v
end

function C.not_silent(file)
  local a = S.analyze(file)
  return S.check("not silent " .. base(file), not a.silent, a.silent and "the render is silent" or
    ("sound from %s s to %s s"):format(fmt(a.sound_start_s), fmt(a.sound_end_s)), { value = not a.silent, file = file }), not a.silent
end

function C.no_dropouts(file, o)
  local max = (o and o.max_s) or 1
  local v = S.analyze(file).longest_silence_s or 0
  return S.check("no dropouts " .. base(file), v <= max, ("longest silence inside %s s (max %s s)"):format(fmt(v), fmt(max)),
    { value = v, unit = "s", max = max, file = file }), v
end

-- Snapshots live next to the test: snapshots/<test name>/<file name>.json. Commit them.
function C.snapshot(file, o)
  o = o or {}
  local name = o.name or base(file):gsub("%.[^.]+$", "")
  local snap = S.here("snapshots" .. "/" .. (S.test and S.test.name or "run") .. "/" .. name .. ".json")
  local args = { "audio", "snapshot", file, snap, "--tolerance", tostring(o.tolerance or 0.5) }
  if o.floor then args[#args + 1] = "--floor" args[#args + 1] = tostring(o.floor) end
  if os.getenv("REAPER_SANDBOX_UPDATE_SNAPSHOTS") == "1" then args[#args + 1] = "--update" end
  local res, code, err = S.cli(table.unpack(args))
  if not res then return S.check("snapshot " .. name, false, err), nil end
  res.schema = nil
  return S.check("snapshot " .. name, res.ok, res.summary, res), res
end

local function each_take(fn)
  for t = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, t)
    for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
      local take = reaper.GetActiveTake(reaper.GetTrackMediaItem(tr, i))
      if take then fn(tr, take) end
    end
  end
end

function C.media_online()
  local missing = {}
  each_take(function(_, take)
    local src = reaper.GetMediaItemTake_Source(take)
    local path = src and reaper.GetMediaSourceFileName(src, "") or ""
    if path ~= "" and not reaper.file_exists(path) then missing[#missing + 1] = path end
  end)
  return S.check("media online", #missing == 0, #missing == 0 and "every media file is there" or
    (#missing .. " missing: " .. table.concat(missing, ", ")), { missing = missing }), missing
end

function C.fx_online()
  local bad = {}
  for t = reaper.GetMasterTrack and -1 or 0, reaper.CountTracks(0) - 1 do
    local tr = t < 0 and reaper.GetMasterTrack(0) or reaper.GetTrack(0, t)
    for i = 0, reaper.TrackFX_GetCount(tr) - 1 do
      if reaper.TrackFX_GetOffline(tr, i) then
        local _, name = reaper.TrackFX_GetFXName(tr, i, "")
        local _, tname = reaper.GetTrackName(tr)
        bad[#bad + 1] = tname .. ": " .. name
      end
    end
  end
  return S.check("fx online", #bad == 0, #bad == 0 and "every FX loaded" or (#bad .. " offline: " .. table.concat(bad, ", ")),
    { offline = bad }), bad
end

function C.no_solo()
  local soloed = {}
  for t = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, t)
    if reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") ~= 0 then
      local _, name = reaper.GetTrackName(tr)
      soloed[#soloed + 1] = name
    end
  end
  return S.check("no solo", #soloed == 0, #soloed == 0 and "no track is soloed" or ("soloed: " .. table.concat(soloed, ", ")),
    { soloed = soloed }), soloed
end

-- Open a project, check it, render it (and its stems) and check the audio. Returns the rendered files.
-- o.project: the .rpp (relative to the test file); without it, the open project is used.
-- o.loudness = {min, max}, o.true_peak = max dBTP (default -1; false to skip), o.snapshot = true or {tolerance},
-- o.stems = true to also render and check each track (stems get clipping, silence and snapshot checks).
function C.mix(o)
  o = o or {}
  if o.project then S.open(o.project) end
  C.media_online()
  C.fx_online()
  C.no_solo()
  local files = S.render({ format = "wav", tail_ms = o.tail_ms }) or {}
  if not S.check("rendered", #files > 0, #files .. " file(s)") then return files end
  local snap = o.snapshot
  if snap == true then snap = {} end
  for _, f in ipairs(files) do
    C.not_silent(f)
    C.no_clipping(f)
    if o.loudness then C.loudness(f, { min = o.loudness[1], max = o.loudness[2] }) end
    if o.true_peak ~= false then C.true_peak(f, { max = o.true_peak or -1 }) end
    if snap then C.snapshot(f, snap) end
  end
  if o.stems then
    local stems = S.render({ stems = true, dir = S.results_dir("renders/stems") }) or {}
    for _, f in ipairs(stems) do
      files[#files + 1] = f
      C.no_clipping(f)
      if snap then C.snapshot(f, { tolerance = snap.tolerance, name = "stems/" .. base(f):gsub("%.[^.]+$", "") }) end
    end
  end
  return files
end

return C
