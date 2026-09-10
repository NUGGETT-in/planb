# standing up a hosted waffled

Ten minutes, once. After this the whole team runs against the same database and
nobody needs Docker.

## 1. Create the project (yours to do — it needs your account)

At [supabase.com](https://supabase.com) → **New project**.

- **Region: Mumbai (ap-south-1).** The build plan locks hosting to India, and
  this is the only choice that satisfies it.
- Set a database password and keep it — you will need it in step 2, and Supabase
  will not show it again.
- The free tier is enough to start. It pauses a project after a week of no
  traffic; a paid tier or any weekly use avoids that.

## 2. Fill in `.env`

Copy `.env.example` to `.env` (it is gitignored, and must never be committed),
then paste four values from the dashboard:

| Variable | Where it comes from |
|---|---|
| `SUPABASE_URL` | Settings → API → Project URL |
| `SUPABASE_ANON_KEY` | Settings → API → `anon` `public` |
| `SUPABASE_SERVICE_ROLE_KEY` | Settings → API → `service_role` — **backend only**, never the browser or the extension |
| `DATABASE_URL` | Settings → Database → Connection string (URI), with your step-1 password |

## 3. Create the schema

```powershell
.venv-win\Scripts\python.exe scripts/setup_supabase.py
```

Applies every migration in order, records what it applied, and is safe to run
again — a second run says "already applied" rather than trying to create the
same policies twice. It prints the tables and the policy count when it is done.

## 4. Prove the isolation actually works

```powershell
.venv-win\Scripts\python.exe scripts/check_isolation.py
```

Creates two throwaway organisations, writes a check run as each, and verifies
that neither can read the other's rows — then deletes what it made. "The
migration ran" is a different claim from "isolation works", and only one of them
is worth repeating to a customer. Run it again whenever the schema or the
policies change.

## 5. Run it

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --port 8321
```

Open <http://127.0.0.1:8321>. The first account you create becomes an
organisation; everyone invited after that joins it.

## 6. The full test suite

With `.env` filled in, the database tests stop skipping:

```powershell
.venv-win\Scripts\python.exe -m pytest -q
```

Without it, the ~195 tests that never touch postgres still run — see
`documentation/06-operations.md`.

## Notes worth keeping

- **The service role key bypasses row level security entirely.** It belongs in
  `.env` on the backend and nowhere else: not in the extension, not in a
  browser, not in git. A leak means every organisation's captures and briefs are
  readable.
- **The anon key is safe in a browser.** RLS is what gates data for a caller
  using it, not the key's secrecy.
- **Deploying later** means the same four variables in the host's secret
  manager, and the extension's server URL (in its settings panel) pointed at the
  deployed address — no rebuild.
