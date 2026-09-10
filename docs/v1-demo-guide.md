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

1. Use Chrome and load `extension/` unpacked through `chrome://extensions`.
2. Sign in to the waffled website in the same Chrome profile and select the
   organisation containing the sheet. The extension reuses that session; there
   is no separate login form.
3. Open a saved MoEngage campaign in your own workspace. Capture is automatic
   on a fresh install. Reload an already-open campaign once after installing
   or updating, then visit its steps normally.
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
