# Deployment readiness: 19 October 2026

**Decision: do not invite customers yet.** Local code and deployment checks can be
prepared here; a live launch still requires the Mumbai infrastructure, DNS,
production authentication, backups and real workflow acceptance below.

## Audit scope and evidence

- Reviewed the FastAPI startup/configuration checks, authentication/session errors,
  request limits, campaign URL fetching, Docker build context, Compose, Caddy,
  migrations/bootstrap, extension packaging and post-deploy checker.
- The initial main commit was `2defe9bcfa57edf15476649e3cebc2dc6a9964c9`.
  Its [GitHub CI run](https://github.com/NUGGETT-in/planb/actions/runs/39218846984)
  passed, including the existing container checks. New changes require their own CI.
- Local online preflight passed against the configured development project:
  database/schema/storage and Google-provider availability. This does not prove
  real email delivery, private Sheets import, MoEngage capture or production setup.
- Production preflight correctly fails on this laptop: production base URL,
  encryption key, durable storage path, invite-only setting and ENV are absent.
  No production env file or server access was found. Development settings were
  not converted to production and its shared pilot gate was not enabled.
- Caddy adapts and validates with PLANB_DOMAIN=app.waffled.in. That proves syntax,
  not certificate issuance. app.waffled.in did not resolve during this audit.
- Dependency consistency passed. An installed-package audit found only an old pip
  installer; after upgrading it, the audit found no known vulnerabilities.
- Focused regressions cover request streaming limits, provider outage handling,
  production URL-fetch restrictions, hosted extension settings and checker errors.
  See the final PR/CI results for the complete release test result.

## Fixed in this change

1. Count actual request bytes as they arrive. Chunked/under-declared bodies can no
   longer bypass per-route limits. Reject excessive declared lengths before parsing.
2. Treat Supabase HTTP 429/5xx and malformed success responses as service outages,
   returning 503 while preserving browser sessions instead of logging people out.
3. Disable optional campaign URL fetching in production until it is isolated from
   private networks and metadata services. Hosted link checks stay explicitly not
   verified; the downloaded extension disables the unavailable option.
4. Upgrade the container's pip installer and audit its installed package versions in CI.
5. Keep the Supabase Auth admin key out of the runtime, even if present in the admin
   env file. Migrations only require a privileged database connection, not an unused
   Auth service-role key. The database connection remains a privileged secret.
6. Make the hosted checker report malformed health responses instead of crashing,
   and refuse base URLs containing credentials, query strings or invalid ports.
7. Update the production env example and runbook, including the optional hosted model.

## External launch gates

| Gate | Required result | Who supplies it |
|---|---|---|
| Mumbai server | Lightsail Ubuntu host, attached static IP, durable data volume, snapshots, restricted SSH, HTTP/HTTPS open | Team |
| Production database | Separate Supabase Mumbai project; production plan/budget chosen; encryption and connection settings reviewed; migrations applied | Team + deployment operator |
| DNS | Resolve the waffled.in hold reported in the hosting guide, or choose the already documented app.waffledhq.com alternative; verify the authoritative records in Namecheap | Domain owner |
| Purchased aliases | Reconcile usewaffled.com and waffled.si with their Namecheap orders. They stay outside the active certificate list until DNS is ready | Domain owner |
| HTTPS and auth origins | Correct base URL, valid certificates, exact Supabase callback/recovery URLs, Google OAuth/Drive configuration | Deployment operator + account owner |
| Email and invitations | Verified sender, email confirmation, password-reset delivery, correct recipient and explicit invite-link acceptance | Account owner + tester |
| Data separation | Two real hosted pilot workspaces cannot access each other's captures, sheets, runs or rules | Deployment operator |
| Backup and restore | Back up database AND raw file volume; recover encryption key; restore into separate staging and open an old run with its evidence | Team + deployment operator |
| Data handling | Approved retention/deletion policy and review of any model provider that receives rule descriptions | Team |
| Real acceptance | Private-sheet import/reimport, bad/corrected MoEngage drafts, logout/refresh, downloaded extension and persistence after redeploy | Pilot tester |
| Operations | Named support owner, /readyz monitor, disk/database alerts, expected-load test and rollback rehearsal | Team + deployment operator |

## Deployment and verification sequence

Use [the production runbook](hosting-production.md) after the accounts and server
are ready. Do not reuse the development database for the production gate.

On the host, after privately filling `.env.production`:

```sh
C="docker compose --env-file .env.production -f compose.production.yml"
$C build
$C run --rm app python scripts/setup_supabase.py
$C run --rm app python scripts/configure_pilot.py --creator-email APPROVED_OWNER_EMAIL
$C run --rm app python scripts/preflight.py --online --json
$C up -d
```

Substitute the approved owner email. Keep the encryption key private and backed
up. Run the outside-in checks from a machine that is not the host:

```sh
python scripts/check_hosted.py https://app.waffled.in \
  --redirect waffled.in --redirect waffledhq.com \
  --redirect trywaffled.com --redirect waffled.wtf
```

Add the other purchased domains after their DNS is ready and the Caddyfile/guide
are updated together. Download a fresh extension from the hosted site. Complete
the manual gates above, including restore and workspace-isolation acceptance.

## Rollback and observation

- Keep the previous reviewed Git revision/image and the current durable volumes.
- Observe readiness, auth failures, request errors and latency for at least 15
  minutes after deployment, and compare with the accepted staging baseline.
- Halt pilot invitations if readiness fails repeatedly for two minutes, sign-in or
  private-sheet import breaks, or saved results disappear after redeploy.
- Any workspace-isolation failure is an immediate stop: restrict access, preserve
  evidence and investigate before reopening.
- Roll back application code to the previous accepted revision and rebuild/recreate
  the app. Do not automatically reverse SQL migrations or replace/delete data.
- If a migration is incompatible with the previous image, pause the rollout and
  use the tested recovery plan. Never use `docker compose down -v`.

No live deployment or production restore is claimed by this report.
