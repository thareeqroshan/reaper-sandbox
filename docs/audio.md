# Compare audio before and after an effect

```bash
reaper-sandbox audio signal sine input.wav --level -12
reaper-sandbox audio render --input input.wav --jsfx examples/jsfx/tiny_gain.jsfx \
  --param 0:0=6 --out gain.wav
```

Run from the [repository root](install.md#run-the-repository-examples) with fresh output paths. The first command makes a two-second, 1 kHz sine wave. The second runs [Tiny Gain](../examples/jsfx/tiny_gain.jsfx) in REAPER and prints input and output measurements. Look for an output peak near −6 dBFS, about 6 dB above the input.

`audio render` processes a WAV or a generated signal. Use [render](render.md) for a whole RPP project. **Choose a new WAV path** because the audio harness can replace an existing output.

## Build a chain

```bash
reaper-sandbox audio render --signal sweep --seconds 5 --jsfx examples/jsfx/tiny_gain.jsfx \
  --param 0:0=-3 --fx ReaEQ --float --out sweep-eq.wav
```

The runner inserts all `--jsfx` files in order, then all named `--fx` effects. In `0:0=-3` the first zero selects the first effect and the second selects its first parameter. The render uses the input rate. Generated signals here use 48 kHz. For other rates create a WAV first with `audio signal --sr`.

## Compare with an approved render

```bash
reaper-sandbox audio null gain.wav approved.wav --threshold -90
```

A null test subtracts corresponding samples. If the peak difference exceeds −90 dBFS, this command exits 1. Read `residual_peak_dbfs` and `length_mismatch_frames`. To compare during rendering, pass `--reference approved.wav` to `audio render`.

The null test compares only overlapping frames and channels and ignores sample-rate metadata. A pass can hide a missing tail. Use [A.reference](assertions.md) for strict rate, length and channel checks. [Check a mix](mix.md) explains the other measurements.

---

[All guides](README.md) · [Repository home](../README.md)
