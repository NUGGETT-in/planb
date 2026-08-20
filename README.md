# plan B · audit machine

Phase 1 of the build plan (`../10-build-plan.md`): the thing that lets us charge for a paid audit. A marketer hands us a HAR file saved from their campaign screen, we parse the campaign out of it, run the check suite, and return a verdict with findings and rupee costs.

The product name is plan B, a working name until a final one is chosen. The folder keeps its phase-based name.

## What is real right now

- **HAR parsing** — HAR is a standard browser format, so the parser is fully built and tested.
- **Extraction rulesets** — extraction is data, not code (a JSON ruleset per vendor mapping URL patterns to fields). The MoEngage ruleset is at version 7, verified against real captures of all four channels (push and WhatsApp from HARs, SMS and email captured live by the extension, august 2026). Version 5 added the merlin-era rich-push editor, which stores content under different paths than the classic one.
- **The check engine** — YAML rulepacks, deterministic, versioned, with the verdict contract from the build plan §12: findings carry severity and evidence, checks that cannot run report `could_not_verify` and never silently pass.
- **The rules** — rulepack version 4, 20 rules. The platform-agnostic ones (unresolved personalisation tokens, empty subject, channel length limits, link resolution), the sms route and encoding rules, and the email polish rules. Vendor-dependent rules ship as the access arrives.
- **The campaign review list** — every captured field on one screen, grouped by the dashboard step that owns it, so a marketer can eyeball the whole campaign and knows exactly where to change anything. Read-only, like everything here: the fix happens in the vendor's own ui, and a re-capture confirms it took.

## Run it

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8321
```

(or double-click `start-planb.bat`.) Open http://127.0.0.1:8321, upload a `.har`, get a verdict.

Tests: `.venv-win\Scripts\python.exe -m pytest -q`

Full reference documentation lives in [`documentation/`](documentation/README.md).

## How to capture the HAR (the input this is waiting on)

1. Open the campaign in the platform's dashboard (logged in as yourself).
2. Press F12 to open browser devtools, go to the Network tab, tick "Preserve log".
3. Reload the page, click through the campaign's steps (audience, content, schedule).
4. Right-click in the Network list, "Save all as HAR with content".
5. Upload that file here.

The product never logs in anywhere and never drives anyone's dashboard. A human hands over their own file. That is the whole access model of this phase.
