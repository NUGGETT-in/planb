> Launch preparation: [invited pilot runbook](documentation/10-launch.md). Password recovery, hosted extension packaging, durable storage and a database-enforced pilot gate are now implemented; hosted acceptance is still required.

# waffled V1 checklist

**Latest, 21 September:** use [current acceptance status](docs/v1-status.md),
[teammate setup](docs/team-local-setup.md) and [tonight's walkthrough](docs/standup-demo.md).
Extension v0.2.5 includes the context-invalidation repair. Owner Google/private
Sheets acceptance and fresh teammate password/check/history tests are verified.
The owner confirmed a fresh recovery email arrived. Customer SMTP, teammate
Google consent and live Chrome/channel acceptance remain outstanding.

**Historical, 10 September:** the waffled identity and extension 0.2.3 were implemented;
all **362 pytest cases passed**. Browser checks verified existing-account sign-in,
wrong/corrected push offers, custom-rule evidence and history, plus mobile layouts.
See [the current handoff](docs/waffled-handoff.md) for deployment inputs and live
acceptance still required before the invited pilot.

The current application is **audit-machine/**. **planb-demo/** is an older SQLite
worktree and is retained as a historical demo. Use the updated app for V1.

**Earlier demo baseline, 9 September 2026:** all **353 tests passed** in that regression
run, including 24 V1 acceptance tests and 19 extension runtime scenarios. Browser verification covered real account
sign-in, brief loading, custom-rule creation, wrong/corrected sample verdicts,
history and finding acknowledgements. The local demo server is on port 8321.

## Workflow

| Step | Implementation | Verification |
| --- | --- | --- |
| Create an email/password account | Supabase signup, confirmation when enabled, sign-in, organisation setup | Existing auth tests and real browser sign-in |
| Connect Google | Explicit read-only consent, account/state validation, encrypted personal access token, disconnect | Real owner login/consent verified; teammate consent pending |
| Select a private spreadsheet | Recent sheets list, pagination, direct sheet link, XLSX export preserving tabs | Real private five-tab import, reimport and disconnect verified |
| Analyse the brief | CSV/TSV/XLSX parsing, header aliases, channel tabs, ambiguous-row detection, brief checks | Existing parser and comparison tests |
| Build campaigns in MoEngage | Automatic MoEngage-only extension capture, website session reuse, and HAR upload for push, SMS, email, WhatsApp and in-app | Runtime tests and real backend integration with synthetic captures; live Chrome/MoEngage walkthrough still required |
| Cross-check campaign vs sheet | Content, offer, audience, subject and supported send-time comparisons; explicit missing evidence | Five-channel wrong-offer/correction tests |
| Add custom checks | Admin create/edit/disable; field, operator, value, channel, severity and block/advisory choices | Validation, behaviour, role and database isolation tests |
| Return a verdict | Existing deterministic engine plus custom results and visible coverage | Wrong offers block; corrected synthetic captures pass available checks |
| Save history | Immutable capture, brief reference, rule definitions/versions/results; search, filters, pagination | Persistence and immutability tests |
| Re-check changes | New run from saved capture with current sheet and rules; original stays unchanged | Browser route and integration tests |
| Review intentional findings | Cookie-authenticated browser action; finding stays visible | Browser/API tests |

## Run the demo

1. Double-click **start-waffled.bat**, or open <http://127.0.0.1:8321> if already running.
2. Use your own account, or the dedicated synthetic account in
   `data/v1-demo-login.json`. That local file is ignored by git.
3. Open **demo studio**, then **load sample brief**.
4. Run **check wrong offer**. The sheet approves 20%; the campaign says 50%.
5. Return to demo studio and run **check corrected 20%**. Show the resolved offer
   check and the remaining evidence that could not be verified.
6. In **custom checks**, add “terms required”: message body → must contain →
   `Terms apply`. Run again and show the saved custom rule result.
7. Change the rule value to `SPECIAL`, then re-check. It blocks. The earlier run
   still has its original rule and verdict.
8. Show **history**, filter by channel/verdict, and open both runs.

## Teammate Google setup still needed

The shared project's Google provider is enabled and owner consent/imports were
verified. Each teammate still needs the matching private configuration, access
to the testing OAuth audience, and their own consent. No credentials are
embedded in the application. Follow `docs/team-local-setup.md`
or the **connections** page. The demo studio and uploaded-sheet path work while
Google configuration is pending.

## What V1 promises

Campaigns are created and sent in MoEngage by the marketer. waffled reads authorised
captures and evaluates them. It never sends a campaign. A field absent from a
capture is **could not verify**. A clean result means the checks that could run
passed; it does not certify evidence the platform never supplied.

Google access is deliberately session-length (about 50 minutes). Reconnect to
load another snapshot after expiry. Snapshots and history persist. Google tokens
are encrypted and personal; organisation colleagues can see loaded briefs,
not another person's Google credentials.

## Folder review

- Root onboarding documents are August planning snapshots, including retired
  assumptions that no implementation exists. Their history is preserved.
- `audit-machine/app`, templates, extension, rulepacks/rulesets, migrations,
  scripts, tests and documentation are the maintained application.
- `planb-demo` predates accounts and organisation isolation; it is not the V1 launch target.
- Existing raw captures, sheets, archives and `.env` are private operational data.
  They remain outside source control.
- Business presentations and proposal files are background material; implementation
  status is established by the running application and tests.

## Extension v0.2.3 update

- No extension login form: uses the website session in the same Chrome profile,
  for either email/password or Google sign-in once the provider is configured.
- Automatic local capture on fresh installs; pause/resume and a saved pause work.
- Tab-specific panel and toolbar action only on MoEngage, with no startup tabs.
- Campaign isolation includes in-app, query variants, late responses and navigation.
- Missing drafts block submission. The extension never reloads a tab; save and
  manually reload after editing to capture the updated draft.
- Website session refresh, logout and workspace boundaries are covered by runtime
  tests. Real backend verification used a fresh synthetic workspace and proved
  sheet matching, custom-check failure/correction and immutable saved history.
- Download from **connections**, or load the repository `extension/` folder unpacked.
  Extract, load unpacked in Chrome, and reload an open MoEngage page once.
- Live unpacked Chrome/MoEngage was not available in the connected browser here.
  See `docs/extension-howto.md` for the short acceptance flow.


### WhatsApp follow-up verification

MoEngage ruleset v9 joins template metadata only to the template ID selected in
the saved draft. Tests cover both approval states, different response orders and
missing selected metadata. Extension v0.2.3 clears a displayed verdict when its
template metadata changes, even if the draft response is unchanged. A real local
server check with isolated synthetic data verified selected/unselected template
handling and immutable history. That earlier follow-up passed 353 pytest cases
and included 19 extension runtime scenarios. Later deployment and recovery work
expanded the suite; see the current handoff for the latest validation.
