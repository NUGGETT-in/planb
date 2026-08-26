# plan B · audit machine

Phase 1 of the build plan (`../10-build-plan.md`): the thing that lets us charge for a paid audit. A marketer hands us a HAR file saved from their campaign screen, we parse the campaign out of it, run the check suite, and return a verdict with findings and rupee costs.

The product name is plan B, a working name until a final one is chosen. The folder keeps its phase-based name.

## What is real right now

- **HAR parsing** — HAR is a standard browser format, so the parser is fully built and tested.
- **Extraction rulesets** — extraction is data, not code (a JSON ruleset per vendor mapping URL patterns to fields). The MoEngage ruleset is at version 8, verified against real captures of five channels (push and WhatsApp from HARs, SMS and email captured live by the extension, august 2026). Version 5 added the merlin-era rich-push editor, which stores content under different paths than the classic one; version 6 started harvesting links out of message copy; version 7 takes the campaign id out of the draft url; version 8 adds the in-app v4 editor (a different endpoint and shape than every other channel).
- **The check engine** — YAML rulepacks, deterministic, versioned, with the verdict contract from the build plan §12: findings carry severity and evidence, checks that cannot run report `could_not_verify` and never silently pass.
- **The rules** — rulepack version 6, 26 rules. The platform-agnostic ones (unresolved personalisation tokens, empty subject, channel length limits), the sms route and encoding rules, and the email polish rules. Vendor-dependent rules ship as the access arrives.
- **Link and deeplink checking** — every url in the copy is followed to see what a recipient would actually land on: dead links, links still carrying an unresolved token, and links that answer `200` from the wrong page, which is what a deeplink to a deleted product usually does. App-scheme deeplinks and javascript-rendered pages cannot be judged by a link check, and say so rather than passing.
- **The browser extension** — the phase-2 front door. It observes the campaign draft your own dashboard session already loaded, and posts it to the same pipeline a manual upload uses. Switch on automatic capture and opening a campaign screen is enough; there is nothing to click first, and a second switch reloads the campaign once on the third page of the wizard so the checks read what was actually entered rather than the draft as it opened. Read-only by construction: it never issues a request, never touches the page, and captures nothing until you turn it on.
- **Briefs** — upload the sheet that says what campaigns were asked to be, and plan B checks three things instead of one: is the campaign well formed, does it match the brief, and is what the brief asked for even sendable. A wrong discount or the wrong audience blocks; reworded copy is advisory. Briefs are snapshotted, so editing the sheet never rewrites an existing verdict.
- **The findings checklist** — anything a marketer knows is deliberate can be unticked. It drops to the bottom of the list and greys out, and the judgement is remembered the next time that campaign is checked. Nothing is ever removed, and the stored verdict still says what the rules found.
- **The campaign review list** — every captured field on one screen, grouped by the dashboard step that owns it, so a marketer can eyeball the whole campaign and knows exactly where to change anything. Read-only, like everything here: the fix happens in the vendor's own ui, and a re-capture confirms it took.

## Run it

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8321
```

(or double-click `start-planb.bat`.) Open http://127.0.0.1:8321, upload a `.har`, get a verdict.

Tests: `.venv-win\Scripts\python.exe -m pytest -q`

Full reference documentation lives in [`documentation/`](documentation/README.md).

## How to capture the HAR

The extension does this in a click ([how-to](docs/extension-howto.md)). By hand:

1. Open the campaign in the platform's dashboard (logged in as yourself).
2. Press F12 to open browser devtools, go to the Network tab, tick "Preserve log".
3. Reload the page, click through the campaign's steps (audience, content, schedule).
4. Right-click in the Network list, "Save all as HAR with content".
5. Upload that file here.

The product never logs in anywhere and never drives anyone's dashboard. A human hands over their own file, or arms an observer that watches what their own browser already fetched. That is the whole access model of this phase.
