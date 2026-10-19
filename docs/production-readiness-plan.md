# ADR: Waffled production hosting and data storage

**Status:** Proposed; no purchases or infrastructure provisioning performed by this plan.
**Date:** 14 October 2026
**Deciders:** Waffled owner and engineering team

## Context

Waffled is a FastAPI application with Supabase authentication and PostgreSQL workspace
data. Database policies and functions depend on Supabase's auth schema, auth.uid()
and authenticated role. Raw campaign captures, brief uploads and collected responses
currently live on disk. A database backup alone cannot restore all audit evidence.

The existing deployment configuration requires Mumbai (ap-south-1). Treat this as
the project's hosting constraint; region selection alone does not establish legal
compliance or that every downstream provider processes data only in India.

Six domains were reported purchased on Namecheap. On 19 October 2026 the registries knew
four (waffled.in, waffledhq.com, trywaffled.com, waffled.wtf); waffled.in was on registry
"server hold", and usewaffled.com and waffled.si did not exist. app.waffled.in is the proposed
canonical application address; the registered roots and their www names redirect there.

## Decision

Keep Supabase for authentication and structured data. Use Free while setting up and
testing with synthetic data; upgrade the separate production project to Pro before
customers depend on the service. Select the specific Mumbai region, not general APAC.

Run the application on one AWS Lightsail Ubuntu server in Mumbai, initially the
2 GB public-IPv4 plan, with Docker, Caddy HTTPS and durable application storage.
Back up that storage separately from the database. Private S3 in Mumbai is the
proposed off-server backup destination; live file storage can remain on the durable
volume for the initial invited pilot, with a tested restore process.

Moving live files to S3 or Supabase Storage is later implementation work: neither is
currently wired into the app. Revisit before running multiple application servers.

## Options considered

| Option | Complexity for this code | Cost | Scalability | Team familiarity |
|---|---|---|---|---|
| Supabase Free | Low | $0; limited quotas, no included automatic backups | Suitable for setup and small tests | Existing integration |
| Supabase Pro | Low | From $25/month with one Micro project within included quotas | Upgrade compute/storage as needed | Existing integration |
| AWS managed PostgreSQL, such as RDS | High: auth integration and Supabase-dependent SQL need a migration design | Quote instance, storage, backups and availability separately | Appropriate when AWS control or larger workloads justify it | Not established |
| Self-host PostgreSQL or full Supabase | High: team operates database/auth, upgrades and recovery | Infrastructure plus engineering/operations time | Requires deliberate capacity and failover work | Not established |

## Trade-off analysis

Supabase Pro removes Free's inactivity pausing and includes daily database backups
with seven-day retention. Daily backups can still lose changes since the last
backup; choose and document acceptable recovery targets. Point-in-time recovery
is a separate paid option if that loss window is unacceptable.

AWS PostgreSQL is a viable future option, but PostgreSQL compatibility alone does
not replace Supabase Auth or the existing authorization SQL. Migrating now adds
launch work without an established benefit for Waffled's current scale.

A single Lightsail server is a modest pilot starting point, not high availability.
An instance outage interrupts service until restart or restore. Validate expected
concurrent use and upload sizes before accepting a production capacity target.

## Budget

- Lightsail: $12/month for the 2 GB Linux public-IPv4 instance.
- Supabase: from $25/month for Pro with one Micro project within included quotas.
- Base total: $37/month before tax, backup storage, email, usage overages and any
  model-provider charges. Additional Supabase projects/compute can increase this.
- The six domains use one application server. Domain renewal fees are separate.

## Consequences

- Existing auth and database behavior can be retained, reducing migration work.
- Free can support preparation without being the launch dependency.
- Raw files need their own backups, retention policy and restore evidence.
- Team must own server updates, monitoring, incident response and recovery.
- Model-provider configuration must be reviewed separately; a local model on a
  developer laptop will not be available inside the production container.

## Action items and launch workflow

| Order | Owner | Work | Completion evidence |
|---|---|---|---|
| 1 | Team | Set up company-owned AWS and Supabase access, administrator MFA, billing alerts, operating owner and approved budget | Accounts and responsible owner confirmed |
| 2 | Team | Create the Lightsail server in Mumbai: Ubuntu 24.04, 2 GB, attached static IP, ports 80/443 open, SSH restricted, automatic snapshots | Instance region, IP and access verified |
| 3 | Team + deployment operator | Create a separate Supabase production project in specific Mumbai; keep development separate; privately configure database/auth keys | Region and isolated project verified |
| 4 | Deployment operator | Deploy reviewed main, apply migrations, enable invite-only access with approved creators, preserve encryption key, use durable storage, keep admin key out of app runtime | Production preflight passes; containers healthy |
| 5 | Team + deployment operator | Set Namecheap app A record plus root/www records for all six domains; preserve mail/verification records; issue HTTPS certificates | DNS matches static IP; all HTTPS redirects preserve path/query; canonical /readyz passes |
| 6 | Team + deployment operator | Set Supabase Site URL and exact auth redirects; configure verified SMTP sender and email confirmation; configure Google OAuth/Drive and permitted pilot users | Sign-in, verification, reset, Sheets import and reconnect tested |
| 7 | Deployment operator | Review authorization, secret exposure, request limits, logs and model-provider configuration; validate isolation between two workspaces | Unauthorized users cannot read or alter other workspace data; no credentials in browser/extension/logs |
| 8 | Team + deployment operator | Set retention/deletion policy, encrypted database and file backups, separate key recovery, and private Mumbai backup storage; agree recovery targets | Restore into separate staging successfully opens an old result and its raw evidence |
| 9 | Deployment operator + pilot testers | Complete real MoEngage bad/corrected campaign cases, Sheets reimport, hosted extension session/logout and invited teammate flow; check persistence after redeploy | Recorded saved run links and acceptance results for each supported channel |
| 10 | Team + deployment operator | Upgrade production to Pro, monitor /readyz, disk/DB usage and errors; perform expected-load test and rollback rehearsal | Paid plan and monitoring verified; performance target and rollback evidence recorded |
| 11 | Team | Invite a small pilot, with support owner and explicitly accepted coverage | All preceding gates passed or scope narrowed explicitly |

The temporary Render demo was retired on 19 October 2026 at the owner's request, before
this workflow was verified: until the Mumbai server is live there is no hosted copy, and
demos run locally. Do not copy test users or captures from the development project to the
new one without an explicit migration plan.

## References

- [Supabase pricing](https://supabase.com/pricing)
- [Supabase inactivity pausing](https://supabase.com/docs/guides/platform/free-project-pausing)
- [Supabase backups](https://supabase.com/docs/guides/platform/backups)
- [Supabase regions](https://supabase.com/docs/guides/platform/regions)
- [Supabase production checklist](https://supabase.com/docs/guides/deployment/going-into-prod)
- [Lightsail pricing](https://aws.amazon.com/lightsail/pricing/)
- [S3 bucket regions and private access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingBucket.html)
- Existing implementation/runbook: docs/hosting-production.md and documentation/10-launch.md
