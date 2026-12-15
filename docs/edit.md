# Edit a project with a Lua script

```bash
reaper-sandbox session start edit --open song.rpp
reaper-sandbox state -s edit
```

You should see the tracks from your saved project. Use a unique session name and continue only if startup succeeds. This example adds a track at the end and saves a separate project file.

## Apply the edit

Create a new file named `add-drums.lua` with the following contents.

```lua
local before = reaper.CountTracks(0)
reaper.InsertTrackAtIndex(before, true)
local track = reaper.GetTrack(0, before)
reaper.GetSetMediaTrackInfo_String(track, "P_NAME", "Drums", true)
reaper.TrackList_AdjustWindows(false)
reaper.UpdateArrange()
return reaper.CountTracks(0)
```

```bash
reaper-sandbox lua -s edit --file add-drums.lua
reaper-sandbox state -s edit
reaper-sandbox session screenshot -s edit edited.png
```

The script prints the new track count. Check that the last track is Drums. Running the script again adds another track.

## Keep the result

Choose an unused filename beside the original so relative media paths have the same base.

```bash
reaper-sandbox session save -s edit song-with-drums.rpp &&
  reaper-sandbox session stop edit
```

Saving to a filename writes a copy. It does **not** switch the open project to that path or collect its media. A later `session save` without a path writes to the original project. To discard the edit, stop the session without saving.

For an unsaved project based on an existing file, start with `--template song.rpp` instead of `--open song.rpp`. See [sessions](sessions.md) for switching projects and [ReaScript tests](reascript.md) for checking a script in a fresh REAPER.

---

[All guides](README.md) · [Repository home](../README.md)
