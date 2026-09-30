# waffled V1 demo guide

## Start

Run `start-waffled.bat` from this folder. The root `START_WAFFLED.bat` points here too.
The app listens on <http://127.0.0.1:8321>. Its configured database is Supabase in
Mumbai. Keep `.env` private. The older `../planb-demo` app is not the V1 target.

The dedicated synthetic login is stored in `data/v1-demo-login.json`. To prepare
one on another machine, run `python scripts/prepare_v1_demo.py` with this folder's
virtual environment. It creates a confirmed synthetic account and an isolated
organisation. It does not import customer archives or send invitation emails.

Start in **demo studio**, load the sample brief, check a wrong 50% offer, then
check the corrected 20% offer. Repeat on any of the five channels. Add a custom
check, re-run, and show history. Use your own email/password account for private
Google Sheets and real campaign captures.

## Enable Google once

Completed for the local owner pilot on 15 September 2026: company client,
Supabase Google provider, local callback allow list, real Google login and
read-only spreadsheet listing. These steps remain here for another environment;
the existing local client does not need recreating.

1. Create a Google Cloud project (or use your app's existing project), enable
   **Google Drive API**, and configure the OAuth consent screen. During testing,
   add the Google account you will demonstrate with as a test user.
2. Create a **web application** OAuth client. Use the callback URL shown in your
   Supabase project's Authentication → Providers → Google panel as Google's
   authorised redirect URI. It ends in `/auth/v1/callback`.
3. Enable the Google provider in Supabase, saving the client ID and client secret
   there. Do not paste secrets into chat or commit them.
4. In Supabase Authentication → URL Configuration, allow
   `http://127.0.0.1:8321/auth/callback` and
   `http://127.0.0.1:8321/auth/callback?**` for the local app. If using `localhost`,
   add that origin too. Hosted deployments use their own HTTPS origin.
5. Add the Google consent scopes `openid`, `email`, `profile`, and
   `https://www.googleapis.com/auth/drive.readonly`. The last scope permits reading
   private sheet contents and listing spreadsheets. Public distribution may need
   Google's OAuth verification; a configured test user can rehearse first.
6. Sign in to waffled with the same email address as that Google account. Open
   **connections → connect google**, approve read access, and select a sheet.
7. Loading a sheet preserves its tabs, archives the exported bytes, checks the
   brief itself and saves a snapshot. Reload the sheet manually after editing it.

This design follows [Supabase Google sign-in](https://supabase.com/docs/guides/auth/social-login/auth-google),
[provider token ownership](https://supabase.com/docs/guides/auth/social-login), and
[Google Drive export](https://developers.google.com/workspace/drive/api/guides/manage-downloads).
Supabase does not refresh provider tokens for the application. V1 therefore stores
only a short-lived access grant and asks the user to reconnect on expiry.

For production or multiple server instances, set `PLANB_TOKEN_KEY` to one shared
Fernet key in the host's secret manager, with `ENV=production` and `PLANB_BASE_URL`
set to the HTTPS origin. Local development generates an ignored
`data/google-token.key`. Rotating or losing it requires reconnecting Google;
existing sheet snapshots remain usable.

## Real MoEngage rehearsal

Extension v0.2.7 checks the campaign's links by default (it never opens unsubscribe, logout or account-delete links; those are reported as not checked). It includes an **approved sheet** dropdown. Connect Google on the
website using the existing login, return to MoEngage, choose a sheet and click
**load selected sheet**. The extension saves the workspace snapshot and sends its
exact ID with subsequent checks. **More** loads another page of Google files.
Reloading a sheet makes a new snapshot; old verdicts retain their original one.

For an existing installation, use **connections → download extension**, extract
v0.2.7 over the existing unpacked folder, then click its **Reload** button in
`chrome://extensions`. Reload already-open MoEngage tabs once. The panel header
must say **extension v0.2.7** and show the orange W logo followed by **Waffled**. If Chrome
still lists planB, inspect its installed folder/version and remove a duplicate old
installation only after confirming which one you are replacing.

1. Use Chrome and load `extension/` unpacked through `chrome://extensions`.
2. Sign in to the waffled website in the same Chrome profile and select the
   organisation containing the sheet. The extension reuses that session; there
   is no separate login form.
3. Open a saved MoEngage campaign in your own workspace. Capture is automatic
   on a fresh install. Reload an already-open campaign once after installing
   or updating, then visit its steps normally.
   Moving between steps of the same recognised campaign editor retains its
   captured draft. Changing campaigns clears the previous draft; a real page
   reload still clears old data. If MoEngage does not fetch a draft response,
   waffled cannot reconstruct it: save and manually reload the draft to observe it.
4. Click **run checks**. Review the campaign, sheet match, findings and unavailable
   evidence. The result link opens the same saved history as the web app.
5. Correct the draft in MoEngage, capture again and re-run. Opening an old result
   never changes it. Web **re-check this saved capture** uses the old campaign
   bytes with current rules and sheet; it does not refresh the MoEngage draft.

The v0.2 extension runtime and real backend integration were tested with
synthetic captures, including website token refresh, sheet/custom checks and
immutable history. Live unpacked Chrome/MoEngage remains a separate acceptance
step. The available browser here cannot load Chrome extensions. In-app creative
fields and some delivery/schedule settings remain limited by what was captured.
Absent fields are explicitly unverified.

### Owner acceptance checklist

1. In Chrome, visit `http://127.0.0.1:8321/connections`, sign in as the same
   Google account and download the extension. Extract the ZIP, open
   `chrome://extensions`, enable developer mode, choose **load unpacked**, and
   select the extracted folder containing `manifest.json`. If already installed,
   reload that extension after pulling updates.
2. Connect Google in waffled. Choose a private sheet containing only synthetic
   test data, load its snapshot and confirm the expected campaign row and tabs.
   Keep this sheet private; publishing it would not test private-sheet access.
3. Open a saved MoEngage test draft in the same Chrome profile. Reload once after
   installing the extension, then visit the draft steps normally. Confirm capture
   starts, the panel identifies the correct campaign and no second login appears.
4. Use a known mismatch, such as a 50% offer against a 20% approved offer. Run
   checks, confirm the mismatch and save the result link. Correct and save the
   draft yourself, reload it and run again. Verify the original result is unchanged.
5. Add a custom required-text check for a phrase absent from the draft. Run it,
   confirm the finding, then use a matching phrase and verify the new result.
6. Switch to another campaign and ensure the panel does not check the previous
   campaign silently. Pause/resume capture. On an unrelated website, confirm the
   waffled panel is unavailable. Sign out of the website and verify extension
   access ends; sign back in and verify it recovers without an extension login.
7. Change the test sheet, reload its snapshot and verify only new runs use it.
   Disconnect Google: listing/import should require reconnecting while existing
   snapshots and history remain accessible. Repeat after grant expiry.
8. From the login page choose **forgot your password**, request a reset for your
   own test account and follow the delivered link. Enter and submit the new
   password yourself. Confirm new-password login works. The owner reports this
   recovery flow works; repeat for a pilot account when needed. Do not use a
   synthetic demo email for this check.

Record the date, website commit, extension version, channel, expected/actual
result and saved run link. Repeat draft checks for every channel promised to the
first pilot. A green synthetic demo alone does not establish these results.

## Checks and history

Custom checks support required text, inclusion/exclusion, equality, minimum or
maximum length, and equality with a matched sheet field. No user code or regex is
executed. Admins can edit or disable rules; members can view and run them.
Each version has a distinct finding identity, so an old intentional decision
cannot suppress a newly changed rule. Disable a check through its edit screen.

History supports name search, channel and verdict filters, and 50 results per
page. Run records preserve passed custom checks as well as failures. A successful
brief match is recorded even when there were no brief findings.

## Verification

Run `.venv-win\Scripts\python.exe -m pytest -q` from this folder. Database tests
use the configured Supabase project and create isolated test organisations. Google
and MoEngage calls in the V1 tests use controlled fixtures/mocks. The real Google
consent screen needs the owner configuration above; passing protocol tests is
not proof that this external configuration has been completed.
