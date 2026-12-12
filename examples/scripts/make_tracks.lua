-- @noindex
-- Example ReaScript: adds a folder with four child tracks.
reaper.Undo_BeginBlock()
local base = reaper.CountTracks(0)
for i = 0, 4 do
  reaper.InsertTrackAtIndex(base + i, true)
  local tr = reaper.GetTrack(0, base + i)
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", i == 0 and "SFX" or ("Layer " .. i), true)
end
reaper.Undo_EndBlock("Create SFX folder", -1)
