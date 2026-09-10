> Launch update: see [the invited pilot runbook](../documentation/10-launch.md) for password recovery, hosted extension support and deployment. Earlier readiness observations below are the September 9 demo baseline.

# waffled: tonight's demo and V1 launch guide
Updated 9 September 2026. Status reflects the maintained application in this repository.

## 1. Decision at a glance

| Milestone | Assessment | Reason |
| --- | --- | --- |
| Internal team demo | GO for the sample-data workflow | Account login, brief loading, campaign comparison, custom checks, verdicts and immutable history were exercised. |
| Live integration demo | CONDITIONAL | Google is disabled in the configured Supabase project. The actual unpacked Chrome extension with a real MoEngage account still needs a walkthrough. |
| Supervised pilot | CONDITIONAL | First prove real captures and Sheets access for the exact channels the pilot will use; agree on coverage limits and human review. |
| Public V1 launch | NOT READY YET | External integration acceptance and production deployment/operational checks remain open. |

Evidence: the last regression run passed 353 pytest cases, including a test that runs 19 JavaScript extension scenarios. Browser verification covered account sign-in, briefs, custom checks, sample wrong/corrected verdicts, history and acknowledgements. Real local-server integration checks used synthetic campaign data. This is not proof of a successful real Google consent flow or live Chrome/MoEngage capture.

Current local checks: website returned HTTP 200; email authentication is enabled; Google provider is disabled. PLANB_BASE_URL, an explicitly configured PLANB_TOKEN_KEY and SMTP_HOST are absent in the local environment. Local Google-token encryption uses an automatically generated ignored key; production needs a stable managed key. App invitation SMTP and Supabase signup-confirmation email are separate systems.

## 2. What the product does

waffled is a pre-send campaign QA workspace. The marketer builds and sends a campaign in MoEngage. waffled compares the captured saved draft with an approved brief and configured rules, explains discrepancies and missing evidence, and saves the result.

The intended journey:
1. Create an account, sign in and select a workspace.
2. Connect Google and import a spreadsheet, or upload an authorised CSV/TSV/XLSX brief.
3. Review the imported brief and campaign rows.
4. Build and SAVE the draft in MoEngage.
5. Let the extension capture supported responses as the marketer visits the campaign.
6. Run checks, review the matched brief, findings and coverage.
7. Fix the draft, save and capture again; run a new check.
8. Keep both results in history.

waffled does not create or send MoEngage campaigns. A blocking waffled verdict does not technically disable MoEngage's send button. Campaign approval remains a team process.

### Available capabilities

| Area | What you can show | Boundary |
| --- | --- | --- |
| Accounts/workspaces | Email/password login, workspace membership, admin/member roles, password-recovery UI | Fresh signup confirmation and delivered recovery links need hosted acceptance. |
| Briefs | Upload, parse tabs/headers, select/match rows, inspect brief findings | Ambiguous or missing matches need attention. |
| Google Sheets | Read-only connection, list/select a private sheet, import a snapshot, disconnect | Currently disabled externally; about 50-minute access grant, then reconnect. No continuous sync. |
| Campaign QA | Sample push, SMS, email, WhatsApp and in-app; built-in comparisons and channel rules | Real coverage depends on captured fields. In-app creative/body and some schedule/delivery evidence are limited. |
| Custom checks | Admin create/edit/disable, channel scope, severity and block/advisory treatment | Seven supported operators; no arbitrary code or regex. |
| Results | Evidence, failures, passes and unavailable checks | A clean result only covers checks that could run. |
| History | Saved runs, search/filter, re-check saved capture, intentional-finding acknowledgement | Re-checking saved bytes does not fetch a changed MoEngage draft. |
| Extension v0.2.3 | Automatic local capture, website-session reuse, MoEngage-only panel, pause/resume | Actual Chrome/MoEngage acceptance remains outstanding. Clicking Run checks still submits/evaluates the capture. |

The base rulepack contains 26 rule definitions; not all apply to every channel or run. Custom check fields include campaign name, subject/title, body, links, audience, send time, SMS sender, email sender and WhatsApp template name. Operators: required, contains, not contains, equals, minimum length, maximum length and matches brief. Text comparisons normalise case/whitespace.

History retains the capture, brief reference/snapshot, rule versions and original results. A later edit does not rewrite an earlier run. An acknowledgement keeps the finding visible and does not rewrite the engine verdict.

## 3. Prepare 30–45 minutes before the meeting

- [ ] Use this repository; the older planb-demo worktree is not the V1 target.
- [ ] Double-click start-waffled.bat. Open http://127.0.0.1:8321.
- [ ] Keep internet available: the database/authentication use Supabase.
- [ ] Sign in using your own account, or run scripts/prepare_v1_demo.py to create local demo credentials in data/v1-demo-login.json (not included in git). Keep credentials off screen.
- [ ] Open Demo studio and load/reload the sample brief.
- [ ] Check the workspace's enabled custom checks. The demo workspace currently has an enabled “terms required” rule with value “Terms apply”.
- [ ] Rehearse SMS wrong offer and corrected offer once.
- [ ] Leave optional live link/network checks off for a predictable sample demonstration.
- [ ] Prepare browser tabs for Demo studio, Briefs, Custom checks and History.
- [ ] If showing the extension, rehearse it in Chrome with a saved test draft first. A website login in the Codex in-app browser is not a Chrome login.
- [ ] If showing Google, complete configuration and rehearse a private sheet import first.
- [ ] Use synthetic or approved test data. Avoid displaying .env, passwords, tokens or private raw captures.
- [ ] Reserve five minutes after rehearsal to restore the terms rule to “Terms apply”.

Useful local pages:
- http://127.0.0.1:8321/demo
- http://127.0.0.1:8321/briefs
- http://127.0.0.1:8321/checks
- http://127.0.0.1:8321/history
- http://127.0.0.1:8321/connections
- http://127.0.0.1:8321/team

## 4. A 20-minute demo script

### Minutes 0–2: the problem and workflow

Say: “waffled checks a saved campaign against the approved brief and our team's rules before we approve sending. It shows the evidence, tells us what it could not verify and keeps a history.”

Show the signed-in workspace. Mention that campaigns are still authored and sent in MoEngage.

### Minutes 2–4: establish the source of truth

Open Demo studio, select SMS and load the sample brief. Open Briefs and show that the approved offer is 20%. Explain that this is an imported snapshot.

Say: “Tonight's sample campaigns use the real checking and history pipeline with synthetic data.”

If demonstrating manual import, use the sample brief download from /demo/brief.csv and choose the demo vendor. A real MoEngage brief should use MoEngage as its vendor.

### Minutes 4–7: catch a mistake and show the correction

Run “check wrong offer”. Show the 50% campaign offer against the approved 20%, the finding and the evidence.

Return and run “check corrected 20%”. Show that the offer mismatch is resolved. Read any remaining findings; do not promise an entirely clean run if other checks fail or evidence is missing.

Say: “This proves that the verdict follows the campaign data. Missing evidence stays explicit.”

### Minutes 7–11: customise the client's checks

Open Custom checks. Reuse the enabled terms rule, or create it as an admin:
- Name: terms required.
- Field: message body.
- Operator: must contain.
- Value: Terms apply.
- Channel: SMS, or the intended channel scope.
- Treatment: blocking.

Check the corrected sample and show the passing custom result. Edit the value to SPECIAL, a deliberately absent phrase, then re-check the saved capture. Show the new custom failure. Open the previous result and show its original rule/version and result.

Restore the value to Terms apply after demonstrating this. Do not leave the intentionally failing rule enabled for later demo segments.

### Minutes 11–14: traceability

Open History. Search/filter by channel or verdict; open the wrong and corrected runs.

Explain: “A new check creates a new record. Changing a brief or rule does not alter an earlier decision.”

If showing acknowledgement, mark an intentional test finding, show that it remains visible and undo it afterward. Clarify that the engine verdict remains intact.

### Minutes 14–18: optional live integration segment

Only include integrations that passed your rehearsal.

Extension: in the same Chrome profile as the website login, open a saved MoEngage test draft. Show automatic capture, click Run checks and open the saved result. Switch to an unrelated tab to demonstrate that the panel/action are unavailable there. Return and show pause/resume.

Google: use your real waffled account matching the Google email, connect a private test sheet and load it. Show the imported snapshot. The synthetic demo account cannot connect a different personal Google email.

If neither is rehearsed, use this time to repeat one other sample channel and explain current integration status accurately.

### Minutes 18–20: decide the next milestone

Agree on the initial pilot users, channels, required rules and owners for live integration acceptance and deployment. Ask the team to nominate one real bad/corrected campaign pair per proposed channel.

Close with the pilot conditions, not a claim of public launch readiness.

## 5. Extension setup and acceptance

Use waffled-extension-v0.2.3.zip from the Connections download button, or load the repository extension/ folder directly.
1. Extract it to a stable folder; manifest.json must be at that folder's root.
2. Open Chrome's extensions manager, enable Developer mode and choose Load unpacked.
3. For an existing install, update files in the SAME loaded folder and click Reload. Avoid loading a second copy.
4. Sign in at http://127.0.0.1:8321 in that SAME Chrome profile.
5. Open a saved MoEngage test campaign and reload once after installing/updating.
6. Visit the relevant campaign steps normally. Automatic capture is enabled on a fresh install; an earlier saved pause remains paused.
7. Open waffled on the MoEngage tab and run checks.
8. Correct and SAVE the campaign, reload/revisit to get a fresh capture, then run again.

Unsaved UI edits are not authoritative captured drafts. Automatic capture is local; checking is a deliberate action. A web re-check uses the saved old capture, so use a new extension capture to evaluate a changed campaign.

The current extension targets the local website origins. A hosted HTTPS release needs matching manifest permissions and session-origin validation, followed by deployment-specific testing.

## 6. Google setup and acceptance

Configuration belongs in Google Cloud and Supabase, not in source code or chat:
1. Enable Google Drive API and configure the OAuth consent screen/test users.
2. Create a web OAuth client. Use the Supabase Google provider's displayed callback URL as Google's authorised redirect URI.
3. Enable the Google provider in Supabase with the client ID and secret.
4. Configure the app callback allow list in Supabase for the local origin; follow the exact entries in docs/v1-demo-guide.md.
5. Configure the requested identity and drive.readonly scopes.
6. Sign into waffled with the same email as the Google account; use Connections to connect.
7. Select a private test sheet, import it, and inspect its rows/tabs.
8. Change the sheet and import again: verify the new snapshot changes while the old run does not.
9. Disconnect/reconnect and test expiry handling. Existing imported snapshots remain available.

Access is approximately 50 minutes in this V1 design. Users reconnect to import after expiry. Do not describe this as background synchronisation.

For public release, confirm the Google verification obligations for the requested scopes and audience. Do not make a private sheet public to bypass consent problems.

References:
- Supabase Google setup: https://supabase.com/docs/guides/auth/social-login/auth-google
- Supabase redirect URLs: https://supabase.com/docs/guides/auth/redirect-urls
- Google restricted-scope production requirements: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- Supabase provider token responsibility: https://supabase.com/docs/guides/auth/social-login

## 7. Manual QA checklist

These are acceptance tests to perform; an unchecked row is NOT a claim of a known failure. Use a test workspace and drafts only. Do not send campaigns.

Record for each test: date, tester, app/extension version, Chrome version, channel, steps, expected/actual result, saved run link and pass/fail/not-run.

| ID | Test | Expected outcome | Status |
| --- | --- | --- | --- |
| A1 | Create a fresh email/password account and follow confirmation if enabled | Account and intended workspace usable; confirmation arrives | [ ] |
| A2 | Try an incorrect password, then the correct password | Incorrect credentials rejected; correct login works | [ ] |
| A3 | Log out, refresh a protected page, sign in again | Protected data requires login; session resumes correctly | [ ] |
| A4 | Compare admin and member accounts | Only admin can manage custom checks/administrative actions | [ ] |
| A5 | Invite a test member with a copied invite link | Intended user joins intended workspace | [ ] |
| A6 | Use two organisations and attempt to access the other's run/brief | Access denied; no cross-workspace data leak | [ ] |
| B1 | Upload a valid CSV and a multi-tab XLSX | Correct rows, fields, channels and tab contents appear | [ ] |
| B2 | Import malformed data or a missing expected header | Useful error/brief finding; no false success | [ ] |
| B3 | Create duplicate candidate rows | Ambiguity is explicit; resolve/select the correct row | [ ] |
| B4 | Check a campaign with no matching brief | Missing match is explicit, never silently treated as verified | [ ] |
| B5 | Import an edited brief and create a new run | New run uses intended new snapshot; old run unchanged | [ ] |
| G1 | Connect Google using the same account email | Consent succeeds and connection is recorded | [ ] |
| G2 | Select and import a private sheet with multiple tabs | Authorised data loads with tabs preserved | [ ] |
| G3 | Cancel consent or select a different account | Clear error/cancel handling; no incorrect account link | [ ] |
| G4 | Disconnect Google | Future Google access stops; imported snapshots remain | [ ] |
| G5 | Reconnect after expiry | New imports work again with clear reconnection guidance | [ ] |
| E1 | Sign into website in Chrome, then open extension | Website session reused; no second login form | [ ] |
| E2 | Fresh-install extension; reload saved MoEngage draft | Automatic capture starts without an extra record action | [ ] |
| E3 | Switch to an unrelated website | waffled panel/action unavailable; no automatic startup tab | [ ] |
| E4 | Switch from campaign A to B, including different channels | A's capture/verdict never appears as B's | [ ] |
| E5 | Pause capture; reload/restart Chrome; resume | Pause persists and resume restarts capture | [ ] |
| E6 | Log out of website then attempt a check; sign back in | Logged-out check blocked; login restores reuse | [ ] |
| E7 | Change workspace and check a draft | Result goes only to intended current workspace | [ ] |
| E8 | Open a page with no captured saved draft | Submission disabled or explicit missing-draft error | [ ] |
| E9 | Edit without saving, then save and reload | Fresh saved data is captured; old verdict is not presented as fresh | [ ] |
| E10 | Run checks with unsaved changes | The extension does not reload or navigate; save and reload manually for fresh evidence | [ ] |
| E11 | Change selected WhatsApp template/metadata | Selected template drives results; stale verdict clears | [ ] |
| Q1 | Wrong 50% sample vs 20% brief | Offer discrepancy reported with evidence | [ ] |
| Q2 | Corrected 20% sample | That discrepancy resolves; remaining findings remain honest | [ ] |
| Q3 | Body contains Terms apply; add that required phrase check | Custom check passes and is saved in history | [ ] |
| Q4 | Change rule to require SPECIAL and re-check | New run fails custom check; old run unchanged | [ ] |
| Q5 | Configure an advisory check | Finding appears with configured advisory treatment | [ ] |
| Q6 | Disable a custom check and run again | Future run respects disabled state; old result preserved | [ ] |
| Q7 | Remove evidence needed by a check | Missing evidence is unverified, never invented or silently passed | [ ] |
| H1 | Refresh/reopen an old run after brief/rule changes | Original data, versions and verdict remain intact | [ ] |
| H2 | Re-check saved capture | New run ID; same campaign bytes, current applicable brief/rules | [ ] |
| H3 | Acknowledge and undo an intentional finding | Finding remains visible; engine verdict remains intact | [ ] |
| H4 | Search and filter history | Correct runs appear without another workspace's records | [ ] |

For every channel proposed for launch, repeat a real MoEngage bad-draft → corrected-draft test against a real imported brief. Track push, SMS, email, WhatsApp and in-app separately. Five synthetic channel tests do not prove all five live channels.

## 8. Public V1 launch gates

### Product/integration gates
- [ ] Real signup, confirmation, login, logout and a usable password-recovery journey.
- [ ] Google configured; real private-sheet import, cancel, disconnect and expiry tests passed.
- [ ] Chrome extension passes E1–E11 against real MoEngage.
- [ ] Each advertised channel has real known-bad/corrected evidence.
- [ ] Unsupported fields clearly documented; missing evidence visible to users.
- [ ] Custom check roles, pass/fail/advisory and version history accepted.
- [ ] Organisation isolation and invitation flows accepted.

### Deployment/operational gates
- [ ] Hosted HTTPS app with correct base URL, callbacks and cookie/session behaviour.
- [ ] Extension permissions/session allow list updated for the hosted origin and retested.
- [ ] Stable managed encryption/signing secrets and restricted environment access.
- [ ] Required database migrations applied and rollback procedure exercised.
- [ ] Backups and an actual restore exercise covering database, raw captures, briefs and required keys.
- [ ] Monitoring, error reporting and a support owner.
- [ ] Privacy, retention and deletion procedures covering captured campaign data.
- [ ] Google production verification requirements resolved for the chosen scopes/audience.
- [ ] Extension distribution, installation and update process documented.
- [ ] Signup confirmation and invitation delivery verified separately.
- [ ] A scoped pilot completes without unresolved critical defects.

These operational items are launch checks still to establish, not claims that every remote service is absent.

## 9. Troubleshooting tonight

| Symptom | Check/action |
| --- | --- |
| Website unavailable | Start start-waffled.bat, use port 8321 and confirm internet access. |
| Google unavailable | Provider is currently disabled. Use the sample/upload path and state that live Google setup is pending. |
| Extension asks you to connect | Sign into the local website in the same Chrome profile, with the local app running. |
| Extension has no campaign | Check v0.2.3, saved MoEngage draft, capture not paused, and reload after installation/update. |
| Wrong/no brief matched | Check workspace, vendor and campaign row; resolve ambiguity and create a new run. |
| Corrected sample still blocks | Read the actual finding. Restore the intentionally failing SPECIAL rule to Terms apply. |
| Could not verify | Required evidence was not captured. Explain the gap rather than presenting a pass. |
| Google stops importing later | Reconnect after the session-length grant expires, then import again. |
| Old history differs from new result | Expected if rules/brief changed; original history is deliberately immutable. |

## 10. Team talking points

“waffled's working core is campaign QA: approved brief in, captured campaign in, explained verdict and immutable history out.”

“The demo uses real application logic with synthetic campaign data. Live Google configuration and real Chrome/MoEngage acceptance are the next gates.”

“Custom checks let a client encode their own approval requirements without writing code.”

“A clean verdict means the applicable checks with available evidence passed. We still review anything marked could not verify.”

“We are ready to demonstrate the core workflow tonight. We should commit to a scoped pilot after live acceptance, then use the launch checklist to decide public release.”

Do not promise automatic campaign sending, unsaved-edit capture, continuous Sheets sync, every possible MoEngage field, or that a clean verdict makes a campaign risk-free.
