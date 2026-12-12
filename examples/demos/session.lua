-- Demo: build and mix a small session from a script, with captions for the --record video.
--   reaper-sandbox script examples/demos/session.lua --screen 1280x720x24 --record session.mp4
return function(S)
  local function refresh()
    reaper.TrackList_AdjustWindows(false)
    reaper.UpdateArrange()
  end
  local function colour(r, g, b) return reaper.ColorToNative(r, g, b) | 0x1000000 end

  S.wait_ready()
  S.record_start()
  S.caption("A fresh REAPER on a virtual display, driven by a script")
  S.sleep(1.5)

  -- tracks
  S.caption("Create tracks")
  local spec = {
    { "Kick", 36, colour(222, 98, 74) },
    { "Snare", 38, colour(232, 170, 72) },
    { "Hats", 42, colour(208, 206, 86) },
    { "Bass", 33, colour(96, 186, 120) },
    { "Keys", 60, colour(86, 160, 214) },
    { "Pad", 64, colour(156, 120, 214) },
  }
  local tracks = {}
  for i, t in ipairs(spec) do
    local tr = S.new_track(t[1])
    reaper.SetTrackColor(tr, t[3])
    reaper.SetMediaTrackInfo_Value(tr, "I_HEIGHTOVERRIDE", 58)
    tracks[i] = tr
    refresh()
    S.sleep(0.3)
  end
  S.check("six tracks", reaper.CountTracks(0) == 6)

  -- MIDI
  S.caption("Write MIDI parts")
  local bar = 2.0 -- seconds per bar at 120 BPM
  local patterns = {
    function(b) return { { 0, 36 }, { 0.5, 36 }, { 0.625, 36 } } end,
    function(b) return { { 0.25, 38 }, { 0.75, 38 } } end,
    function(b) local n = {} for k = 0, 7 do n[#n + 1] = { k / 8, 42 } end return n end,
    function(b) local r = ({ 33, 33, 29, 31 })[b % 4 + 1] return { { 0, r }, { 0.375, r }, { 0.5, r + 12 }, { 0.75, r } } end,
    function(b) local r = ({ 57, 57, 53, 55 })[b % 4 + 1] return { { 0, r, 0.45 }, { 0, r + 4, 0.45 }, { 0, r + 7, 0.45 }, { 0.5, r, 0.45 }, { 0.5, r + 3, 0.45 }, { 0.5, r + 7, 0.45 } } end,
    function(b) local r = ({ 69, 69, 65, 67 })[b % 4 + 1] return { { 0, r, 1 }, { 0, r - 5, 1 } } end,
  }
  local bars = 8
  for i, tr in ipairs(tracks) do
    local item = reaper.CreateNewMIDIItemInProj(tr, 0, bars * bar)
    local take = reaper.GetActiveTake(item)
    for b = 0, bars - 1 do
      for _, n in ipairs(patterns[i](b)) do
        local t0 = b * bar + n[1] * bar
        local t1 = t0 + (n[3] or 0.1) * bar
        local p0 = reaper.MIDI_GetPPQPosFromProjTime(take, t0)
        local p1 = reaper.MIDI_GetPPQPosFromProjTime(take, t1)
        reaper.MIDI_InsertNote(take, false, false, p0, p1, 0, n[2], 96, true)
      end
    end
    reaper.MIDI_Sort(take)
    reaper.GetSetMediaItemTakeInfo_String(take, "P_NAME", spec[i][1], true)
    if i == 1 then reaper.Main_OnCommand(40295, 0) end -- View: zoom out project
    refresh()
    S.sleep(0.35)
  end
  reaper.Main_OnCommand(40295, 0)
  refresh()
  S.check("six MIDI items", reaper.CountMediaItems(0) == 6)
  S.sleep(0.8)

  -- MIDI editor
  S.caption("Open a part in the MIDI editor")
  reaper.Main_OnCommand(40289, 0) -- Item: unselect all items
  reaper.SetMediaItemSelected(reaper.GetTrackMediaItem(tracks[5], 0), true)
  reaper.Main_OnCommand(40153, 0) -- Item: open in built-in MIDI editor
  S.sleep(2.2)
  local me = reaper.MIDIEditor_GetActive()
  S.check("MIDI editor opened", me ~= nil)
  if me and reaper.JS_Window_SetPosition then
    reaper.JS_Window_SetPosition(me, 140, 90, 1000, 520)
    S.sleep(0.8)
  end
  S.screen("demo_midi_editor")
  if me then reaper.MIDIEditor_OnCommand(me, 2) end -- File: close window
  S.sleep(0.5)

  -- FX
  S.caption("Add effects")
  for i, tr in ipairs(tracks) do
    reaper.TrackFX_AddByName(tr, "ReaEQ", false, -1)
    if i <= 4 then reaper.TrackFX_AddByName(tr, "ReaComp", false, -1) end
    refresh()
    S.sleep(0.15)
  end
  local eq = reaper.TrackFX_AddByName(tracks[6], "ReaEQ", false, 0)
  reaper.TrackFX_Show(tracks[6], eq, 3) -- float the Pad's ReaEQ
  S.sleep(0.6)
  S.caption("Automate parameters: sweep a ReaEQ band")
  local np = reaper.TrackFX_GetNumParams(tracks[6], eq)
  S.check("ReaEQ has parameters", np > 3, np)
  for k = 0, 40 do
    local x = k / 40
    reaper.TrackFX_SetParamNormalized(tracks[6], eq, 3, 0.2 + 0.6 * x)            -- band 2 frequency
    reaper.TrackFX_SetParamNormalized(tracks[6], eq, 4, 0.5 + 0.35 * math.sin(x * math.pi)) -- band 2 gain
    S.sleep(0.05)
  end
  S.screen("demo_reaeq")
  reaper.TrackFX_Show(tracks[6], eq, 2)
  S.sleep(0.3)

  -- mix
  S.caption("Mix: set levels and pans")
  reaper.Main_OnCommand(40078, 0) -- View: toggle mixer visible
  S.sleep(0.6)
  local target = { 0.0, -2.0, -8.0, -3.0, -6.0, -9.0 }
  local pans = { 0, 0.1, 0.45, 0, -0.35, 0.3 }
  for k = 1, 30 do
    local x = k / 30
    for i, tr in ipairs(tracks) do
      local db = -30 + (target[i] + 30) * x
      reaper.SetMediaTrackInfo_Value(tr, "D_VOL", 10 ^ (db / 20))
      reaper.SetMediaTrackInfo_Value(tr, "D_PAN", pans[i] * x)
    end
    S.sleep(0.05)
  end
  S.check("hats panned right", reaper.GetMediaTrackInfo_Value(tracks[3], "D_PAN") > 0.4)

  -- play
  S.caption("Play")
  reaper.OnPlayButton()
  S.sleep(3.5)
  reaper.OnStopButton()
  S.screen("demo_session")

  S.caption("Every step checked in code: tracks, items, FX, levels")
  local fxcount = 0
  for _, tr in ipairs(tracks) do fxcount = fxcount + reaper.TrackFX_GetCount(tr) end
  S.check("ten effects", fxcount == 10, fxcount)
  S.sleep(2.5)
  S.caption("")
end
