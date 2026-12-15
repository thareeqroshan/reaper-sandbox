# Test a JSFX

```bash
reaper-sandbox jsfx examples/jsfx/tiny_gain.jsfx --param 0=6 --shot gain --json gain.json
```

Run this from the [repository root](install.md#run-the-repository-examples). REAPER loads [Tiny Gain](../examples/jsfx/tiny_gain.jsfx), sets its first parameter to 6, runs audio and captures `shots/gain.png`. Open `gain.json` to inspect the checks and log.

A visible slider alone cannot tell you whether the code ran. The runner probes JSFX sections for execution. A missed section can indicate a compile problem. This deliberately broken fixture should fail.

```bash
reaper-sandbox jsfx tests/fixtures/broken_compile.jsfx --shot broken --json broken.json
```

![The runner reports missing JSFX sections and REAPER shows a compiler error](media/broken-jsfx.gif)

Look under `runs[].result.errors` and compare the reported sections with the screenshot. See [failure reports](diagnostics.md).

## Check a parameter value

Save the following as `check-gain.lua`.

```lua
return function(S, track, fx)
  local gain = reaper.TrackFX_GetParam(track, fx, 0)
  S.check("Gain stays at 6", math.abs(gain - 6) < 0.000001, gain)
end
```

```bash
reaper-sandbox jsfx examples/jsfx/tiny_gain.jsfx --param 0=6 --eval check-gain.lua
```

Repeat `--param` for more controls. Indexes start at zero. Use `--duration` to allow more audio time before sampling. To check the sound itself, [render a test signal](audio.md).

---

[All guides](README.md) · [Repository home](../README.md)
