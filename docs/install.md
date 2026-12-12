# First run

With uv and Git on Ubuntu x86_64, run this from a directory containing a trusted JSFX.
The optional `--apt` authorizes sudo for missing system packages.

```sh
uvx --python 3.12 --from git+https://github.com/thareeqroshan/reaper-sandbox reaper-sandbox-quick --apt jsfx gain.jsfx --shot gain
```

With no command the quick launcher checks the installation. It caches REAPER,
SWS, ReaImGui and js_ReaScriptAPI under `~/.cache/reaper-sandbox`. A lock
serializes concurrent quick launches during setup. Use `reaper-sandbox setup`
for explicit setup. Follow REAPER's evaluation and licensing terms.

## Docker Desktop or Docker Engine

From a repository checkout with Linux containers enabled, run:

```sh
docker build --platform linux/amd64 -t reaper-local .
docker run --rm --platform linux/amd64 -v reaper-cache:/home/runner/.cache -v "${PWD}/examples:/work/examples:ro" reaper-local script examples/extensions.lua
```

The example checks all three extensions inside REAPER. The image downloads them
at first run. On ARM hosts the runtime needs amd64 emulation. Use a writable
mount owned by container UID 1000 for persistent screenshots. No published
image or package registry is required.
