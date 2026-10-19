# Hosting waffled on our own domain, in Mumbai

The planned production deployment: **`https://app.waffled.in`**, on one small server in AWS Mumbai
(ap-south-1), with its own production Supabase project, also in Mumbai. The other domains
forward to it. This is the setup customer data is allowed on. The free Render site
(`docs/hosting-free-demo.md`) is not.

Everything needed is already in the repo: the `Dockerfile`, `compose.production.yml`,
`deploy/Caddyfile` (automatic HTTPS) and `deploy/production.env.example`. The short
technical runbook is in `documentation/10-launch.md`. This page is the click-by-click
version.

Allow about two hours the first time, most of it waiting for DNS and emails.

## The domains

The owner reported all six as purchased on Namecheap (14 Oct 2026). What each registry
itself says, checked on 19 Oct 2026, is what matters for DNS and certificates:

| Domain | Registry says (19 Oct) | Job |
|---|---|---|
| `waffled.in` | registered, Namecheap nameservers, but **on "server hold"**: the `.in` registry has switched its DNS off, so nothing on it resolves | the product: `app.waffled.in`. The root forwards to it until there is a marketing site. |
| `waffledhq.com` | registered, DNS on Namecheap | forwards to `app.waffled.in` |
| `trywaffled.com` | registered, DNS on Namecheap | forwards to `app.waffled.in` |
| `waffled.wtf` | registered, DNS on Namecheap | forwards to `app.waffled.in` |
| `usewaffled.com` | **no such domain** | check the Namecheap order; left out of the Caddyfile until it exists |
| `waffled.si` | **no such domain** | check the Namecheap order; left out of the Caddyfile until it exists |

Re-check any time with `nslookup <domain> 8.8.8.8`. "Non-existent domain" means it does
not resolve yet, whatever the order page says.

Why `waffled.in`: it is the exact name, it is short, and an Indian address fits the
"your data stays in India" promise. `app.` keeps the root free for a marketing site later.

## Before you start

- `main` must contain the pre-hosting hardening (merged 13 Oct 2026). Deploy only from `main`.
- Never paste a password, key or connection string into a chat. Type them into the
  dashboards and into `.env.production` on the server.
- Keep the production Supabase project separate from the development one. Production
  switches on the invite-only gate, and on the development database that breaks every test
  that creates a user.

## Step 1: give `waffled.in` DNS (you, 5 minutes, plus the registry's time)

**First, the hold.** On 19 Oct the `.in` registry had `waffled.in` on "server hold", which
switches its DNS off however the nameservers are set. For a new `.in` domain this almost
always means the owner contact details are not verified yet. In Namecheap, look for a
verification email for `waffled.in` (check spam), complete the owner contact details on the
domain, and if it is still on hold after a day, ask Namecheap support to have the hold lifted.

If you would rather not wait, every step below works with `waffledhq.com` instead, which
resolves today: use `app.waffledhq.com` for `PLANB_DOMAIN` and `PLANB_BASE_URL`, and swap
it into the Supabase and Google steps. Moving later means downloading the extension again.

Then the nameservers:

At Namecheap: Domain List, then `waffled.in`, then **Nameservers**. Check which DNS
provider is authoritative. If the domain has no existing DNS service or mail records,
choose **Namecheap BasicDNS**. Preserve any existing mail, verification and other
service records; changing nameservers requires copying them to the new provider.
Check with:

```powershell
nslookup waffled.in 8.8.8.8
```

When it stops saying "Non-existent domain", it is ready.

## Step 2: the production Supabase project (you, 10 minutes)

Supabase dashboard, then **New project**:

- name: `waffled-production`
- region: **South Asia (Mumbai)**. The app refuses to start on any other region.
- database password: generate one and keep it in the password manager.

Later steps need four values from it:

- `SUPABASE_URL`: Settings, API, Project URL. **No** `/rest/v1` on the end.
- `SUPABASE_ANON_KEY`: Settings, API, `anon` `public` key.
- `SUPABASE_SERVICE_ROLE_KEY`: Settings, API, `service_role` key. Setup only (see step 6).
- `DATABASE_URL`: Settings, Database, Connection string, URI, with the selector on
  **Session pooler** (port 5432, host `aws-0-ap-south-1.pooler.supabase.com`). Replace
  `[YOUR-PASSWORD]` and write `#` `[` `]` in it as `%23` `%5B` `%5D`.

## Step 3: email (you, 20 minutes)

Since 19 Oct 2026 an invite is accepted only by opening its link while signed in as the
invited address, so a stranger who signs up as that address gets nothing. Email
confirmation is still worth switching on: without it anyone can create an account under an
address they do not own. It needs a real email sender, and now that we own a domain, we can
have one.

1. At **resend.com**, add the domain `waffled.in`. Resend shows a handful of DNS records
   (TXT and MX). Add each one exactly as shown in `waffled.in`'s DNS, then press Verify in
   Resend.
2. In Resend, create an API key with "sending" permission.
3. In the **production** Supabase project, open the Authentication SMTP settings and enter:
   host `smtp.resend.com`, port `587`, user `resend`, password = the Resend API key,
   sender `no-reply@waffled.in`, sender name `waffled`.
4. Authentication, Providers, Email: switch **Confirm email** on.
5. Authentication, Rate limits: raise the email limit if a pilot will invite many people at once.

Do the same SMTP setup and **Confirm email** on the development project too, because the
Render demo uses it.

## Step 4: the server (you, 15 minutes)

AWS console, **Lightsail**, Create instance:

- region: **Mumbai (ap-south-1)**
- platform Linux, blueprint **OS only, Ubuntu 24.04**
- plan: the **2 GB** RAM plan (1 GB is too tight to build the image)
- name: `waffled-production`

Then:

- **Networking**, attach a **static IP**. Write it down.
- **Networking**, IPv4 firewall: allow **HTTP 80** and **HTTPS 443**. Edit the SSH rule to
  "restrict to IP address" and enter your own. Never open port 8321.
- **Snapshots**, enable **automatic snapshots**. They stay in the Mumbai region.

## Step 5: point the address at the server (you, 2 minutes)

In `waffled.in`'s DNS, add an **A record** with host `app` and value = the static IP from
step 4. Add the step 10 records now too (`@` and `www` on each forwarding domain): the
Caddyfile already lists those names, so the proxy asks for their certificates the first time
it starts. Check it:

```powershell
nslookup app.waffled.in 8.8.8.8
```

It must show the static IP before step 6 starts the proxy, because Caddy needs it to get the
HTTPS certificate.

## Step 6: install and start (about 20 minutes; I can do this with you)

Connect with Lightsail's browser SSH button, then:

```sh
# docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```

Reconnect so the group change applies, then give the server read-only access to the
private repo:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/waffled_deploy -N ""
cat ~/.ssh/waffled_deploy.pub
```

On GitHub: `NUGGETT-in/planb`, Settings, Deploy keys, Add deploy key. Paste the line it
printed. Leave **Allow write access unticked**. Then, on the server:

```sh
GIT_SSH_COMMAND="ssh -i ~/.ssh/waffled_deploy -o StrictHostKeyChecking=accept-new" \
  git clone git@github.com:NUGGETT-in/planb.git waffled
cd waffled
git config core.sshCommand "ssh -i ~/.ssh/waffled_deploy"
cp deploy/production.env.example .env.production
chmod 600 .env.production
openssl rand -base64 32 | tr '+/' '-_'
```

The last line prints a new encryption key for `PLANB_TOKEN_KEY`. Save it in the password
manager too. Losing or changing it means everyone reconnects Google. Now edit the file
(`nano .env.production`) so it reads:

```
ENV=production
PLANB_DOMAIN=app.waffled.in
PLANB_BASE_URL=https://app.waffled.in
PLANB_STORAGE_DIR=/var/lib/planb
PLANB_INVITE_ONLY=1
SUPABASE_URL=            <- step 2
SUPABASE_ANON_KEY=       <- step 2
DATABASE_URL=            <- step 2
PLANB_TOKEN_KEY=         <- the key just printed
SUPABASE_SERVICE_ROLE_KEY=   <- step 2, for the setup commands below only
SMTP_HOST=smtp.resend.com
SMTP_PORT=587
SMTP_USER=resend
SMTP_PASSWORD=           <- the Resend API key
MAIL_FROM=waffled <no-reply@waffled.in>
```

Then build, set up the database, switch on the invite-only gate for the people allowed to
create workspaces, check everything, and start:

```sh
C="docker compose --env-file .env.production -f compose.production.yml"
$C build
$C run --rm app python scripts/setup_supabase.py
$C run --rm app python scripts/configure_pilot.py --creator-email pavan@nuggett.in
$C run --rm app python scripts/preflight.py --online
$C up -d
```

Repeat `--creator-email` for anyone else who may create a workspace. Everyone else joins by
invite. Preflight should print a line starting `configuration checks passed`. The only expected
complaint is the Google provider if step 8 is not done yet.

Once it is running, delete the `SUPABASE_SERVICE_ROLE_KEY=` line from `.env.production`. The
running app never uses it; only the setup commands do.

## Step 7: tell Supabase the address (you, 2 minutes)

Production project, Authentication, **URL Configuration**:

- Site URL: `https://app.waffled.in`
- Redirect URLs, all three:
  `https://app.waffled.in/auth/callback`,
  `https://app.waffled.in/auth/callback?**` and
  `https://app.waffled.in/auth/recovery`

## Step 8: Google sign-in and Sheets (optional, 10 minutes)

The production project has its own callback, so Google has to be told about it:

1. Production Supabase, Authentication, Providers, **Google**: copy the callback URL it shows.
2. Google Cloud Console, the existing OAuth client, **Authorised redirect URIs**: add that URL.
3. OAuth consent screen, **Authorised domains**: add `waffled.in`.
4. Back in Supabase's Google panel: enter the same client ID and secret, then enable it.

While the Google app is in *Testing*, only the listed test users can sign in or connect Sheets.

## Step 9: check it

- `https://app.waffled.in/readyz` says `{"status":"ready"}`. (`/healthz` only proves the
  process is up; `/readyz` also proves the database, the schema, storage and the invite gate.)
- Sign up with `pavan@nuggett.in`. A confirmation email arrives from `no-reply@waffled.in`.
  After confirming, you land in workspace setup.
- Sign up with any other address: you are told to ask for an invitation. That is the gate working.
- Invite a colleague from the team page. They get the email and the link works.
- Everyone downloads the extension again **from `https://app.waffled.in`** (connections,
  download extension), removes the old one in `chrome://extensions` and loads the new one.
  An extension only talks to the site it was downloaded from.

## Step 10: forward the other domains

For `waffled.in`, `waffledhq.com`, `trywaffled.com` and `waffled.wtf`, add two A records
pointing at the static IP: host `@` and host `www`. Replace conflicting parking/URL redirect
records for these hosts, preserve mail and verification records, and remove stale AAAA
records only if the server does not serve IPv6. Also set the `app` A record on `waffled.in`.

The redirect block is already included in `deploy/Caddyfile`:

```
waffled.in, www.waffled.in, waffledhq.com, www.waffledhq.com, trywaffled.com, www.trywaffled.com, waffled.wtf, www.waffled.wtf {
    redir https://{$PLANB_DOMAIN}{uri} permanent
}
```

When `usewaffled.com` and `waffled.si` really exist, add them (and their `www`) to that line
in the repo, commit, and deploy. If any name changed, after all names resolve to the server:

```sh
git pull
$C restart proxy
```

Only add a domain once its DNS points at the server. Caddy requests a certificate for every
name in the file, and a name that does not resolve to this server just fails and retries.
Then check everything in one go from your laptop, in the `audit-machine` folder:

```powershell
.venv-win\Scripts\python.exe scripts\check_hosted.py https://app.waffled.in --redirect waffled.in --redirect waffledhq.com --redirect trywaffled.com --redirect waffled.wtf
```

It checks health, readiness, HTTPS, the security headers, that the API docs are hidden,
the sign-in page, the extension download, and that every root and `www` name forwards to
the app with the path and query kept. It prints one line per check and ends `all checks
passed`, or names what failed. It sends nothing but ordinary page requests.

## Day to day

**Deploying a new version** (always from `main`, after the tests pass):

```sh
cd ~/waffled
git pull
C="docker compose --env-file .env.production -f compose.production.yml"
$C build
$C run --rm app python scripts/setup_supabase.py   # applies any new migration; safe to re-run
$C up -d
```

Then check `/readyz`. Migrations need the service-role key: add it back to `.env.production`
for the setup command and remove it again afterwards.

**Never** run `docker compose down -v`. The `-v` deletes the volumes: the raw capture
archive and Caddy's certificates.

**Logs:** `$C logs --tail 200 app` (the app) and `$C logs --tail 200 proxy` (HTTPS, certificates).

**Backups:**
- The server's files are covered by the Lightsail automatic snapshots from step 4.
- The database is Supabase. The free plan's backups are limited, so move the production
  project to a paid plan before real customer data arrives.

## If something goes wrong

| What you see | Fix |
|---|---|
| The browser says the certificate is invalid, or the site does not load | `nslookup app.waffled.in` must show the static IP, and ports 80 and 443 must be open in the Lightsail firewall. Then `$C restart proxy` and read `$C logs proxy`. |
| `$C up -d` says the app is unhealthy | `$C logs app`. A missing setting is named (never its value). Fix `.env.production`, then `$C up -d`. |
| `DATABASE_URL must use the approved Mumbai region` | Use the Session pooler host `aws-0-ap-south-1.pooler.supabase.com`, not `db.<ref>.supabase.co`. |
| `/readyz` says unavailable | Run the `setup_supabase.py` and `configure_pilot.py` commands again. Free Supabase projects also pause after a week idle. |
| Sign-in bounces back to the login page | `PLANB_BASE_URL` must be exactly `https://app.waffled.in`, and step 7 must be done. |
| No confirmation email | Resend shows every send attempt under Emails. Unverified DNS records are the usual cause. Check spam. |
| The build stops partway with no clear error | Out of memory: use the 2 GB plan. |
| The extension says it cannot reach waffled | It was downloaded from another address. Download it again from `https://app.waffled.in`. |

## Afterwards

- The Render demo (`planb-6je2.onrender.com`) can be deleted in the Render dashboard, or
  kept for internal testing. It still runs on the development database in Singapore, so it
  is never for customer data.
- `usewaffled.com` and `waffled.si`: once their registries know them, they join step 10.
