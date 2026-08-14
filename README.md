# plan B · audit machine

Phase 1 of the build plan (`../10-build-plan.md`): the thing that lets us charge for a paid audit. A marketer hands us a HAR file saved from their campaign screen, we parse the campaign out of it, run the check suite, and return a verdict with findings and rupee costs.

The product name is plan B, a working name until a final one is chosen. The folder keeps its phase-based name.

## What is real right now

- **HAR parsing** — HAR is a standard browser format, so the parser is fully built and tested.
- **Extraction rulesets** — extraction is data, not code (a JSON ruleset per vendor mapping URL patterns to fields). The MoEngage ruleset is at version 2, verified against two real dashboard captures (a push draft and a WhatsApp draft, august 2026); email and SMS screens still need their own captures.
- **The check engine** — YAML rulepacks, deterministic, versioned, with the verdict contract from the build plan §12: findings carry severity and evidence, checks that cannot run report `could_not_verify` and never silently pass.
- **First rules** — the platform-agnostic ones (unresolved personalisation tokens, empty subject, channel length limits, link resolution). Vendor-dependent rules ship as the access arrives.

## Run it

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 9000
```

Open http://127.0.0.1:9000, upload a `.har`, get a verdict JSON.

Tests: `.venv-win\Scripts\python.exe -m pytest -q`

## How to capture the HAR (the input this is waiting on)

1. Open the campaign in the platform's dashboard (logged in as yourself).
2. Press F12 to open browser devtools, go to the Network tab, tick "Preserve log".
3. Reload the page, click through the campaign's steps (audience, content, schedule).
4. Right-click in the Network list, "Save all as HAR with content".
5. Upload that file here.

The product never logs in anywhere and never drives anyone's dashboard. A human hands over their own file. That is the whole access model of this phase.
