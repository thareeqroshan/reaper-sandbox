-- Read-only snapshot. Indices match the zero-based REAPER API.
local r = reaper
local function list(n, get)
  local result = {}
  for i = 0, n - 1 do result[i+1] = get(i) end
  return result
end

local function effect(tr, i)
  local _, name = r.TrackFX_GetFXName(tr, i, "")
  local fx = {index=i, name=name, guid=r.TrackFX_GetFXGUID(tr, i),
              enabled=r.TrackFX_GetEnabled(tr, i), offline=r.TrackFX_GetOffline(tr, i)}
  fx.params = list(r.TrackFX_GetNumParams(tr, i), function(p)
    local _, label = r.TrackFX_GetParamName(tr, i, p, "")
    local value, low, high = r.TrackFX_GetParam(tr, i, p)
    local _, formatted = r.TrackFX_GetFormattedParamValue(tr, i, p, "")
    return {index=p, name=label, value=value, min=low, max=high, formatted=formatted,
            normalized=r.TrackFX_GetParamNormalized(tr, i, p)}
  end)
  return fx
end

local function media(item, index)
  local _, guid = r.GetSetMediaItemInfo_String(item, "GUID", "", false)
  local function attr(key) return r.GetMediaItemInfo_Value(item, key) end
  local rec = {index=index, guid=guid, position_s=attr("D_POSITION"),
               length_s=attr("D_LENGTH"), muted=attr("B_MUTE") ~= 0}
  rec.takes = list(r.CountTakes(item), function(i)
    local take = r.GetTake(item, i)
    if not take then return {index=i, empty=true} end
    return {index=i, name=r.GetTakeName(take), midi=r.TakeIsMIDI(take),
            active=take == r.GetActiveTake(item)}
  end)
  return rec
end

local function track(tr, index)
  local _, name = r.GetTrackName(tr)
  local function attr(key) return r.GetMediaTrackInfo_Value(tr, key) end
  local t = {index=index, guid=r.GetTrackGUID(tr), name=name, volume=attr("D_VOL"),
             pan=attr("D_PAN"), muted=attr("B_MUTE") ~= 0, solo=attr("I_SOLO"),
             folder_depth=attr("I_FOLDERDEPTH"), main_send=attr("B_MAINSEND") ~= 0}
  t.items = list(r.CountTrackMediaItems(tr), function(i) return media(r.GetTrackMediaItem(tr,i), i) end)
  t.fx = list(r.TrackFX_GetCount(tr), function(i) return effect(tr,i) end)
  t.sends = list(r.GetTrackNumSends(tr, 0), function(i)
    local function send(key) return r.GetTrackSendInfo_Value(tr, 0, i, key) end
    return {index=i, destination=r.GetTrackGUID(send("P_DESTTRACK")), volume=send("D_VOL"),
            pan=send("D_PAN"), muted=send("B_MUTE") ~= 0, mode=send("I_SENDMODE")}
  end)
  return t
end

local function snapshot()
  local n = r.CountProjectMarkers(0)
  return {
    schema=1, bpm=r.Master_GetTempo(), master=track(r.GetMasterTrack(0), -1),
    tracks=list(r.CountTracks(0), function(i) return track(r.GetTrack(0, i), i) end),
    markers=list(n, function(i)
      local _, region, pos, finish, name, id = r.EnumProjectMarkers3(0, i)
      return {id=id, name=name, region=region, position_s=pos, end_s=region and finish or nil}
    end),
    tempo=list(r.CountTempoTimeSigMarkers(0), function(i)
      local _, pos, _, _, bpm, num, den, linear = r.GetTempoTimeSigMarker(0,i)
      return {position_s=pos, bpm=bpm, numerator=num, denominator=den, linear=linear}
    end)
  }
end

return snapshot
