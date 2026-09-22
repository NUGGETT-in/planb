# Teammate local setup and missing auth emails

Git contains application code, not accounts, private configuration or provider
settings. A successful pull alone cannot reproduce the owner's Google setup.

## Use the shared development project

1. Pull main and install dependencies using the repository README.
2. Obtain the approved development configuration from the project owner through
   the team's private credential channel. Put it in `.env` at the repo root.
   Required names: SUPABASE_URL, SUPABASE_ANON_KEY and DATABASE_URL. Account
   administration/test scripts additionally need SUPABASE_SERVICE_ROLE_KEY.
   Do not send that service key to a browser or extension, or commit `.env`.
3. All values must belong to the same Supabase project. A locally created account
   does not automatically exist in the shared project, or vice versa.
4. Run `python scripts/preflight.py --local --online --json` using the repo's
   virtual environment. Read the auth_backend and email_delivery fields. Resolve
   configuration errors before trying to sign in. This does not prove inbox
   delivery or completion of Google consent.
5. Start waffled and use http://127.0.0.1:8321 consistently. Sign in with the
   account provisioned in that project. Passwords do not belong in this guide.
6. Download the extension from that running website. Sign in in the same Chrome
   profile, disable old copies, load the unpacked extension and reload saved
   MoEngage tabs once. The extension needs no second login.

Google token encryption is per installation unless PLANB_TOKEN_KEY is explicitly
shared by the owner. Keep generated `data/google-token.key` private and persistent.
If the same account switches installations with different encryption keys,
reconnect Google there; do not copy stored tokens or bypass decryption errors.

## Google sign-in and private Sheets

The owner configures the Google OAuth web client and Supabase Google provider.
For the existing shared project, do not create replacement clients or secrets.

- Google Cloud project: waffled-508617. In Google Auth Platform → Audience, check
  the Testing audience. Each teammate who needs the unverified testing app must
  be included as a test user, including misha@nuggett.in. This is separate from
  being a workspace member in waffled or a team member in Supabase.
- Supabase Authentication → URL Configuration: Site URL
  http://127.0.0.1:8321. Allow /auth/callback, /auth/callback?** and /auth/recovery
  on that origin. If using localhost, add the equivalent localhost URLs too.
- Google OAuth authorized redirect is the Supabase provider callback, not the
  local app URL. Use the callback displayed by that project's Google provider.
- Connect Google while signed in to waffled with the same email. The Google
  account must own or have permission to read the private sheet.
- Password login gets a teammate into waffled; it does not grant Google Drive
  permission. Connect Google remains an explicit account consent step.

If Google login fails, record the visible error, app origin and whether preflight
says local or hosted. Never include passwords, auth callback tokens or `.env`.

## Why forgot-password emails may not arrive

**Local Supabase:** default mail goes to http://127.0.0.1:54324 on the machine
running Supabase. Open the test inbox, choose the latest reset message and use
its link while waffled is running. It is not delivered to a normal inbox.
After changing supabase/config.toml, restart the local Supabase services using
the normal CLI workflow; do not reset the database or discard its volumes.

**Hosted Supabase:** config.toml does not update the hosted dashboard settings.
The owner must inspect Authentication → Emails → SMTP Settings, Auth logs, and
the email provider's accepted/bounced/suppressed delivery events. Supabase's
default sender is restricted and is not a reliable customer mail service:
https://supabase.com/docs/guides/auth/auth-smtp

Configure an approved sender with the provider's SMTP host, port, username,
password and verified sender address directly in Supabase. Enter secrets there,
not in chat or Git. The app's SMTP_* settings only control workspace invitation
emails; they do not configure Supabase password recovery.

Check the recovery email template uses the provider-generated confirmation URL,
and that the redirect allowlist includes the app's recovery URL. Check spam and
provider suppression/bounce logs. A 200 response only accepts the request; it
does not prove the recipient received a message. Do not request repeated emails
in a loop; rate limits can make the diagnosis harder.

Acceptance: request one reset for an existing authorized test account, receive
the email, open the newest link, enter the new password yourself, then sign in
with it. Record delivery and sign-in success without recording the password.
