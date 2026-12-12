return function(S)
  local r = reaper
  assert(S.wait_ready(), "REAPER startup did not finish")
  local path = S.env("THEME_PATH")
  r.OpenColorThemeFile(path)
  S.sleep(0.7)
  local loaded = r.GetLastColorThemeFile()
  -- REAPER may copy an external theme into its portable ColorThemes directory.
  local function matches()
    if loaded == path then return true end
    local source <close> = assert(io.open(path, "rb"))
    local installed <close> = assert(io.open(loaded, "rb"))
    while true do
      local a, b = source:read(65536), installed:read(65536)
      if a ~= b then return false end
      if not a then return true end
    end
  end
  if not S.check("theme selected", matches(), loaded) then return end
  local tracks = {}
  for i, name in ipairs({"Ambience", "Foley", "Music", "Voice"}) do
    local track = S.new_track(name)
    tracks[i] = track
    r.SetTrackColor(track, r.ColorToNative(40*i, 150, 210-i*25) | 0x1000000)
    r.SetMediaTrackInfo_Value(track, "I_HEIGHTOVERRIDE", 80)
    r.SetMediaTrackInfo_Value(track, "D_VOL", 1/i)
    r.CreateNewMIDIItemInProj(track, i-1, i+4)
  end
  r.TrackList_AdjustWindows(false)
  r.UpdateArrange()
  local function mixer(on)
    if (r.GetToggleCommandState(40078) == 1) ~= on then r.Main_OnCommand(40078, 0) end
    S.sleep(0.4)
    S.check("mixer visibility", (r.GetToggleCommandState(40078) == 1) == on)
  end
  local function shot(view)
    local ack = S.screen(view)
    S.check(view, ack:match("^ok ") ~= nil, ack)
  end
  mixer(false)
  shot("arrange")
  mixer(true)
  shot("mixer")
  local fx = r.TrackFX_AddByName(tracks[1], "ReaEQ", false, -1)
  assert(fx >= 0, "missing ReaEQ")
  r.TrackFX_Show(tracks[1], fx, 1)
  S.sleep(0.6)
  shot("fx")
end
