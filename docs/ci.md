# Render stems in GitHub Actions

Save this as `.github/workflows/stems.yml` in a repository with `song.rpp` and its media at the root. Run **Render stems** from the Actions tab. A successful job produces a downloadable `stems` artifact.

```yaml
name: Render stems
on: workflow_dispatch
permissions:
  contents: read
jobs:
  render:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
      - uses: thareeqroshan/reaper-sandbox@v0
        with:
          run: render song.rpp --stems --format flac --out stems/
      - uses: actions/upload-artifact@v4
        with:
          name: stems
          path: stems/
          if-no-files-found: error
```

The [action](../action.yml) runs on Linux. It installs system tools and Python, caches the REAPER download and runs one command. Its `run` input takes arguments **after** `reaper-sandbox`. Quotes group words. Shell variables, pipes and `$(...)` stay literal. For a loop or variable expansion use a normal shell step after the action.

On `windows-latest`, install with `python -m pip install reaper-sandbox`, then run `reaper-sandbox setup` and `reaper-sandbox doctor` directly. See the [native Windows job](../.github/workflows/ci.yml).

## Run tests instead

In a checkout with the example files, replace the render and upload steps with these steps.

```yaml
- uses: thareeqroshan/reaper-sandbox@v0
  with:
    run: doctor
- name: Run Lua tests
  run: |
    reaper-sandbox test examples/tests -j 2 --install examples/jsfx:Effects/tiny \
      --env EXAMPLES="$PWD/examples" --json tests.json
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: test-results
    path: |
      tests.json
      shots/
```

The action collects `shots/` at the end of its own step. Set `shots-artifact` to rename that artifact or `''` to skip it. Upload files made by later steps separately. To override `reaper-version`, supply the matching `reaper-sha256`. See the [repository CI workflow](../.github/workflows/ci.yml) for more examples.

---

[All guides](README.md) · [Repository home](../README.md)
