# JSON and exit codes

```bash
reaper-sandbox session start report
reaper-sandbox lua -s report --json 'return {tracks = reaper.CountTracks(0)}'
reaper-sandbox session stop report
```

The middle command prints a reply like this. Timing varies.

```json
{
  "schema": "reaper-sandbox/lua/v1",
  "session": "report",
  "seconds": 0.00003,
  "result": {"tracks": 0},
  "log": [],
  "checks": [],
  "ok": true
}
```

## Pick the right output

| Command | How to collect results |
| --- | --- |
| `session start`, `stop`, `list`, `save`, `lua`, `state`, `render` | Add `--json` to print a versioned object on stdout. Redirect stdout to a file if needed. |
| `session use`, `open`, `screenshot` | No JSON flag. Check the exit status. |
| `jsfx`, `reascript`, `script`, `test`, `audio render` | Pass `--json report.json` for a file with `passed`, `failed` and `runs`. Inspect each run's `status` and `result`. |
| `audio analyze`, `audio signal`, `audio null` | Read measurements directly from stdout. |
| `audio render` | Measurements and optional null comparison follow the human-readable run summary on stdout. Use `audio analyze` on the WAV for a standalone JSON object. |

The versioned objects use `reaper-sandbox/KIND/v1`. The session operations above use kinds `session`, `stop`, `sessions` and `save` respectively. A render returns `files` with absolute `path` and `bytes` plus elapsed `seconds`.

For Lua, `ok` describes execution. A successful script can still record failed checks. In plain text a Lua traceback goes to stderr. In JSON mode look in `error`. Startup and argument errors may produce only stderr, so check the exit code before parsing stdout.

## Exit codes for session, lua, state and render

| Code | Meaning |
| --- | --- |
| 0 | Completed successfully. |
| 1 | A check failed or a render could not produce its expected output. |
| 2 | Invalid arguments, missing input or a render output collision. |
| 3 | Environment or session problem, such as a missing installation or exited REAPER. |
| 4 | Timed out waiting for a reply. |
| 5 | Lua execution failed, including a reported render script error. |
| 130 | Interrupted with Ctrl-C. |

Silent signals and perfect nulls can produce `-Infinity` for decibel fields. Strict JSON readers may reject this value.

Other commands have their own conventions. `doctor` returns 1 for missing required tools or REAPER. `audio null` returns 1 when the residual exceeds the threshold. A batch report needs all runs finished, no failed checks and at least one passing check for success. See [failure reports](diagnostics.md).

---

[All guides](README.md) · [Repository home](../README.md)
