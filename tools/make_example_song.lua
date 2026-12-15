-- Builds examples/song/song.rpp: eight bars of bass, chords and a lead on ReaSynth, MIDI only (no media files).
-- Run it in a session and save:  reaper-sandbox session start && reaper-sandbox lua --file tools/make_example_song.lua
--                                reaper-sandbox session save examples/song/song.rpp
local BPM, BARS = 120, 8
reaper.SetCurrentBPM(0, BPM, false)
local beat = 60 / BPM

local function synth(tr, settings)
  local fx = reaper.TrackFX_AddByName(tr, "ReaSynth", false, -1)
  for p = 0, reaper.TrackFX_GetNumParams(tr, fx) - 1 do
    local _, name = reaper.TrackFX_GetParamName(tr, fx, p, "")
    for key, v in pairs(settings) do
      if name:lower():find(key, 1, true) then reaper.TrackFX_SetParamNormalized(tr, fx, p, v) end
    end
  end
end

local function track(name, vol_db, pan, settings, notes)
  local i = reaper.CountTracks(0)
  reaper.InsertTrackAtIndex(i, true)
  local tr = reaper.GetTrack(0, i)
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", name, true)
  reaper.SetMediaTrackInfo_Value(tr, "D_VOL", 10 ^ (vol_db / 20))
  reaper.SetMediaTrackInfo_Value(tr, "D_PAN", pan)
  synth(tr, settings)
  local item = reaper.CreateNewMIDIItemInProj(tr, 0, BARS * 4 * beat)
  local take = reaper.GetActiveTake(item)
  for _, n in ipairs(notes) do
    local s = reaper.MIDI_GetPPQPosFromProjTime(take, n[1] * beat)
    local e = reaper.MIDI_GetPPQPosFromProjTime(take, (n[1] + n[2]) * beat)
    reaper.MIDI_InsertNote(take, false, false, s, e, 0, n[3], n[4] or 96, true)
  end
  reaper.MIDI_Sort(take)
  return tr
end

-- Am F C G, one bar each, twice; the lead comes in for the second half
local roots = { 45, 41, 48, 43 }
local chords = { { 57, 60, 64 }, { 53, 57, 60 }, { 55, 60, 64 }, { 55, 59, 62 } }
local bass, pads, lead = {}, {}, {}
for bar = 0, BARS - 1 do
  local c = bar % 4 + 1
  for b = 0, 3 do bass[#bass + 1] = { bar * 4 + b, 0.5, roots[c] - 12, b == 0 and 112 or 90 } end
  for _, p in ipairs(chords[c]) do pads[#pads + 1] = { bar * 4, 3.9, p, 70 } end
end
local melody = { 69, 72, 76, 74, 72, 69, 67, 69 }
for i, p in ipairs(melody) do
  lead[#lead + 1] = { 16 + (i - 1) * 2, 1.5, p, 100 }
end

track("Bass", 0, 0, { attack = 0.0, decay = 0.2, ["square"] = 0.0, ["saw"] = 0.6 }, bass)
track("Chords", -6, -0.3, { attack = 0.3, release = 0.4, ["triangle"] = 0.8 }, pads)
track("Lead", -4, 0.3, { attack = 0.05, ["square"] = 0.5 }, lead)
reaper.TrackFX_AddByName(reaper.GetMasterTrack(0), "ReaEQ", false, -1)
reaper.UpdateArrange()
return reaper.CountTracks(0)
