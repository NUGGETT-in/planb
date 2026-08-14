# the plan B extension (phase 2 capture)

The extension replaces the manual HAR export for pre-send checks. Same pipeline,
new front door: it observes the campaign draft your own dashboard session loads,
packages it as a synthetic HAR, and posts it to the plan B server's `/api/check`.

The hard lines hold by construction:

- **read-only** — it never makes a request of its own, never modifies one,
  never touches the page. It only watches responses the dashboard already fetched.
- **human-initiated** — nothing is captured until you click *start capture on
  this tab*. No background polling, no automated navigation. Capture state dies
  with the browser session.
- **same determinism** — the server cannot tell an extension capture from a
  manual HAR upload; `tests/test_extension_contract.py` pins that shape.

## install (unpacked, for now)

1. Start the plan B server (`planb` launch config, port 8321).
2. Chrome → `chrome://extensions` → enable **Developer mode** → **Load
   unpacked** → pick the `audit-machine/extension` folder.
3. Pin "plan B" to the toolbar.

## the flow you demo

1. Open a campaign draft in the MoEngage dashboard.
2. Click the plan B icon — the side panel opens.
3. Click **start capture on this tab**, then **reload page** (or just click
   through the campaign's steps). The panel counts captured responses.
4. Click **run the checks**. The verdict renders in the panel: findings with
   severity, and a *fix in: …* line telling the marketer which dashboard step
   to open — content, audience, delivery controls, or the template picker.
5. Fix, reload, re-run. Same capture, same verdict, every time.

Anything not verifiable is listed under *could not verify* with the reason —
the panel never silently passes, same as everywhere else in plan B.

The server url lives under *settings* in the panel (default
`http://localhost:8321`), so the same build points at a hosted plan B later
without a code change.
