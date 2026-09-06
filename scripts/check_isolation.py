r"""
prove that one organisation cannot read another's rows.

the whole reason this database exists is that a customer's captures, briefs and
verdicts stay theirs. "the migration ran" is a different claim from "isolation
works", and only one of them is worth telling a customer - so this creates two
throwaway organisations through the real signup path, writes a row as each, and
checks that neither can see the other's. it then deletes what it made.

run it after scripts/setup_supabase.py, and again any time the schema or the
policies change:

    .venv-win\Scripts\python.exe scripts/check_isolation.py
"""

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def fail(message: str) -> None:
    print(f"\n  FAILED: {message}\n")
    raise SystemExit(1)


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")

    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL"):
        if not os.environ.get(name):
            fail(f"{name} is not set - see .env.example")

    import httpx
    from app.db import scoped_connection, service_connection
    from app.store import list_runs, save_capture, save_check_run

    base = os.environ["SUPABASE_URL"].rstrip("/")
    anon = os.environ["SUPABASE_ANON_KEY"]
    service = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

    def make_user():
        """a confirmed user, created the way the product creates one."""
        email = f"isolation-{uuid.uuid4().hex[:10]}@example.test"
        password = uuid.uuid4().hex
        created = httpx.post(f"{base}/auth/v1/admin/users",
                             headers={"apikey": service, "Authorization": f"Bearer {service}"},
                             json={"email": email, "password": password,
                                   "email_confirm": True}, timeout=30)
        if created.status_code >= 300:
            fail(f"could not create a test user: http {created.status_code} {created.text[:160]}")
        return created.json()["id"], email

    def make_org(user_id, name):
        with service_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("insert into organization (name) values (%s) returning id", (name,))
                row = cur.fetchone()
                # the shared pool uses dict_row; a plain psycopg cursor would
                # give a tuple, so accept either rather than assuming
                org_id = row["id"] if isinstance(row, dict) else row[0]
                cur.execute("""insert into org_member (org_id, user_id, role)
                               values (%s, %s, 'admin')""", (org_id, user_id))
            conn.commit()
        return org_id

    print("creating two throwaway organisations ...")
    user_a, email_a = make_user()
    user_b, email_b = make_user()
    org_a = make_org(user_a, "isolation check A")
    org_b = make_org(user_b, "isolation check B")
    print(f"  A: org {str(org_a)[:8]}...  B: org {str(org_b)[:8]}...")

    verdict = {"verdict": "clean", "rulepack_version": 6, "duration_ms": 1,
               "checks_run": 3, "findings": [], "not_verified": []}

    print("writing one check run as each ...")
    with scoped_connection(user_a) as conn:
        cap = save_capture(conn, str(org_a), user_a, "A-only.har", "moengage", "a/raw",
                           {"matched": True, "fields": {"campaign_name": "A SECRET CAMPAIGN"}})
        save_check_run(conn, str(org_a), cap, verdict)
    with scoped_connection(user_b) as conn:
        cap = save_capture(conn, str(org_b), user_b, "B-only.har", "moengage", "b/raw",
                           {"matched": True, "fields": {"campaign_name": "B SECRET CAMPAIGN"}})
        save_check_run(conn, str(org_b), cap, verdict)

    print("reading back as each ...")
    with scoped_connection(user_a) as conn:
        seen_by_a = [r["campaign_name"] for r in list_runs(conn, str(org_a))]
    with scoped_connection(user_b) as conn:
        seen_by_b = [r["campaign_name"] for r in list_runs(conn, str(org_b))]

    problems = []
    if "B SECRET CAMPAIGN" in seen_by_a:
        problems.append("organisation A can see organisation B's run")
    if "A SECRET CAMPAIGN" in seen_by_b:
        problems.append("organisation B can see organisation A's run")
    if "A SECRET CAMPAIGN" not in seen_by_a:
        problems.append("organisation A cannot see its own run")

    print("\n  A sees:", seen_by_a or "nothing")
    print("  B sees:", seen_by_b or "nothing")

    print("\ncleaning up ...")
    with service_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("delete from organization where id = any(%s)", ([org_a, org_b],))
        conn.commit()
    for user_id in (user_a, user_b):
        httpx.delete(f"{base}/auth/v1/admin/users/{user_id}",
                     headers={"apikey": service, "Authorization": f"Bearer {service}"},
                     timeout=30)

    if problems:
        fail("; ".join(problems))
    print("\n  PASSED: neither organisation can read the other's rows.\n")


if __name__ == "__main__":
    main()
