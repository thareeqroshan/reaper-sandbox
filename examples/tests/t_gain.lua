-- Example test: each test file returns function(S). See the README for everything on S.
return function(S)
  local tr = S.new_track("gain test")
  local fx = reaper.TrackFX_AddByName(tr, "JS:tiny/tiny_gain.jsfx", false, -1)
  if not S.check("Tiny Gain loads", fx >= 0) then return end
  reaper.TrackFX_SetParam(tr, fx, 0, 6)
  S.sleep(0.3)  -- let audio run
  S.check("gain parameter holds its value", math.abs(reaper.TrackFX_GetParam(tr, fx, 0) - 6) < 1e-6)
  local _, name = reaper.TrackFX_GetParamName(tr, fx, 0)
  S.check("first parameter is Gain", name:find("Gain") ~= nil, name)
end
