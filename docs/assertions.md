# Assert parameters and WAVs

Run in a Python environment containing reaper-sandbox. Use absolute WAV paths.
The example checks a plugin parameter and a separate test signal.

```sh
reaper-sandbox audio signal sine input.wav --level -12
reaper-sandbox audio render --input input.wav --out dry.wav
reaper-sandbox script examples/assert_gain.lua --install examples/jsfx:Effects/tiny \
  --env WAV="$PWD/dry.wav" --env BASELINE="$PWD/input.wav" --env ASSERT_PYTHON="$(command -v python3)"
```

[Load the Lua helpers](../examples/assert_gain.lua) inside a test or script.
Each returns the result of S.check with a diagnostic. Parameter indices start at zero.
`A.near(name, actual, expected, tolerance)` and `A.param` use absolute tolerance
(default 1e-6). `A.metric` checks numeric fields from audio analyze, with zero default
tolerance. `A.reference` rejects rate, channel and frame mismatches before the
null test (default residual limit -90 dBFS).

WAV checks synchronously start a Python process per assertion, so use them after
rendering. Set ASSERT_PYTHON for a virtual environment. Python callers can use
`reaper_sandbox.assertions.metric` and `reference` directly for (passed, detail).

---

[All guides](README.md) · [Repository home](../README.md)
