# Invited pilot launch: September 2026

Target: invite the first pilot customers before 15 September, with the go/no-go review on 14 September. This is a target conditional on hosting, Google setup, email delivery and real campaign acceptance; code completion alone is not a live launch.

**September 14 decision:** complete and demonstrate the customer workflow locally first. Hosting follows the local acceptance demonstration; a domain is not required for this step. The company owner can access Google Cloud and Supabase using pavan@nuggett.in.

## Local acceptance first

Start `start-waffled.bat`, then run `.venv-win/Scripts/python.exe scripts/preflight.py --local --online --json` from the repository. This checks local settings, schema/storage, Google token encryption and whether the Google provider is enabled. It does not require production hosting or enable the shared database's pilot gate. Without `--online`, it only inspects configuration. Reports omit secret values.

A passing report is configuration evidence only. Complete the private-sheet and Chrome/MoEngage walkthrough below at `http://127.0.0.1:8321`, with the local callback URLs from `docs/v1-demo-guide.md` configured in Supabase. Record actual saved run links. Google provider availability alone does not prove OAuth consent, Drive API access or a successful import.

## Customer experience

An invited customer signs in, connects their own Google account, imports an approved sheet and creates/saves a draft in MoEngage. The extension uses the same website login, captures supported responses locally and checks the draft on a user click. waffled compares it to the imported snapshot, explains findings and saves history. No campaign is sent or edited by waffled. After editing a campaign, the marketer saves and reloads it themselves. The extension never reloads a tab.

Final branding and design do not block a pilot. Use a temporary subdomain on a domain the team controls, then update the base URL, Google redirect allow list and extension package when it changes.

## Decisions and access the team must supply

1. A temporary hostname and access to its DNS settings.
2. An approved Mumbai hosting account/server. The prepared option is one Docker host behind Caddy HTTPS, with a persistent volume; it is not a purchased or running server.
3. Someone signed into the Google Cloud and Supabase project dashboards with permission to configure authentication. This is the company's one-time setup, not something each customer has to do.
4. A verified sender/email provider for signup, password reset and optionally application invitations.
5. One approved email address for the initial pilot workspace creator, plus pilot users and a real MoEngage test workspace.

Do not share passwords or private keys in chat. Enter them in the provider dashboard or the host's private environment file.

## Prepared implementation

- Password recovery: /auth/recovery requests a link and updates the password through Supabase. Recovery tokens are removed from the URL immediately, remain in memory and are checked before the password form is enabled.
- Extension 0.2.3: /extension/download embeds PLANB_BASE_URL and the exact authentication provider in config.js and manifest permissions. Hosted packages exclude local website cookies. A fresh download automatically uses the hosted origin.
- Durable files: PLANB_STORAGE_DIR contains raw_uploads, raw_briefs, raw_collect and data. Existing development paths remain compatible.
- Startup configuration checks refuse missing production secrets, insecure website/provider origins, relative storage paths, the development region override or a PLANB_INVITE_ONLY value other than 0 or 1. Sign-ups stay open unless PLANB_INVITE_ONLY=1; with it set, readiness also requires the database pilot gate to be enabled.
- /healthz is process liveness. /readyz checks applied migrations, database access, storage writes and the configured pilot gate. It returns a generic 503 when unavailable.
- Invitation gate: pilot_access is RLS protected with no client write access. create_organization also checks the gate for direct Supabase RPC calls. Approved workspace creators can bootstrap teams; teammates join existing workspaces through invitations. Existing workspaces are preserved.
- Dockerfile, compose.production.yml, deploy/Caddyfile and deploy/production.env.example prepare an HTTPS deployment. Docker/Compose validation runs in CI because Docker is unavailable on this Windows host.
- scripts/preflight.py checks configuration without printing secret values. Its default checks every required production setting even from a development shell; --local selects local acceptance configuration and --json emits a machine-readable report.

## Deployment runbook (server administrator)

Provision a Linux Docker host in the approved Mumbai region with encrypted persistent storage and private backup storage in that region. Allow HTTPS/HTTP inbound; limit SSH to the administrator. Do not expose the app's port 8321 directly.

Clone the reviewed main branch. Copy deploy/production.env.example to .env.production on the host and enter real values privately. PLANB_DOMAIN is a hostname; PLANB_BASE_URL is its HTTPS origin. Generate PLANB_TOKEN_KEY with Fernet and save it in the team's secret manager. Do not replace an existing key without planning reconnection.

Use Docker Compose v2. Commands below are run from the repository directory:
~~~sh
docker compose --env-file .env.production -f compose.production.yml build
docker compose --env-file .env.production -f compose.production.yml run --rm app python scripts/setup_supabase.py
docker compose --env-file .env.production -f compose.production.yml run --rm app python scripts/configure_pilot.py --creator-email APPROVED_OWNER_EMAIL
docker compose --env-file .env.production -f compose.production.yml run --rm app python scripts/preflight.py --online
docker compose --env-file .env.production -f compose.production.yml up -d
~~~

Replace APPROVED_OWNER_EMAIL with the approved founder/admin email. Repeat --creator-email for each permitted workspace creator. This command replaces the creator allow list while preserving existing workspaces and invitations. Do not enable the gate in a shared developer database unintentionally.

The app runtime does not require SUPABASE_SERVICE_ROLE_KEY; keep administration credentials in a separate secure bootstrap environment when practical. The database migration connection needs schema-administration privileges; ordinary requests are downgraded to the authenticated database role with RLS.

Point the hostname's DNS to the server before starting the proxy. Caddy obtains and renews TLS certificates when DNS, ports 80/443 and persistent certificate storage are available. Keep the app storage and Caddy certificate volumes across deployments. Never use compose down -v as an upgrade command.

A failing Google preflight is an external configuration blocker; do not label the full Sheets workflow ready until it passes and a real import succeeds.

## One-time Google setup, in plain language

Google must know which application is requesting permission. A company team member configures this once; customers later just click Connect Google.

1. Sign into Google Cloud Console with the company-controlled Google account. Select/create the company's project.
2. Enable Google Drive API and configure the OAuth consent screen with the temporary app identity and support contact.
3. For an initial external testing pilot, add only the authorised pilot Google accounts as test users. Confirm current testing and scope-verification limitations in Google Cloud.
4. Create a web application OAuth client. In the Supabase Google provider panel, copy its displayed callback URL into the OAuth client's authorised redirect URI.
5. Enter the client ID and secret into that Supabase provider panel and enable Google. Secrets stay there.
6. In Supabase URL Configuration, set the website's Site URL and allow the exact hosted /auth/callback and /auth/recovery paths. Include the Sheets flow query variants described in docs/v1-demo-guide.md; avoid unrelated wildcard origins.
7. Configure the requested openid, email, profile and drive.readonly scopes.
8. Use a real waffled account matching the Google email. Connect a private test sheet, inspect all relevant tabs, edit and reimport it, then disconnect/reconnect.
9. The current grant lasts about 50 minutes; snapshots persist, and importing after expiry requires reconnecting. Sheets are not continuously synchronised.

Public availability with restricted scopes may require Google's verification. That external review is not something the team can guarantee by 15 September. Keep the initial pilot within the permitted testing configuration until requirements are resolved.

Official references:
- https://supabase.com/docs/guides/auth/social-login/auth-google
- https://supabase.com/docs/guides/auth/redirect-urls
- https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification

## Email and recovery acceptance

Configure Supabase Auth SMTP and a verified sending domain for signup confirmation and recovery. This is separate from SMTP_HOST used by waffled's invitation mail. Copied invite links remain available if app invite mail is not enabled.

Using test users, prove:
- Signup confirmation arrives and completes on the hosted origin.
- Forgot password sends the intended callback; expired links give a useful error.
- A valid link updates the password; the new password works and the previous one does not.
- Signing out leaves the extension disconnected; signing back in reuses the website session.
- Uninvited users see the pilot waiting page and cannot create a workspace, including through direct RPC.
- Approved workspace creators can create a workspace; invited teammates join it.

Official recovery/email reference: https://supabase.com/docs/guides/auth/passwords

## Pilot acceptance evidence

Record the tester, date, app commit, extension version, channel, steps, actual result and saved run link.

For each advertised channel:
1. Import a private approved sheet.
2. Capture a saved real MoEngage draft with a known mismatch.
3. Verify the mismatch and evidence; missing fields must remain unverified.
4. Save the correction, manually reload and capture again; verify the mismatch resolves.
5. Add a client rule and demonstrate pass, fail and advisory treatment.
6. Reopen the earlier result and confirm its capture, brief and rule versions remain unchanged.

Also test unrelated tabs, campaign A-to-B navigation, logout, workspace switching, pause/resume and WhatsApp selected-template metadata. Do not send real campaigns during acceptance. Limit the first pilot to channels that pass this walkthrough; synthetic channel tests are not a substitute.

## Operations and restore drill

Before customer data arrives, nominate the support and incident owner, approve retention/deletion procedures, and configure an external uptime check on /readyz. Application logs should avoid request bodies, tokens and raw campaign data; access logging is disabled in the prepared container command.

Back up both:
- Supabase database, including the auth and application data needed for restoration.
- The durable waffled file volume and required encryption key, with access limited to the deployment team.

A database-only backup does not preserve archived HARs or sheet exports. Use encrypted host-volume snapshots or a private backup process in the approved region. Pause writes while taking a coordinated application/database backup if your backup system cannot guarantee consistency.

Restore into a separate staging database and volume first. Configure the staged app with the restored key, then open a known old run, re-check its saved capture, inspect its brief snapshot, verify workspace isolation and test a new capture. Record the backup timestamp, restored run IDs and result. A backup checkbox is not satisfied until this drill succeeds.

For application rollback, deploy the previous reviewed image/commit against the same durable volume. Do not reverse migrations automatically or delete volumes. This migration is additive; keep the invitation gate enforced when rolling back an older application.

## Date-by-date plan

| Date | Work and evidence |
| --- | --- |
| Sep 9–10 | Finish/test launch code; choose temporary hostname and Mumbai host; start Google and email configuration. |
| Sep 11 | Deploy staging HTTPS; verify recovery/email, private Sheets import and generated extension installation. |
| Sep 12 | Real MoEngage bad/corrected cases for pilot channels; fix defects and verify customer custom checks. |
| Sep 13 | Invite a small pilot team; complete workspace-isolation, persistence and restore acceptance. |
| Sep 14 | Freeze the accepted build, run go/no-go review, onboard approved pilot users and document remaining coverage limits. |
| Sep 15 | Pilot operating/support day, not the first attempted deployment. |

Go only when real integrations, access isolation, durable history and restore tests pass. If a channel or external provider is still blocked, narrow the pilot scope explicitly rather than claiming full coverage.


## External pilot Google setup

Use a dedicated production OAuth client/project and Supabase environment. The current
internal pilot uses a legacy Drive read-only grant. For per-file access enable Drive
API and Google Picker API, and configure the Google provider in that environment.
Set both WAFFLED_PICKER_PROJECT_NUMBER and WAFFLED_PICKER_BROWSER_KEY on the server.
Use the OAuth client's numeric project number and a browser key restricted to the
Picker API and the exact site's HTTPS referrer. Only the browser key is public.
Register the production Supabase auth callback in Google and the hosted auth
callback and recovery URLs in Supabase. Request openid, email, profile and drive.file.
Google's permission includes edits to selected files; waffled only lists, reads
metadata and exports sheets. Test on a fresh account with synthetic files.

Prepare the actual public homepage, privacy policy, verified domain and monitored
support contact in Google Auth Platform > Branding. Review Audience, Data Access
and Verification Centre for the production client before publication. Keep pilot
workspace admission invite-only. The OAuth audience and workspace roles are separate.

Acceptance: a fresh external account signs in, selects one private synthetic sheet
in Picker, and sees all expected channel rows in Briefs. Check cancellation,
reconnect, and that an unselected file cannot be imported by pasted ID. Verify the
extension lists selected sheets, detects a saved MoEngage draft and saves separate
verdicts for wrong and corrected copy. Repeat with a second workspace to verify
isolation. Test the release on staging before moving existing customers or tokens.
