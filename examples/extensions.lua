return function(S)
  for _, name in ipairs({"BR_GetMediaTrackByGUID", "ImGui_CreateContext", "JS_Window_Find"}) do
    S.check(name, reaper.APIExists(name))
  end
end
