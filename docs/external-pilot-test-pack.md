# waffled external pilot test pack

**Prepared:** 12 November 2026
**Purpose:** supervised product feedback from a small number of invited testers at other companies.

## Release status

This pack is ready for review. The hosted service is **not yet cleared for external company data**. On 12 November, read-only checks of `https://app.waffledhq.com` confirmed HTTPS, `/healthz`, `/readyz`, login and security headers, hidden API docs, private-page authentication, and a host-specific extension download. The deployed extension package does not set `networkChecksEnabled: false`, so it is not the hardened package in the current branch. The smoke script's oversized-request probe ended in `RemoteProtocolError`; a separate 3 MiB `curl` probe received HTTP 413, confirming that the host refused the oversized body. The feature branch contains three commits beyond `origin/main`; the latest local extension fix is committed but not pushed to `origin/fix/production-readiness-20261019`. Verification: JavaScript extension suite **30 passed**; Python suite **470 passed, 128 database tests skipped** because local Supabase/Docker is unavailable; `pip-audit` found **no known vulnerabilities** in `requirements.txt`. These changes are not deployed. The GitHub connection requested reauthentication and a direct push stalled, so current PR and CI status could not be verified. The latest recorded provider review (2 November) observed Railway in Singapore, while the planned data region is Mumbai; the exact deployed commit and durable volume were not verified. Backup restoration, external-user OAuth and email acceptance, and live Chrome/MoEngage acceptance also remain open. Do not invite external testers to the current hosted service until the release gates below are checked against the actual pilot environment.

For a supervised preview before those gates are complete, use only synthetic data in a separately approved test environment. Give testers no access to internal workspaces, private sheets, or existing customer data. The owner should confirm the preview environment and its data handling directly before sharing a URL.

## What waffled does

waffled compares a saved campaign draft in MoEngage with an approved campaign brief and workspace checks. It records which checks passed, which found mismatches, and which could not be verified from the available evidence. The marketer still edits and sends the campaign in MoEngage. waffled does not edit or send campaigns, and a waffled result does not disable MoEngage's send control.

During a check, the tester intentionally submits a captured draft to the waffled workspace. Imported briefs and saved check history remain in the workspace after Google is disconnected. The extension captures locally; clicking **run checks** sends the capture to the app and saves a result.

## Who should test

Invite one or two lifecycle or CRM marketers who:

- use MoEngage and can work in a test workspace without sending a campaign;
- can create or access a synthetic campaign brief and saved test drafts;
- can give 30–45 minutes for a guided session and short follow-up;
- are comfortable reporting workflow issues without sharing confidential campaign content.

Start with one tester per company. Workspace access is invite-only. The owner must add each approved tester to the Google OAuth test audience when required, and issue an invitation to the intended workspace. Do not share a common login.

## Tester setup

The owner fills these in only after the pilot environment is approved:

- Pilot URL: `<approved HTTPS URL>`
- Workspace invitation: `<individual invitation link>`
- Chrome extension package: `<version and approved download location>`
- Support contact: `<named owner and contact method>`
- Test window: `<dates and timezone>`

Before the session, the owner should verify the URL serves the intended build and environment, invite-only access is enabled, tester accounts are isolated, and the extension package points to that same HTTPS origin. Testers should use a dedicated company test account where available.

## Safe test session

Use only synthetic company, audience, offer, and message values. Do not use live campaign drafts, real recipient data, production exports, credentials, or private customer information. Never send a campaign during testing.

1. Sign in using the individual invitation and confirm the workspace name.
2. Connect Google only if the approved test setup requires it. Use a synthetic workbook with channel-named tabs and no company data.
3. Import the brief and confirm the expected rows and channels appear.
4. In Chrome, open a saved synthetic MoEngage draft. Confirm the waffled panel appears only on the MoEngage tab.
5. Run a deliberately incorrect offer against the brief. Confirm the mismatch and evidence are visible.
6. Correct and save the draft in MoEngage, reload it, and run a second check. Confirm the mismatch resolves and missing evidence remains explicit.
7. Open both results in history. Confirm the first result still shows its original capture and verdict.
8. Pause/resume capture, switch between two synthetic drafts, and sign out. Confirm stale results do not appear for another draft and checks require an active session.
9. Stop if the site shows another company's information, a credential or token, an unexpected redirect, or any attempt to send or modify a campaign. Tell the named support owner without attaching sensitive captures.

Test only the channel(s) agreed with the owner. In-app creative extraction and other unsupported fields may remain unavailable; “could not verify” is not a pass. A clean verdict covers only checks that could run.

## Feedback form

Please report observations with no confidential campaign text, customer names, addresses, tokens, or raw HAR/capture files.

- Company and tester role (optional):
- Date, timezone, browser and Chrome version:
- Pilot URL and displayed app/extension versions:
- Channel tested:
- What did you expect?
- What happened? Include page name and approximate time.
- Was the finding understandable and supported by evidence? Why or why not?
- What was confusing, slow, or hard to find?
- Did anything appear to belong to another workspace?
- Would you use this workflow again? What would need to change first?
- Permission to follow up:

For a defect, provide the shortest reproduction steps and a screenshot with campaign content and personal data removed. The owner can correlate server-side logs using the approximate time; do not send raw captures unless an owner has approved a secure transfer method.

## Go/no-go gates before external invitations

Record evidence and an owner for every item. An unchecked item means the external pilot is not cleared.

- [ ] Review the open production-readiness branch against `main`; confirm current CI results and resolve required code review.
- [ ] Confirm the real deployed commit, canonical hostname, region, auth/database project, production mode, invite gate, and no public app port.
- [ ] Confirm the selected hosting and data regions meet the team's approved data-location requirements. The latest known Singapore runtime conflicts with the Mumbai plan.
- [ ] Confirm persistent storage across a redeploy and restart before writing pilot data.
- [ ] Run the hosted smoke check against the accepted build; verify the generated extension explicitly disables server-side live link fetching and the oversized-request probe receives the expected HTTP 413 response.
- [ ] Configure least-privilege access, verified authentication/recovery email, exact OAuth redirects and the approved external test audience.
- [ ] Confirm workspace isolation with two separate external test workspaces and accounts.
- [ ] Exercise Google Picker on a fresh external account with a synthetic private workbook; test cancellation, reconnect, and denial for an unselected sheet.
- [ ] Install the hosted extension in real Chrome and verify supported channels, switching, pause/resume, workspace change and logout. Record the channels accepted for this pilot.
- [ ] Approve retention/deletion steps and a support/incident owner. Confirm the published privacy information matches the actual hosting and storage providers.
- [ ] Back up database, raw files and encryption key; restore into a separate staging environment; reopen a known result and its evidence.
- [ ] Configure uptime/error alerts and rehearse rollback without deleting the persistent volume.
- [ ] Freeze the accepted build and record app SHA, extension version, pilot scope and known limitations.

## Invitation draft

**Subject:** Could you test waffled's campaign QA workflow?

Hi `<name>`,

I’m inviting a small group of lifecycle marketers to try waffled, a tool that checks a saved MoEngage draft against its approved brief before the team sends it. It shows mismatches and missing evidence, then keeps the result in a workspace history. It does not edit or send campaigns.

Would you be open to a 30–45 minute guided test using synthetic data in a test workspace? I’m looking for candid feedback on setup, the findings, and whether the workflow fits how your team reviews campaigns. Please don’t bring live campaigns, customer data, or production exports.

If you’re interested, I’ll send an individual invite and the setup details once the test environment is confirmed. No obligation to continue after the session.

Thanks,

`<sender>`

## Session record

| Date | Company | Tester | App commit | Extension | Channel(s) | Outcome / follow-up |
|---|---|---|---|---|---|---|
| | | | | | | |
