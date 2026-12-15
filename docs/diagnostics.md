# Failure reports

```sh
reaper-sandbox jsfx tests/fixtures/broken_compile.jsfx --json report.json
```

This fixture should fail. Read `runs[].result.errors` for the failed check, message
and kind. A `jsfx_compile` error lists the sections the execution probe missed.
This is evidence of non-execution, not a parsed compiler message. Inspect the
screenshot for the REAPER diagnostic. Lua failures include a traceback and
source location when available.

Batch JSFX, ReaScript, script and test runs retain calls to
`reaper.ShowConsoleMsg` from the harness Lua environment in `console` (up to
64 KiB or 1024 entries). Check `console_truncated` before relying on completeness.
The first failure requests a full display capture. On success
`failure_screenshot` names the PNG relative to the shots directory.
A killed process cannot report Lua diagnostics. Check the run status and log first.

---

[All guides](README.md) · [Repository home](../README.md)
