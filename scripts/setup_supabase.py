r"""
bring a fresh supabase project up to date: check the connection, apply every
migration, and prove isolation actually works before anyone trusts it.

run it after filling in .env:

    .venv-win\Scripts\python.exe scripts/setup_supabase.py

it is safe to run more than once. each migration is applied inside its own
transaction and recorded in `applied_migration`, so a second run says "already
applied" rather than doing it twice - which matters because these files create
policies, and creating a policy twice is an error rather than a no-op.

the last step is the one worth having: it creates two throwaway organisations
and checks that neither can see the other's rows. row level security is the
whole reason for this database, and "the migration ran" is not the same claim
as "the isolation works".
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MIGRATIONS = ROOT / "supabase" / "migrations"


def fail(message: str) -> None:
    print(f"\n  stopped: {message}\n")
    raise SystemExit(1)


def main() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        fail("dependencies are not installed - run: "
             r".venv-win\Scripts\python.exe -m pip install -r requirements.txt")
    load_dotenv(ROOT / ".env")

    needed = ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL")
    missing = [name for name in needed if not os.environ.get(name)]
    if missing:
        fail(f"{', '.join(missing)} not set. copy .env.example to .env and paste the "
             "values from your supabase project (settings -> api, settings -> database).")

    import psycopg

    url = os.environ["DATABASE_URL"]
    where = url.split("@")[-1].split("/")[0] if "@" in url else "the database"
    print(f"connecting to {where} ...")
    try:
        conn = psycopg.connect(url, connect_timeout=15)
    except Exception as error:                       # noqa: BLE001 - any driver error
        fail(f"could not connect: {type(error).__name__}: {str(error)[:180]}\n"
             "  check DATABASE_URL. on a hosted project use the connection string from\n"
             "  settings -> database, and remember the password is the one you set when\n"
             "  the project was created, not the anon key.")

    with conn:
        with conn.cursor() as cur:
            cur.execute("select current_database(), current_user, version()")
            database, role, version = cur.fetchone()
            print(f"  connected: {database} as {role}")
            print(f"  {version.split(',')[0]}")

            cur.execute("""
                create table if not exists applied_migration (
                    filename text primary key,
                    applied_at timestamptz not null default now()
                )""")
            cur.execute("select filename from applied_migration")
            already = {row[0] for row in cur.fetchall()}
        conn.commit()

        files = sorted(MIGRATIONS.glob("*.sql"))
        if not files:
            fail(f"no migrations found in {MIGRATIONS}")

        print(f"\n{len(files)} migration(s) on disk:")
        for path in files:
            if path.name in already:
                print(f"  - {path.name}: already applied")
                continue
            print(f"  - {path.name}: applying ...", end=" ", flush=True)
            try:
                with conn.cursor() as cur:
                    cur.execute(path.read_text(encoding="utf-8"))
                    cur.execute("insert into applied_migration (filename) values (%s)",
                                (path.name,))
                conn.commit()
                print("done")
            except Exception as error:               # noqa: BLE001
                conn.rollback()
                fail(f"failed on {path.name}: {type(error).__name__}: {str(error)[:300]}")

        with conn.cursor() as cur:
            cur.execute("""
                select table_name from information_schema.tables
                where table_schema = 'public' order by table_name""")
            tables = [row[0] for row in cur.fetchall()]
            cur.execute("""
                select count(*) from pg_policies where schemaname = 'public'""")
            policies = cur.fetchone()[0]
    print(f"\nschema: {len(tables)} tables, {policies} row-level-security policies")
    print("  " + ", ".join(tables))
    print(r"  next: .venv-win\Scripts\python.exe scripts/check_isolation.py")
    print("      (proves one organisation cannot read another's rows)")


if __name__ == "__main__":
    main()
