# Run REAPER in Docker

```bash
docker build --platform linux/amd64 -t reaper-local .
docker run --rm --platform linux/amd64 \
  -v reaper-cache:/home/runner/.cache \
  -v "$PWD/examples:/work/examples:ro" \
  reaper-local script examples/extensions.lua
```

Run this in Bash from the [repository root](install.md#run-the-repository-examples) with Linux containers enabled. The extension checks should pass. The [image](../Dockerfile) downloads REAPER and extensions at first use and keeps them in the named cache volume. ARM hosts need amd64 emulation.

## Keep a render on the host

Place `song.rpp` and all its media in `projects/`, using relative media paths. Run these commands from the parent folder.

```bash
mkdir -p exports
docker run --rm --platform linux/amd64 \
  -v reaper-cache:/home/runner/.cache \
  -v "$PWD/projects:/work/projects:ro" \
  -v "$PWD/exports:/work/exports" \
  reaper-local render projects/song.rpp --out exports/
```

Look for `exports/song.wav` on the host. The input mount is read-only. The output folder must be writable by the container user (UID 1000). Files elsewhere in the container disappear with `--rm`.

For the published image, substitute `ghcr.io/thareeqroshan/reaper-sandbox` for `reaper-local` in a run command. Use one-shot commands with `docker run --rm`. A live session needs the container to stay running between calls. See [platform and plugin limits](limits.md).

---

[All guides](README.md) · [Repository home](../README.md)
