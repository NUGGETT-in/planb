"""
remove the test accounts earlier suite runs left in the shared database.

until 30 sep 2026 the test fixture never cleaned up after itself, and every
run left a user and an organisation behind in the configured supabase project.
the fixture cleans up now; this removes what had already piled up.

what it deletes, and nothing else:
- users whose email ends in @example.test (the fixture's reserved domain,
  which cannot be a real person's address), EXCEPT the demo-studio login in
  data/v1-demo-login.json, which is also @example.test and is kept.
- organisations every one of whose members is such a user, except the
  demo-studio organisation. an organisation with even one real member stays.

dry run by default: it prints what it would delete and changes nothing. pass
--yes to delete. deleting an organisation cascades to its captures, runs,
briefs, checks and invites; that is the point, and it cannot be undone.

    .venv-win\\Scripts\\python.exe scripts/purge_test_accounts.py
    .venv-win\\Scripts\\python.exe scripts/purge_test_accounts.py --yes
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEST_DOMAIN = "@example.test"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--yes", action="store_true", help="actually delete (default: dry run)")
    args = parser.parse_args()

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from app.db import service_connection

    keep_users, keep_orgs = set(), set()
    demo = ROOT / "data" / "v1-demo-login.json"
    if demo.exists():
        login = json.loads(demo.read_text(encoding="utf-8"))
        keep_users.add(str(login.get("user_id", "")))
        keep_orgs.add(str(login.get("org_id", "")))

    with service_connection() as conn:
        users = [str(r["id"]) for r in conn.execute(
            "SELECT id FROM auth.users WHERE lower(email) LIKE %s", ("%" + TEST_DOMAIN,)).fetchall()
            if str(r["id"]) not in keep_users]
        orgs = [str(r["id"]) for r in conn.execute(
            """SELECT o.id FROM organization o
                WHERE EXISTS (SELECT 1 FROM org_member m WHERE m.org_id = o.id)
                  AND NOT EXISTS (SELECT 1 FROM org_member m JOIN auth.users u ON u.id = m.user_id
                                   WHERE m.org_id = o.id AND lower(u.email) NOT LIKE %s)""",
            ("%" + TEST_DOMAIN,)).fetchall() if str(r["id"]) not in keep_orgs]
        total_orgs = conn.execute("SELECT count(*) AS n FROM organization").fetchone()["n"]
        total_users = conn.execute("SELECT count(*) AS n FROM auth.users").fetchone()["n"]
        real = [r["email"] for r in conn.execute(
            "SELECT email FROM auth.users WHERE lower(email) NOT LIKE %s ORDER BY email",
            ("%" + TEST_DOMAIN,)).fetchall()]

    print(f"database has {total_orgs} organisations and {total_users} users.")
    print(f"would delete {len(orgs)} test organisations and {len(users)} test users.")
    print(f"keeps {total_orgs - len(orgs)} organisations and {total_users - len(users)} users, "
          f"including the demo studio and these real accounts: {', '.join(real)}")

    if not args.yes:
        print("dry run: nothing deleted. pass --yes to delete.")
        return

    with service_connection() as conn:
        for start in range(0, len(orgs), 500):
            conn.execute("DELETE FROM organization WHERE id = ANY(%s::uuid[])", (orgs[start:start + 500],))
        for start in range(0, len(users), 500):
            conn.execute("DELETE FROM auth.users WHERE id = ANY(%s::uuid[])", (users[start:start + 500],))
        left_orgs = conn.execute("SELECT count(*) AS n FROM organization").fetchone()["n"]
        left_users = conn.execute("SELECT count(*) AS n FROM auth.users").fetchone()["n"]
    print(f"deleted. {left_orgs} organisations and {left_users} users remain.")


if __name__ == "__main__":
    main()
