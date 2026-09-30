# waffled V1: local acceptance status

Status observed on 22 September 2026. Local demonstration comes before hosting.
Implementation and a passing synthetic demo do not establish live integration acceptance.

Local validation: 396 pytest cases passed in the final full rerun (601.85 seconds, no failures or skips). The separate auth/extension JavaScript suite passes 36 cases, including 29 extension cases. Local online preflight passed on 21 September with no configuration errors.

| Area | Implemented and verified | Remaining acceptance |
| --- | --- | --- |
| Accounts and workspaces | Email/password login, workspace membership and isolation; owner reports email recovery works | Rehearse account invitation with the first pilot member |
| Google Sheets | Real owner login/consent/listing; private five-tab import; changed-sheet reimport; disconnect preserves snapshots and verdicts; expired-grant reconnect prompt observed on 16 September | Repeat reconnect with the pilot account |
| Campaign checks | Five synthetic channel samples, mismatch/correction verdicts, visible missing evidence | Capture real saved MoEngage drafts for each pilot channel and confirm extracted fields |
| Custom checks | Saved, versioned client checks; browser-verified pass/fail against an actual private Google snapshot and synthetic campaign captures | Repeat with a real saved MoEngage draft |
| History | Old synthetic verdict stayed clean after the private Google brief changed; a new run used the changed brief and blocked | Repeat with real MoEngage capture evidence |
| Chrome extension | v0.2.4 fixes same-campaign route clearing, preserves drafts captured before route notification, and repairs observers on page completion. Adds Google sheet selection and explicit snapshot IDs. Website-session reuse remains | Install v0.2.5 in real Chrome and repeat the reported missed-capture scenario; verify live campaign/workspace switching and logout |
| Data access | Tenant isolation; pilot workspace gate; migration ledger denies public API reads and writes; ledger fix merged with CI green | Operational restore acceptance |
| Hosting | Deployment files and production validation exist | Intentionally deferred until local acceptance; then domain, HTTPS, email sender, persistence, monitoring and restore drill |

## Company setup observed

- Google Cloud project `waffled-508617` was created under `nuggett.in`.
- Google Drive API is enabled. Consent setup is saved with external testing audience and `pavan@nuggett.in` as a test user.
- Web OAuth client `waffled local pilot` is configured. Supabase Google provider is enabled; credentials remain outside git.
- Supabase Site URL is `http://127.0.0.1:8321`, with `/auth/callback`, `/auth/callback?**` and `/auth/recovery` allowed on that origin.
- Real Google sign-in opened the owner's existing workspace. Separate read-only Drive consent returned to connections, which showed the connected owner account and live spreadsheet list.
- The initial callback exposed a stale database socket. Checkout now validates pooled connections before request work starts; callback errors also handle non-JSON server responses. Transactions are not automatically replayed.
- Email confirmation is currently off in the shared development project. Do not mistake this for verified email delivery.
- Never commit OAuth secrets, database credentials, HAR captures or private sheet contents.

## Next acceptance sequence

1. Company Google setup and local callbacks are complete; do not recreate the client or replace its secret.
2. Open the website in Chrome and sign in with the same Google account. Reconnect Sheets if the short-lived grant has expired.
3. Select an authorised private test sheet with synthetic campaign data and load its snapshot.
4. In real Chrome, capture a saved MoEngage draft with a known mismatch, run checks, save the correction in MoEngage and manually reload, then run again.
5. Verify custom checks, missing-evidence reporting and both saved history entries.
6. Owner reports recovery-email acceptance passed. Complete extension session/switching acceptance before presenting V1 as ready for a pilot. Hosting remains deferred by the owner.

Record tester, date, app commit, extension version, channel and saved run link for each real acceptance result. See `../documentation/10-launch.md` for the full test procedure.

## 15 September private-sheet acceptance

Owner account: `pavan@nuggett.in`. A new private synthetic workbook in the owner's
Drive contains push, sms, email, whatsapp and inapp tabs, one approved 20% campaign
per tab. Workbook imports require channel-named tabs; a general tab with a channel
column is not currently supported for XLSX/Google imports.

Using manually uploaded, explicitly synthetic MoEngage-shaped push captures:

- Wrong 50% offer: `/runs/cb41bd38-b364-4a37-929f-b39e19a3b748`, blocked against the Google snapshot.
- Corrected 20% offer: `/runs/b7ef5c82-650d-4eb7-b30f-c60b95db8582`, clean for the nine evaluated checks, with seven checks visibly unverified.
- Custom copy-to-sheet rule failed: `/runs/2e88c104-7ad1-4568-9983-6a84952e06b8`; passed on corrected copy: `/runs/54cddc2a-c0b4-4e48-854c-a00923387249`.
- Changing the private push sheet to 25% and reimporting created snapshot `88273c3cedd4e067`. The previous clean result retained snapshot `93c74e21cd93474f` and warned the sheet had changed. New run `/runs/8402640a-8a00-467d-b2fa-f8e750bd139f` correctly blocked the 20% capture against 25% approval.
- Restored all approved offers to 20% and reimported. Disconnect removed the connected/listing state while snapshots and saved results remained accessible. The synthetic custom rule was disabled as version 2 after verification.

These are live Google acceptance results, not live MoEngage/Chrome capture proof.

## What remains locally, excluding hosting

1. Real Chrome acceptance of extension v0.2.7: repeatedly open saved drafts,
   switch editor steps and campaigns, pause/resume, change workspace, sign out,
   select a private sheet and confirm the saved run uses that snapshot.
2. Verify each promised pilot channel using real saved draft evidence. In-app
   widget-tree creative text is not extracted yet; do not promise in-app copy
   comparison until that mapping is implemented and verified. Restrict the pilot
   scope if in-app creative checks are not required.
3. Rehearse a second invited member joining and running the complete workflow.
   Automated isolation tests pass; this is the real-user acceptance step.
4. Integrate the designer's final website and extension screens, then repeat
   responsive, accessibility and workflow checks after those changes.
5. Rehearse restoring a disposable database/storage backup before entrusting
   pilot records to the installation. This has not been accepted operationally.

Current usability limits: Google access needs reconnecting after about 50 minutes;
workbook imports require channel-named tabs; extension capture needs responses
fetched by MoEngage itself, so saved edits may require a manual page reload.
These limits are disclosed, not silently treated as complete coverage.

Designer handoff: run `scripts/build_frontend_handoff.py` to create the sibling
`waffled-frontend` folder and zip. See `frontend-handoff.md` for the full contract.

## 17 September extension-context repair

The owner reported `Uncaught Error: Extension context invalidated` in bridge.js.
Version 0.2.5 catches both synchronous exceptions and promise rejections, retires
an invalidated bridge and displays a manual-reload hint when an old badge cannot
connect. It never reloads MoEngage or discards unsaved edits. All 29 extension
runtime cases pass, including reproductions of synchronous and asynchronous
invalidation and the badge recovery hint. After updating, save the draft and
reload the existing MoEngage tab once; old injected scripts cannot be patched
in place. Real Chrome confirmation remains required.

## 21 September standup verification

- Misha's latest local auth redirect fix is integrated with support for both
  localhost and 127.0.0.1 callbacks, recovery and Google state query strings.
- Created the requested Misha account in the shared development project. Verified
  password login, cookie-session establishment, membership in the existing team,
  and access to the home, connections, checks, history and demo pages. No password
  or private environment configuration is committed.
- A synthetic wrong-offer push check by Misha blocked, and its corrected 20% check
  was clean. Both were saved in the shared workspace. These exercise the actual
  API and database, but are not live MoEngage captures.
- Google Cloud audience inspection found only the owner listed as a test user. Misha must be added under Google Auth Platform → Audience → Test users before her consent can work while the app is in Testing. Google requested fresh owner verification before this change could be saved.
- Misha's Google picker endpoint is accessible. Her own Google grant is not yet
  connected. Her computer's environment and Google consent must still be checked.
- The owner reported missing reset emails. One fresh recovery request was accepted
  by Supabase and the owner confirmed inbox receipt. Custom SMTP is off. Delivery
  for the owner is verified; customer-wide email readiness and a newly completed
  password-change/login round trip are not established by that receipt alone.
- Recovery now explains local test-inbox delivery and email rate-limit/recipient
  restrictions. Local online preflight passes. The auth/extension JavaScript
  suite passes 36 cases; documentation drift checks pass 12 cases.

See `team-local-setup.md` for teammate Google and SMTP steps and `standup-demo.md`
for the rehearsed presentation. Hosting and design are not the only remaining
acceptance work: customer email delivery, teammate Google access, real Chrome
capture/channel verification and a restore drill still need completion.

## Workspace check management

The custom-checks page now exposes the 26 built-in rules and workspace controls.
Admins can disable or reversibly remove built-in/custom checks, restore removed
checks as disabled, and preview a custom rule against sample input without saving.
Saved campaign results retain their original settings and evidence. Applicable
turned-off built-ins are explicitly not verified. See `workspace-checks.md`.
This does not change the outstanding live Chrome/Google/email acceptance items.

Validation: 400 pytest cases passed (679.42 seconds), with no failures or skips.
Browser sample-rule previews passed and failed as expected without persistence.

## 30 September orange identity

The website and the Chrome extension moved to the designer's orange identity:
the three-piece W mark, the frosted sign-in page with its orange planes, and a
landing-style hero on the home screen. Extension 0.2.7 carries the new icons,
panel colours (light and dark) and on-page badge. Two deliberate departures from
the mockup, both for contrast: buttons use a deeper orange gradient because white
text on the mockup's bright orange is only 2.8:1 (WCAG AA asks 4.5:1), and small
orange text uses a darker shade for the same reason. `tests/test_brand.py` holds
both in place. Casing follows the mockup on the sign-in page (sentence case) while
the rest of the app keeps its lowercase convention; the mockup's "Forget password?"
is spelled "Forgot password?". The public marketing site in the second mockup
(Product, Services, About, Contact, "trusted by" logos) is not part of the app and
is not built here.
