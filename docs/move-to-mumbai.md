# moving the database to mumbai (ap-south-1)

The hosted project we have been developing against, `vmtsefebmnxfelrbhevv`,
is in **ap-southeast-1 (singapore)**. Hosting is locked to **ap-south-1
(mumbai)** by `06-technical-annex.md`: india's data protection law, and a hard
requirement outright for payment-system-operator customers. Supabase cannot
move a project between regions, so the fix is a new project and one command.

Nothing is lost by waiting, and nothing is at risk today: the singapore
project holds only our own test data. What must not happen is a customer's
data going into it. `app/residency.py` now refuses to open a connection to a
non-india host unless `PLANB_ALLOW_NON_INDIA_DB` names a reason, so that
mistake cannot be made quietly.

Budget twenty minutes, most of it waiting for the project to provision.

## 1. create the project

Supabase dashboard, **New project**:

- organisation: the same one
- name: something that says it is the real one, `planb` rather than `planb-dev`
- **region: South Asia (Mumbai) `ap-south-1`** - this is the whole point, check it twice
- database password: generate a fresh one. Do not reuse the singapore
  project's password; it was printed into a terminal during setup and should
  be treated as burned either way.

Save the password into your password manager as you create it. Supabase shows
it once.

## 2. collect the four values

- **Settings -> API**: Project URL, `anon` key, `service_role` key.
- **Settings -> Database -> Connection string -> URI**, and then switch the
  selector to **Session pooler**, not Direct connection. The pooler host looks
  like `aws-0-ap-south-1.pooler.supabase.com:5432` with username
  `postgres.<project-ref>`.

Two reasons the pooler and not direct: the direct endpoint
(`db.<ref>.supabase.co`) is IPv6-only on the free tier and simply times out
from this machine, and its hostname does not name its region, so the residency
guard cannot confirm it and will refuse it. Avoid the *transaction* pooler on
port 6543 as well - our row level security uses `SET LOCAL` inside
transactions, which transaction pooling breaks.

If the password contains `#`, `[` or `]`, percent-encode it in the URL
(`%23`, `%5B`, `%5D`).

## 3. put them in .env

Replace the four values in `.env`, and **delete the
`PLANB_ALLOW_NON_INDIA_DB` line**. That line is the only thing keeping the
guard quiet; with it gone, a slip back to the old project stops the process
instead of accepting rows.

## 4. build the schema and prove the isolation

```
.venv-win\Scripts\python.exe scripts/setup_supabase.py
.venv-win\Scripts\python.exe scripts/check_isolation.py
```

The first applies both migrations inside transactions and records them, so it
is safe to re-run. It should print `connecting to
aws-0-ap-south-1.pooler.supabase.com (ap-south-1)` with no residency warning
above it, then `10 tables, 10 row-level-security policies`.

The second creates two throwaway orgs, writes a run as each, and proves
neither can see the other's rows. It must say PASSED before anyone's data goes
in.

## 5. run the suite against it

```
.venv-win\Scripts\python.exe -m pytest -q
```

About six minutes against a hosted database. Everything should pass.

## 6. afterwards

- Start the server (`start-waffled.bat`) and check the first line it prints says
  `waffled database: aws-0-ap-south-1.pooler.supabase.com (ap-south-1)`.
- Create your account again. The hosted database starts empty, so the first
  account created becomes the organisation, and briefs and campaign history
  have to be loaded again.
- Pause or delete the singapore project once nothing points at it, so it
  cannot be picked up again by accident.
