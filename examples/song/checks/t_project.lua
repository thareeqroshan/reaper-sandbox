-- Checks can look at anything in the project with the ReaScript API. These are the house rules of this song.
return function(S)
  S.open("../song.rpp")
  local bpm = reaper.Master_GetTempo()
  S.check("tempo is 120 BPM", math.abs(bpm - 120) < 0.01, bpm .. " BPM", { value = bpm, unit = "BPM" })
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local _, name = reaper.GetTrackName(tr)
    S.check("track " .. (i + 1) .. " is named", not name:match("^Track %d+$"), name)
    local muted = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") ~= 0
    S.check(name .. " is not muted", not muted)
  end
  S.use("checks").fx_online()
end
