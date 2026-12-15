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
function reaper.RecursiveCreateDirectory(p) os.execute('mkdir -p "' .. p .. '"') return 1 end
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
local render_ext = { evaw = "wav", calf = "flac", l3pm = "mp3", vggo = "ogg" }
function reaper.Main_OnCommand(id)
  if id == 40004 then os.exit(0) end -- File: Quit REAPER
  if id == 42230 and projinfo.RENDER_FILE then
    local fmt = projinfo.RENDER_FORMAT or ""
    local ext = render_ext[fmt] or "wav"
    local data = media and read(media) or ("fake render " .. fmt)
    -- stems (RENDER_SETTINGS & 2) give one file per selected track; regions add a "region" name
    local names = {}
    if ((projinfo.RENDER_SETTINGS or 0) & 2) ~= 0 then
      for _, t in ipairs(tracks) do if t.selected then names[#names + 1] = t.name end end
    else
      names[1] = ""
    end
    local proj = (reaper.projfile or ""):match("([^/]*)%.rpp$") or ""
    for _, tname in ipairs(names) do
      local name = projinfo.RENDER_PATTERN:gsub("%$track", tname):gsub("%$project", proj):gsub("%$region", "Verse")
      local f = io.open(projinfo.RENDER_FILE .. "/" .. name .. "." .. ext, "wb")
      f:write(data) f:close()
    end
  end
end
function reaper.SetTrackSelected(tr, sel) tr.selected = sel end
function reaper.IsTrackSelected(tr) return tr.selected == true end
function reaper.UpdateArrange() end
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
-- session support: inbox listing, project open/save, and what Session.state() reads
function reaper.EnumerateFiles(dir, i)
  if i < 0 then return nil end
  local names, p = {}, io.popen('ls -1 "' .. dir .. '" 2>/dev/null')
  for line in p:lines() do names[#names + 1] = line end
  p:close()
  return names[i + 1]
end
local projfile = ""
function reaper.Main_openProject(name)
  projfile = name:gsub("^noprompt:", ""):gsub("^template:", "")
  reaper.projfile = projfile
  tracks = {}
  for line in (read(projfile) or ""):gmatch("[^\n]+") do
    local tname = line:match('^%s*NAME "(.*)"$')
    if tname then tracks[#tracks + 1] = { name = tname, fx = {} } end
    local file = line:match('^%s*FILE "(.*)"$')  -- the fake renders the project's last media file as its mix
    if file then media = file:sub(1, 1) == "/" and file or ((projfile:match("^(.*)/") or ".") .. "/" .. file) end
  end
end
function reaper.EnumProjects(i) if i == -1 or i == 0 then return {}, projfile end return nil, "" end
function reaper.GetProjectName() return true, (projfile:match("[^/]*$") or "") end
function reaper.Main_SaveProjectEx(_, path)
  local f = assert(io.open(path, "w"))
  f:write("<REAPER_PROJECT 0.1 \"7.0-fake\"\n")
  for _, t in ipairs(tracks) do f:write('  <TRACK\n    NAME "' .. t.name .. '"\n  >\n') end
  f:write(">\n")
  f:close()
end
function reaper.Main_SaveProject() if projfile ~= "" then reaper.Main_SaveProjectEx(0, projfile) end end
function reaper.Master_GetTempo() return 120 end
function reaper.GetPlayState() return 0 end
function reaper.GetCursorPosition() return 0 end
function reaper.GetProjectLength() return 0 end
function reaper.CountMediaItems() return 0 end
function reaper.CountTrackMediaItems() return 0 end
function reaper.GetMediaTrackInfo_Value(_, key) if key == "D_VOL" then return 1 end return 0 end
function reaper.TrackFX_GetCount(tr) return #tr.fx end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.GetTrackName(tr) return true, tr.name end
function reaper.NamedCommandLookup(name) if name == "_SWS_ABOUT" then return 55555 end return 0 end

local startup = RES .. "/Scripts/__startup.lua"
local fn, err = loadfile(startup)
if not fn then io.stderr:write("fake reaper: " .. tostring(err) .. "\n") os.exit(3) end
fn()
-- FAKE_REAPER_REALTIME=1 (live sessions): no step limit, and each step takes real time so files can arrive
local realtime = os.getenv("FAKE_REAPER_REALTIME") == "1"
local steps = 0
while #queue > 0 and (realtime or steps < 20000) do
  local q = queue
  queue = {}
  for _, f in ipairs(q) do f() end
  clock = clock + 0.05
  steps = steps + 1
  if realtime then os.execute("sleep 0.02") end
end
