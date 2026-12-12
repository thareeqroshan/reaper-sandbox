return function(S)
  S.check("project starts empty", reaper.CountTracks(0) == 0, reaper.CountTracks(0))
  dofile(S.env("EXAMPLES") .. "/scripts/make_tracks.lua")
  S.check("script made five tracks", reaper.CountTracks(0) == 5, reaper.CountTracks(0))
  local _, name = reaper.GetSetMediaTrackInfo_String(reaper.GetTrack(0, 0), "P_NAME", "", false)
  S.check("first track is the SFX folder", name == "SFX", name)
end
