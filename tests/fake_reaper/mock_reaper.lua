-- A tiny stand-in for REAPER, used only by reaper-sandbox's own tests on machines without REAPER.
-- It implements just enough of the ReaScript API for the harnesses, runs __startup.lua, then pumps reaper.defer
-- callbacks on a virtual clock (50 ms per step) until none are left.
local RES = os.getenv("FAKE_REAPER_RES") or "."
local clock = 0
local queue = {}
local tracks = {}
local audio = 0

local function read(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local s = f:read("a")
  f:close()
  return s
end

local function jsfx_sliders(src)
  local sliders = {}
  for line in src:gmatch("[^\n]+") do
    local def, name = line:match("^slider%d+:([%-%d%.]+)[^>]*>%-?(.*)$")
    if def then sliders[#sliders + 1] = { name = name, value = tonumber(def) or 0 } end
  end
  return sliders
end

-- stands in for EEL2's compiler: unbalanced brackets in the code (comments stripped) count as a compile error
local function jsfx_compiles(src)
  local code = src:gsub("//[^\n]*", ""):gsub("/%*.-%*/", "")
  local depth = 0
  for c in code:gmatch("[%(%)]") do
    depth = depth + (c == "(" and 1 or -1)
    if depth < 0 then return false end
  end
  return depth == 0
end

local gmem = {}

reaper = {}
function reaper.gmem_attach(_) end
function reaper.gmem_write(i, v) gmem[i] = v end
function reaper.gmem_read(i) return gmem[i] or 0 end
function reaper.OnPlayButton() end
-- rendering: the fake "renders" by copying the last inserted media file (a passthrough mix)
local projinfo, media = {}, nil
function reaper.GetSetProjectInfo(_, k, v, set) if set then projinfo[k] = v end return projinfo[k] or 0 end
function reaper.GetSetProjectInfo_String(_, k, v, set) if set then projinfo[k] = v end return true, projinfo[k] or "" end
function reaper.SetOnlyTrackSelected() end
function reaper.SetEditCurPos() end
function reaper.InsertMedia(p) media = p return 1 end
function reaper.Main_OnCommand(id)
  if id == 42230 and media and projinfo.RENDER_FILE then
    local src = read(media)
    local f = io.open(projinfo.RENDER_FILE .. "/" .. projinfo.RENDER_PATTERN .. ".wav", "wb")
    f:write(src) f:close()
  end
end
function reaper.OnStopButton() end
function reaper.GetTrackStateChunk() return true, "" end
function reaper.time_precise() return clock end
function reaper.defer(fn) queue[#queue + 1] = fn end
function reaper.GetAppVersion() return "7.0-fake/linux-x86_64" end
function reaper.GetResourcePath() return RES end
function reaper.Audio_IsRunning() return audio end
function reaper.Audio_Init() audio = 1 end
function reaper.file_exists(p) local f = io.open(p, "r") if f then f:close() return true end return false end
function reaper.get_action_context() return false, "", 0, 0, 0, 0, 0, "" end
function reaper.CountTracks() return #tracks end
function reaper.GetTrack(_, i) return tracks[i + 1] end
function reaper.InsertTrackAtIndex(i) table.insert(tracks, i + 1, { name = "", fx = {} }) end
function reaper.DeleteTrack(tr) for i, t in ipairs(tracks) do if t == tr then table.remove(tracks, i) return end end end
function reaper.GetSetMediaTrackInfo_String(tr, key, val, set) if set then tr.name = val end return true, tr.name end
function reaper.TrackFX_AddByName(tr, name, _, _)
  local rel = name:gsub("^JS:", "")
  local src = read(RES .. "/Effects/" .. rel)
  if not src then return -1 end
  tr.fx[#tr.fx + 1] = { name = name, sliders = jsfx_sliders("\n" .. src) }
  -- like REAPER, each section compiles on its own, and every section that compiles runs
  local sections, cur = {}, nil
  for line in (src .. "\n"):gmatch("([^\n]*)\n") do
    if line:match("^@%a") then cur = {}; sections[#sections + 1] = cur
    elseif cur then cur[#cur + 1] = line end
  end
  for _, lines in ipairs(sections) do
    local code = table.concat(lines, "\n")
    local slot, val = code:match("^gmem%[(%d+)%] = (%d+);")
    if slot and jsfx_compiles(code) then gmem[tonumber(slot)] = tonumber(val) end
  end
  return #tr.fx - 1
end
function reaper.TrackFX_GetNumParams(tr, fx) return #tr.fx[fx + 1].sliders + 2 end -- + bypass, wet
function reaper.TrackFX_GetFXName(tr, fx) return true, tr.fx[fx + 1].name end
function reaper.TrackFX_GetParam(tr, fx, p) local s = tr.fx[fx + 1].sliders[p + 1] return s and s.value or 0 end
function reaper.TrackFX_SetParam(tr, fx, p, v) local s = tr.fx[fx + 1].sliders[p + 1] if s then s.value = v end return true end
function reaper.TrackFX_GetParamName(tr, fx, p) local s = tr.fx[fx + 1].sliders[p + 1] return true, s and s.name or "Wet" end
function reaper.TrackFX_Show() end
function reaper.ShowConsoleMsg(s) io.stdout:write(s) end
function reaper.Undo_BeginBlock() end
function reaper.Undo_EndBlock() end

local startup = RES .. "/Scripts/__startup.lua"
local fn, err = loadfile(startup)
if not fn then io.stderr:write("fake reaper: " .. tostring(err) .. "\n") os.exit(3) end
fn()
local steps = 0
while #queue > 0 and steps < 20000 do
  local q = queue
  queue = {}
  for _, f in ipairs(q) do f() end
  clock = clock + 0.05
  steps = steps + 1
end
