# Automate REAPER from an editor

Run the MCP server on Ubuntu x86_64 with Python 3.12. In this checkout, set up once.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install . mcp==1.29.0
reaper-sandbox setup --apt
```

The last command uses sudo for system packages. The server itself never uses sudo.
It downloads the pinned REAPER build and extensions on first use if missing.
[REAPER licensing](../README.md#licensing) applies.

For Codex, register the server from the checkout.

```sh
codex mcp add reaper-sandbox -- "$PWD/.venv/bin/python" -I -m reaper_sandbox.editor
```

For other stdio clients, use the absolute path to the same Python executable and
the arguments `["-I", "-m", "reaper_sandbox.editor"]`. Restart the client if needed.
Allow at least a minute for the full demo. Try these requests.

> Use build_session. Show me the arrangement and summarize the checks.

> Use run_lua to make three tracks named Rain, Wind and Thunder. Pan Wind left, check the track count and show me the screen.

Each call starts a separate portable REAPER. Include the whole task in one call.
The demo runs [session.lua](../examples/demos/session.lua). The Lua tool takes a
plain Lua body and exposes the REAPER API plus S.sleep, S.new_track, S.check and
S.log. Set screenshot to false for text only. Checks and logs come back as JSON.
The temporary project is discarded. Files explicitly written elsewhere persist.

**Review Lua before approving a call.** It runs with your host account's permissions.
Use a dedicated environment for untrusted projects. The server uses local stdio only.

---

[All guides](README.md) · [Repository home](../README.md)
