# Check a theme

Use a trusted .ReaperTheme file or .ReaperThemeZip. Keep any external assets beside the theme.

```sh
python -m reaper_sandbox.theme Original.ReaperThemeZip --out baseline
python -m reaper_sandbox.theme Candidate.ReaperThemeZip --baseline baseline --out current --max-pixels 20
```

On Windows, install FFmpeg for `--baseline`. The runner checks the selected theme path and captures arrange, mixer and FX at
1280×720. Review the first set before accepting it as a baseline. Use the same
fonts, REAPER version and display environment for both runs. The comparison
includes window decorations. Each view has its own changed-pixel allowance,
zero by default. Missing references, mismatched sizes or excessive differences
fail the command. Inspect JSON on stdout and the diff PNGs in the output folder.

---

[All guides](README.md) · [Repository home](../README.md)
