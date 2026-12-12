return function(S)
  local path = S.env("REAPER_SANDBOX_LIB"):gsub("sandbox.lua$", "assertions.lua")
  local A = assert(loadfile(path))(S)
  local track = S.new_track("Gain")
  local fx = reaper.TrackFX_AddByName(track, "JS:tiny/tiny_gain.jsfx", false, -1)
  if not S.check("loaded", fx >= 0) then return end
  reaper.TrackFX_SetParam(track, fx, 0, 6)
  A.param("gain held", track, fx, 0, 6)
  local wav = assert(S.env("WAV"))
  A.metric("sine peak", wav, "peak_dbfs", -12, 0.1)
  A.reference("matches reference", wav, assert(S.env("BASELINE")), -90)
end
