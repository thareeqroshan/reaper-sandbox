# Run a Lua test suite

```bash
reaper-sandbox test examples/tests -j 2 --install examples/jsfx:Effects/tiny \
  --env EXAMPLES="$PWD/examples" --json tests.json
```

From the [repository root](install.md#run-the-repository-examples), this runs the [example tests](../examples/tests) across up to two REAPER instances. The install flag makes Tiny Gain available under the name the tests expect. The report lists totals and a `runs` entry per worker run.

## Write a test

Save this as `t_drums.lua`.

```lua
return function(S)
  local before = reaper.CountTracks(0)
  S.new_track("Drums")
  local after = reaper.CountTracks(0)
  S.check("Added one track", after == before + 1, after)
end
```

```bash
reaper-sandbox test t_drums.lua
```

Look for a passing check named Added one track. To run one harness directly, use `reaper-sandbox script t_drums.lua`.

## Choose files and workers

- A directory selects `t_*.lua` and `test_*.lua` directly inside it. Pass additional directories explicitly for nested suites.
- `-k gain` keeps filenames containing `gain`. `-j 2` limits parallel workers to two.
- Workers clear tracks between files. For fresh settings and no leftover deferred loops, use [`--isolate`](isolation.md).
- To diagnose failures, inspect [run status and screenshots](diagnostics.md) before counting checks. For richer tests use the [Lua helpers](lua.md) and [audio assertions](assertions.md).

---

[All guides](README.md) · [Repository home](../README.md)
