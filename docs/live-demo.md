# Run the website demo

A visitor presses **Run the mix in the cloud**. One POST launches the checked-in
[session script](../examples/demos/session.lua) in a temporary directory.
After REAPER exits, the response contains the check names, outcomes and three
PNG images in mixer, MIDI and ReaEQ order. Nothing is uploaded by the visitor.

## Private test

Use one dedicated Ubuntu x86_64 machine with Git and Python 3.12 including
venv. Confirm the [REAPER terms](../README.md#licensing) cover the intended
use before offering public access. Keep the runner separate from personal
projects. From the repository root, as an unprivileged user, run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install . gunicorn==27.0.1
reaper-sandbox setup --apt
reaper-sandbox doctor
DEMO_ORIGIN=http://localhost:4321 gunicorn --bind 127.0.0.1:8123 --workers 1 --threads 4 --timeout 110 tools.live_demo:application
```

Setup uses sudo for missing display packages. In the website checkout start
`PUBLIC_REAPER_DEMO_URL=http://127.0.0.1:8123/mix npm run dev` and open
`http://localhost:4321/tools/reaper-sandbox/`. The origin must match exactly.
Run the mix. Check that the three views open and save as PNGs. Repeat
during a run to see a busy response.

## Hosting

- Serve only POST and OPTIONS at /mix via an HTTPS reverse proxy. Keep the
  runner on loopback, cap request bodies at the proxy, disable response
  caching, allow 100 seconds for the upstream and apply per-client limits.
  Enforce a host-level usage ceiling. The origin check is a browser control,
  not authentication. Anyone can submit the fixed request.
- Keep one machine, one worker and no autoscaling. One request can run at a
  time. A second request gets 409 while active or 429 within a minute of
  starting. These limits are process-local and reset at restart.
- Run in a dedicated environment with resource limits and a read-only
  checkout. Keep private files and deployment credentials off the runner.
  Allow temporary storage and Xvfb. No external network access is needed
  by the demo after setup.
- Set DEMO_ORIGIN to the exact HTTPS website origin without a trailing slash.
  Set PUBLIC_REAPER_DEMO_URL to the full public HTTPS endpoint ending in /mix
  when building the website. This URL is public. Leave it unset to show only
  the tutorials. To stop accepting runs, stop the worker or unset DEMO_ORIGIN
  and restart. Rebuild the site without the endpoint to hide the button.
