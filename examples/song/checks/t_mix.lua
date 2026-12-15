-- Render the song and its stems, and check them. The ready-made checks come from S.use("checks");
-- see that library for each check and its options, or copy it to write your own.
return function(S)
  local C = S.use("checks")
  C.mix{
    project = "../song.rpp",
    stems = true,              -- also render every track and check it
    loudness = { -20, -12 },   -- integrated LUFS of the mix
    true_peak = -1,            -- dBTP
    snapshot = true,           -- compare with checks/snapshots/; `reaper-sandbox test checks -u` accepts changes
  }
end
