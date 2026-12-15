# Render stems for a folder of projects

```bash
(
  shopt -s nullglob nocaseglob
  projects=(projects/*.rpp)
  if (( ${#projects[@]} == 0 )); then
    echo "No .rpp projects found in projects/" >&2
    exit 2
  fi
  for project in "${projects[@]}"; do
    name=$(basename "$project")
    echo "Rendering $name"
    reaper-sandbox render "$project" --stems --format flac \
      --out "stems/${name%.*}/" || exit "$?"
  done
)
```

Paste the whole block into Bash from the folder **above** `projects/`. It processes each RPP in that folder, including uppercase extensions and names containing spaces. It leaves subfolders alone. Each project opens in its own temporary REAPER.

For `projects/Song One.rpp` and `projects/Song Two.rpp`, both with a Bass track, expect `stems/Song One/Bass.flac` and `stems/Song Two/Bass.flac`.

The loop stops at the first error. Completed exports stay on disk. To retry one song, [render it separately](render.md) with a fresh output folder. To make one WAV mix per project, replace the two-line render command inside the loop with this line.

```bash
reaper-sandbox render "$project" --out mixes/ || exit "$?"
```

Keep the surrounding parentheses so an error exits the loop's subshell and leaves your terminal open.

---

[All guides](README.md) · [Repository home](../README.md)
