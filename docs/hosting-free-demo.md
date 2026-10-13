# A free public demo site (before you buy a domain)

waffled runs on Render's free plan at an address like
`https://waffled-demo.onrender.com`, backed by its **own** Supabase project in
Mumbai. About 30 minutes, most of it waiting for things to provision. No domain,
no server, no cost.

## What this is, and what it is not

**It is** a public site you can send to a colleague or open on a demo call, running
the same Docker image and the same startup checks as the real deployment.

**It is not** somewhere to put a customer's campaigns.

| Limit | What it means for you |
|---|---|
| **Singapore, not Mumbai** | Render's free plan has no Mumbai region. The database stays in Mumbai; the app's processing happens in Singapore. Fine for the demo studio's synthetic data and our own accounts. The India-only lock in `06-technical-annex.md` applies the moment a customer's real data is involved. |
| **Sleeps after 15 minutes idle** | The first visit after a quiet spell takes about a minute. Open the site two minutes before a call, or use the keep-warm step at the end. |
| **Wiped disk on every deploy** | Nothing important is on it. Every verdict, brief and check lives in the database. Only the raw-capture archive is lost. |
| **No outbound email ports** | The app cannot send its own invite emails. The team page shows an invite link to copy and send yourself; it works the same. |
| **Supabase's built-in email is rate-limited** | Only a few signup or reset emails per hour. Plan for it; there is a workaround in the troubleshooting table. |

## Why it needs its own database

In production mode the app refuses to start unless an **invite-only gate** is switched
on in the database. That gate stops anyone but approved people from creating a
workspace, which is what you want on a public URL. It would also stop this
repo's tests from creating their throwaway users. So the demo cannot share the
development project. `scripts/run_with_env.py` refuses to run the demo setup
against the development database for exactly this reason.

## Step 1: a second Supabase project (you, ~10 min)

Supabase dashboard -> **New project**:

- name: `waffled-demo`
- **region: South Asia (Mumbai), `ap-south-1`**. The app refuses to start on any other.
- database password: generate a fresh one and save it in your password manager.

The free plan allows two active projects. If it refuses, you already have two;
pause one you do not use.

## Step 2: fill in `.env.demo` (you, ~5 min)

`.env.demo` already exists in the `audit-machine` folder, git-ignored, with the
encryption key already generated. Open it and fill in the four blanks:

| Setting | Where in the dashboard |
|---|---|
| `SUPABASE_URL` | Settings -> API -> Project URL. **No** `/rest/v1` on the end. |
| `SUPABASE_ANON_KEY` | Settings -> API -> `anon` `public` |
| `SUPABASE_SERVICE_ROLE_KEY` | Settings -> API -> `service_role`. **This file only.** It bypasses row level security and is never pasted into Render. |
| `DATABASE_URL` | Settings -> Database -> Connection string -> URI, with the selector on **Session pooler** (port 5432, host `aws-0-ap-south-1.pooler.supabase.com`). Replace `[YOUR-PASSWORD]`, and write `#` `[` `]` in it as `%23` `%5B` `%5D`. |

Never paste these into a chat. Type them into the file.

## Step 3: build the database (~3 min)

From `audit-machine`, in PowerShell. Each command prints only what it did, never a value.

```powershell
.venv-win\Scripts\python.exe scripts\run_with_env.py .env.demo scripts\setup_supabase.py
.venv-win\Scripts\python.exe scripts\run_with_env.py .env.demo scripts\configure_pilot.py --creator-email pavan@nuggett.in
.venv-win\Scripts\python.exe scripts\run_with_env.py .env.demo scripts\preflight.py --online
```

- The first applies the schema (safe to re-run).
- The second switches on the invite-only gate. Repeat `--creator-email` for anyone
  else who should be able to create a workspace. Everyone else joins by invite.
- The third should end `configuration checks passed`. One line is expected and fine:
  *"Google provider is disabled"*. Google sign-in is optional for the demo (see the end).

Or just tell me "demo project is ready" and I will run all three.

## Step 4: deploy on Render (you, ~10 min)

1. Sign up at render.com (GitHub sign-in is easiest). If it asks for a card, that is
   Render's own verification. The free plan does not charge.
2. **New -> Blueprint**, connect the GitHub repo `NUGGETT-in/planb` (it is private:
   Render will ask you to authorise its GitHub app for the organisation).
3. Render reads `render.yaml` and asks for five values. Copy them from `.env.demo`:

   | Render asks for | Take it from `.env.demo` |
   |---|---|
   | `PLANB_BASE_URL` | `https://waffled-demo.onrender.com`, **or whatever address Render assigns if that name is taken** |
   | `SUPABASE_URL` | the same |
   | `SUPABASE_ANON_KEY` | the same |
   | `DATABASE_URL` | the same |
   | `PLANB_TOKEN_KEY` | the same |

   **Do not** give it `SUPABASE_SERVICE_ROLE_KEY` or `PLANB_STORAGE_DIR`.
4. Click **Apply**. The first build takes a few minutes.
5. If Render assigned a different address than `waffled-demo`, edit `PLANB_BASE_URL`
   under **Environment** to match it exactly, then **Manual Deploy**. The address in
   `PLANB_BASE_URL` must be the one you browse to, or sign-in loops.

## Step 5: tell Supabase the site's address (you, ~2 min)

Demo project -> Authentication -> **URL Configuration**:

- **Site URL:** `https://<your-service>.onrender.com`
- **Redirect URLs**, add all three: `https://<your-service>.onrender.com/auth/callback`,
  `https://<your-service>.onrender.com/auth/callback?**` and
  `https://<your-service>.onrender.com/auth/recovery`

Without this, signup confirmation and password reset emails send people to the wrong place.

## Step 6: check it worked

Open `https://<your-service>.onrender.com/readyz`. It should say `{"status":"ready"}`.
(`/healthz` only says the process is up. `/readyz` also proves the database, the
schema, the storage and the invite-only gate.)

Then open the site, **create an account with an email you listed in Step 3**, and
you land in workspace setup. Anyone else gets *"ask your pilot workspace admin for
an invitation"*, which is the gate working.

## Step 7: the extension for this site

The extension is packaged for whichever address serves it, so download it **from the
demo site**, not from your laptop:

1. Sign in on the demo site in Chrome.
2. **connections -> download extension**, extract the zip.
3. `chrome://extensions` -> Developer mode -> Load unpacked.
4. Keep only **one** waffled extension enabled. This one will not connect to `127.0.0.1`.

## Step 8: keep it awake for a demo (optional, 2 min)

A free monitor pinging the site every 5 minutes stops it sleeping, and Render's 750
free hours a month cover one service all month. On uptimerobot.com, add an HTTP
monitor for `https://<your-service>.onrender.com/healthz` at 5-minute intervals. Older builds answered only
GET there, so a HEAD probe showed "down" while the site was fine; if the monitor reports a 405, switch its
request method to GET (or deploy the latest build, where both work).

## Day to day

- **The site changes only when you press Deploy** (Render dashboard -> Manual Deploy).
  That is deliberate: `main` changes daily and a bad commit should not be able to take a
  scheduled demo down.
- **After pulling code that adds a database migration,** run Step 3's first command
  *before* deploying, or the site will report not ready.
- **Inviting someone:** team page -> invite -> copy the link and send it yourself.

## If something goes wrong

| What you see | Fix |
|---|---|
| Deploy fails and the log says *production configuration missing: ...* | It names the setting, never the value. Add it under Environment. |
| *PLANB_BASE_URL must be a public HTTPS origin...* | It needs `https://`, no path, no trailing text. |
| *DATABASE_URL must use the approved Mumbai region* | Use the **Session pooler** host `aws-0-ap-south-1.pooler.supabase.com`, not the direct `db.<ref>.supabase.co` one. |
| `/readyz` says unavailable | Run Step 3 (schema and gate), then check the database is awake: free Supabase projects pause after a week idle. |
| Sign-in bounces back to the login page | `PLANB_BASE_URL` does not exactly match the address in your browser. |
| Signup or reset email never arrives | Supabase's built-in email is limited to a few an hour. Check spam, wait, or add the person in Supabase -> Authentication -> Users -> Add user (tick auto-confirm). |
| The first page takes a minute | It was asleep. Use Step 8. |
| "Google setup is pending" on the login page | Expected. Google sign-in is optional; use email and password. |

## Optional: Google sign-in on the demo

Google needs the demo project's own callback added to the OAuth client: in Google
Cloud Console -> the existing OAuth client -> authorised redirect URIs, add
`https://<demo-project-ref>.supabase.co/auth/v1/callback`; then in the demo project
Authentication -> Providers -> Google, enter the same client id and secret. While the
Google app is in *Testing*, only listed test users can sign in.

## When you buy the domain

The domains are bought. The real deployment is now written up in
[`hosting-production.md`](hosting-production.md). What follows is only for pointing a domain at
this free demo.

Render's free plan supports custom domains with automatic HTTPS: add it under
Settings -> Custom Domains, update `PLANB_BASE_URL` and the three Supabase redirect
URLs, and download the extension again from the new address. For a Mumbai host, the
repo already has `compose.production.yml` and `deploy/Caddyfile`; see
`documentation/10-launch.md`.

## Taking it down

Render dashboard -> the service -> Settings -> Delete. The demo Supabase project is
separate: pause or delete it there. Nothing in the development project is touched.
