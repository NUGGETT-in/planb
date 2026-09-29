"""
shared fixtures: a real user, in a real org, against the local supabase stack.

tests are no longer sqlite-file-per-test; there is one shared local postgres
(`supabase start`), and isolation instead comes from every test getting its
own freshly created user and org. row level security means one test's org
can never see another's rows even if a query forgot a filter, which is
exactly the property the schema exists to guarantee - so letting tests share
a database is a feature here, not a compromise.

requires the local stack running (`npx supabase start`, or however the repo
wraps that) and the four SUPABASE_*/DATABASE_URL env vars set - see
.env.example. a suite run without that skips the database tests with a plain
explanation, and still runs everything that does not need postgres.
"""

import os
import sys
import uuid
from pathlib import Path

import httpx
import pytest
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")


@pytest.fixture(scope="session", autouse=True)
def supabase_env():
    """report whether the local stack is configured, rather than ending the run.

    it used to `pytest.exit` when the four variables were missing, which is the
    right instinct - a database test against no database is a wall of
    connection errors - but it took the whole session with it. about 150 of
    these tests never touch postgres: link classification, brief parsing and
    normalisation, the rulepack, the panel and badge, the docs drift guard.
    losing those on a machine without Docker means nobody can check their own
    work locally, which is a bigger cost than the confusion it was avoiding.

    so the gate moved down one level: this reports, and the fixtures that
    actually need a database skip with the same plain message. `-m "not
    needs_db"` is not required - the tests that need it say so themselves.
    """
    missing = [name for name, value in
              (("SUPABASE_URL", SUPABASE_URL), ("SUPABASE_ANON_KEY", SUPABASE_ANON_KEY),
               ("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY),
               ("DATABASE_URL", os.environ.get("DATABASE_URL", ""))) if not value]
    if missing:
        return f"these are unset: {', '.join(missing)}"
    # configured is not the same as running. .env is committed-by-example and
    # normally points at 127.0.0.1, so on a machine where Docker is simply not
    # up, all four variables are present and every database test used to fail
    # with a raw httpx.ConnectError - 65 of them, which reads like the app is
    # broken rather than like the stack is down. one probe, once per session,
    # turns that wall of red back into the plain skip this fixture promises.
    try:
        httpx.get(f"{SUPABASE_URL}/auth/v1/health",
                  headers={"apikey": SUPABASE_ANON_KEY}, timeout=5.0)
    except httpx.HTTPError as exc:
        return f"{SUPABASE_URL} is not answering ({type(exc).__name__})"
    return ""


SKIP_REASON = ("needs the local supabase stack: `npx supabase start` (Docker), then "
               "source .env - see .env.example. every test that does not touch the "
               "database still runs without it.")


def require_stack(unavailable):
    if unavailable:
        pytest.skip(f"{SKIP_REASON} ({unavailable})", allow_module_level=False)


@pytest.fixture()
def org(supabase_env):
    """a fresh confirmed user, signed in, owning a fresh org. returns a dict
    with user_id, email, access_token and org_id - everything a test needs to
    act as a real logged-in admin of a real organisation.

    every database test depends on this fixture, directly or through `client`,
    so this is the one place the stack has to be present - and the one place
    that skips when it is not.
    """
    require_stack(supabase_env)
    email = f"test-{uuid.uuid4().hex[:12]}@example.test"
    password = uuid.uuid4().hex

    created = httpx.post(
        f"{SUPABASE_URL}/auth/v1/admin/users",
        headers={"apikey": SUPABASE_SERVICE_ROLE_KEY,
                 "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"},
        json={"email": email, "password": password, "email_confirm": True},
        timeout=10.0,
    )
    created.raise_for_status()
    user_id = created.json()["id"]

    signed_in = httpx.post(
        f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
        headers={"apikey": SUPABASE_ANON_KEY},
        json={"email": email, "password": password},
        timeout=10.0,
    )
    signed_in.raise_for_status()
    tokens = signed_in.json()

    from app.db import scoped_connection
    with scoped_connection(user_id) as conn:
        row = conn.execute("SELECT create_organization(%s) AS id", (f"org-{uuid.uuid4().hex[:8]}",)).fetchone()
        org_id = str(row["id"])

    yield {
        "user_id": user_id, "email": email,
        "access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"],
        "org_id": org_id,
    }
    _remove_test_account(org_id, user_id)


def _remove_test_account(org_id: str, user_id: str) -> None:
    """delete what the fixture made, once the test is done with it.

    the suite runs against the configured supabase project - in practice the
    shared mumbai database that pilot data will live in - and until 30 sep
    2026 nothing here cleaned up. every run left a user and an organisation
    behind: 3,536 organisations by then, growing by about a thousand a week.
    isolation held throughout (rls means none of them could see each other),
    but a production database that is 99.9% test residue is not something to
    explain in a customer's security review.

    every organisation-owned table cascades from organization, so deleting the
    org removes its captures, runs, briefs, checks and invites; the user goes
    last, through the same admin api that made it. best effort: a cleanup
    failure must never turn a passing test red.
    """
    try:
        from app.db import service_connection
        with service_connection() as conn:
            conn.execute("DELETE FROM organization WHERE id = %s", (org_id,))
            conn.execute("DELETE FROM organization o WHERE NOT EXISTS "
                         "(SELECT 1 FROM org_member m WHERE m.org_id = o.id AND m.user_id <> %s) "
                         "AND EXISTS (SELECT 1 FROM org_member m WHERE m.org_id = o.id AND m.user_id = %s)",
                         (user_id, user_id))
    except Exception:  # noqa: BLE001 - cleanup is best effort by design
        pass
    try:
        httpx.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}",
                     headers={"apikey": SUPABASE_SERVICE_ROLE_KEY,
                              "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"},
                     timeout=10.0)
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture()
def auth_headers(org):
    return {"Authorization": f"Bearer {org['access_token']}", "X-Org-Id": org["org_id"]}


@pytest.fixture()
def client(org, tmp_path, monkeypatch):
    """a test client already signed in as `org`'s admin: cookies for the
    browser pages, and the same bearer token as a default header for the
    api/extension routes, so a test file needs no per-call changes beyond
    dropping the old sqlite DB_PATH monkeypatch."""
    from app import server
    from fastapi.testclient import TestClient

    monkeypatch.setattr(server, "RAW_DIR", tmp_path / "raw")
    with TestClient(server.app) as c:
        c.cookies.set("sb-access-token", org["access_token"])
        c.cookies.set("sb-refresh-token", org["refresh_token"])
        c.headers.update({"Authorization": f"Bearer {org['access_token']}",
                          "X-Org-Id": org["org_id"]})
        yield c
