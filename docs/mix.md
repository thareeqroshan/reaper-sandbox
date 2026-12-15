# Check loudness and clipping

```bash
reaper-sandbox render song.rpp --out mix/ &&
  reaper-sandbox audio analyze mix/song.wav
```

The second command prints measurements as JSON only if the render succeeds. For an existing WAV, run just the second line with your file's path.

Here are selected readings from a two-second test mix rendered with REAPER 7.86 on Ubuntu. Use your own delivery specification when judging a mix.

```json
{
  "duration_s": 2.0,
  "integrated_lufs": -5.97,
  "peak_dbfs": -5.98,
  "true_peak_dbtp": -5.98,
  "rms_dbfs": -8.99,
  "clipped_samples": 0,
  "silent": false
}
```

| Field | What to check |
| --- | --- |
| `duration_s` and `silent` | Check the length and whether audio was detected before judging levels. |
| `clipped_samples` | Counts samples at or above 0.9999 in absolute amplitude. A nonzero count warrants a listen. Zero cannot rule out distortion earlier in the chain. |
| `peak_dbfs` | The highest sample level relative to digital full scale. |
| `true_peak_dbtp` | An estimate of peaks between samples. Compare this with the delivery ceiling. |
| `integrated_lufs` | Loudness across the program. Compare it with the requested loudness for this delivery. |
| `rms_dbfs` and `crest_db` | Average signal power expressed as a level, and the gap between RMS and peak. |

For a picture of the loudest sections, install FFmpeg and run the following.

```bash
reaper-sandbox audio analyze mix/song.wav --waveform mix/wave.png > mix/report.json
```

Analysis reports values without enforcing a delivery specification. Use [assertions](assertions.md) to turn measurements into pass/fail checks.

---

[All guides](README.md) · [Repository home](../README.md)
