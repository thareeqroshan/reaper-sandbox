# Reset between tests

```sh
reaper-sandbox test examples/tests --isolate -j 2 --timeout 90 \
  --install examples/jsfx:Effects/tiny --env EXAMPLES="$PWD/examples"
```

By default each worker clears tracks between files. With `--isolate` every file
gets a fresh portable installation, HOME, virtual display and REAPER process.
The jobs flag limits simultaneous copies. This resets project and process state,
including deferred loops. Files written outside the temporary directory remain.
Use only trusted scripts. Use `--keep` to inspect a temporary installation.

The timeout applies to each instance. Stuck prompts get bounded Escape retries,
never a second confirmation. At the deadline the run fails and the runner
terminates the process, escalating to a kill if necessary.
For multiple instances, screenshots use `shots/shard-N/` and recordings get
a `-shard-N` suffix. Single runs keep their original filenames.

---

[All guides](README.md) · [Repository home](../README.md)
