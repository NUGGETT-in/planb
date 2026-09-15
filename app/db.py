"""
postgres connection: the seam store.py's docstring named finally gets used.

one pool for the process, but every query runs inside a transaction that has
first `SET LOCAL role authenticated` and set the caller's identity into
`request.jwt.claims` - the same two things PostgREST does before running a
query on a user's behalf. that is what makes `auth.uid()` resolve correctly
inside row level security policies, so RLS is enforced for every read and
write here, not just trusted to app code that remembered an org_id filter.

the pool's own login role does not need to be low-privilege for this to hold:
`SET LOCAL role` downgrades the *current* role for the rest of the
transaction regardless of what the connection logged in as, which is exactly
how a superuser connection string (the local stack's default) still gets
real RLS enforcement here.

a second helper, `service_connection`, skips both of those and runs as
whatever the pool's login role already is. it exists for the small number of
things an org member's own token cannot do (accepting invites before
membership exists, admin scripts) - it must never be reachable from a route
that only checked "is this a valid user", only ones that separately checked
the action is allowed.
"""

import json
import os
from contextlib import contextmanager

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.residency import check_configured_database

load_dotenv()  # must run before DATABASE_URL is read below - .env is never committed (see .gitignore)

DATABASE_URL = os.environ.get("DATABASE_URL", "")

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not DATABASE_URL:
            raise RuntimeError("DATABASE_URL is not set - copy .env.example to .env")
        # where the database physically is, before a single row moves. this is
        # the one choke point every process shares - server, scripts, tests -
        # so the ap-south-1 lock in 06-technical-annex.md is checked here
        # rather than trusted to whoever ran the setup wizard.
        check_configured_database(DATABASE_URL)
        # dict_row so every store.py query reads back as {column: value}, the
        # same shape sqlite3.Row gave it before.
        # Hosted pools can close idle sockets. Validate on checkout before any
        # request work starts; never replay a transaction after a lost connection.
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, open=True,
                               check=ConnectionPool.check_connection,
                               kwargs={"row_factory": dict_row})
    return _pool


@contextmanager
def scoped_connection(user_id: str):
    """a connection whose queries run as `user_id` would, RLS and all.

    used for every request that has already been authenticated: pass the
    verified user id (never anything from an unverified header) and every
    query on this connection is subject to the same row level security a
    direct PostgREST call from that user would get.
    """
    with _get_pool().connection() as conn:
        with conn.transaction():
            conn.execute("SET LOCAL role authenticated")
            claims = json.dumps({"sub": user_id, "role": "authenticated"})
            conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (claims,))
            yield conn


@contextmanager
def service_connection():
    """an unrestricted connection. see the module docstring before reaching
    for this - almost everything should use scoped_connection instead."""
    with _get_pool().connection() as conn:
        yield conn
