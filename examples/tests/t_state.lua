return function(S)
  if not reaper.GetMasterTrack then S.log("State test requires the native project API") return end
  local snapshot = dofile((S.env("REAPER_SANDBOX_LIB"):gsub("sandbox.lua$", "project.lua")))
  local a, b = S.new_track('Keys "A"'), S.new_track("Bus")
  reaper.CreateTrackSend(a, b)
  reaper.CreateNewMIDIItemInProj(a, 0, 2)
  local id = reaper.AddProjectMarker(0, false, 1, 0, "Cue", -1)
  local fx = reaper.TrackFX_AddByName(a, "ReaEQ", false, -1)
  local state = snapshot()
  local t = state.tracks[1]
  S.check("state retains names", t.name == 'Keys "A"' and #state.tracks == 2)
  S.check("MIDI take", t.items[1].takes[1].midi)
  S.check("send target", t.sends[1].destination == state.tracks[2].guid)
  S.check("effect parameters", fx >= 0 and #t.fx[1].params > 0)
  S.check("marker", state.markers[1].name == "Cue")
  reaper.DeleteProjectMarker(0, id, false)
end
