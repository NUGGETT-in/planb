"""
invites that can reach a person, without becoming a way in for the wrong one.

the token is the key, for the address it was sent to and nobody else. until
19 oct 2026 any sign-in as an invited address joined the organisation, which
let a stranger who signed up as that address in without its inbox. these tests
hold that line, and the expiry line with it.
"""

import re
import uuid

import pytest

from tests.conftest import require_stack


def _token_for(conn, org_id, email, role="member", invited_by=None, expires_in="14 days"):
    row = conn.execute(
        """insert into org_invite (org_id, email, role, invited_by, expires_at)
           values (%s, %s, %s, %s, now() + %s::interval) returning token""",
        (org_id, email, role, invited_by, expires_in)).fetchone()
    return row["token"]


def test_an_invite_gets_an_unguessable_token_and_an_expiry(org):
    # scoped, not service: invite_to_organization checks is_org_admin, which
    # reads auth.uid() - a service connection has no identity to check.
    from app.db import scoped_connection

    with scoped_connection(org["user_id"]) as conn:
        row = conn.execute(
            "SELECT invite_to_organization(%s, %s, %s) AS id",
            (org["org_id"], "someone@example.test", "member")).fetchone()
        invite = conn.execute(
            "SELECT token, expires_at, created_at FROM org_invite WHERE id = %s",
            (row["id"],)).fetchone()

    # 24 random bytes, hex encoded. long enough that guessing is not a strategy.
    assert len(invite["token"]) == 48
    assert int(invite["token"], 16) >= 0          # it really is hex
    assert invite["expires_at"] > invite["created_at"]


def test_the_landing_lookup_returns_only_what_the_page_needs(org):
    from app.db import service_connection

    with service_connection() as conn:
        token = _token_for(conn, org["org_id"], "invitee@example.test", "admin",
                           invited_by=org["user_id"])
        found = conn.execute("SELECT * FROM invite_by_token(%s)", (token,)).fetchone()

    assert found["email"] == "invitee@example.test"
    assert found["role"] == "admin"
    assert found["expired"] is False and found["accepted"] is False
    # the org's id is never handed to an anonymous caller, only its name.
    assert "org_id" not in found and "id" not in found


def test_an_unknown_token_returns_nothing_rather_than_an_error(supabase_env):
    require_stack(supabase_env)
    from app.db import service_connection

    with service_connection() as conn:
        assert conn.execute("SELECT * FROM invite_by_token(%s)",
                            (uuid.uuid4().hex,)).fetchone() is None


def test_an_expired_invite_is_reported_expired_and_never_joins_anyone(org, supabase_env):
    """the whole point of the expiry: a link forwarded on months later is not
    still a way into someone's organisation."""
    require_stack(supabase_env)
    from app.db import service_connection

    email = f"stale-{uuid.uuid4().hex[:8]}@example.test"
    with service_connection() as conn:
        token = _token_for(conn, org["org_id"], email, invited_by=org["user_id"],
                           expires_in="-1 day")
        found = conn.execute("SELECT * FROM invite_by_token(%s)", (token,)).fetchone()
        assert found["expired"] is True

        # accept_pending_invites runs as the signing-in user; an expired row
        # must not be consumed by it. check the query it uses directly.
        pending = conn.execute(
            """select count(*) as n from org_invite
                where lower(email) = lower(%s) and accepted_at is null
                  and expires_at > now()""", (email,)).fetchone()
        assert pending["n"] == 0


def test_the_landing_page_is_public_and_says_which_address_to_use(client, org):
    """an invitee cannot be signed in yet, so the page must answer with no
    session at all."""
    from app.db import service_connection

    with service_connection() as conn:
        token = _token_for(conn, org["org_id"], "reader@example.test",
                           invited_by=org["user_id"])

    client.cookies.clear()
    response = client.get(f"/invite/{token}", follow_redirects=False)
    assert response.status_code == 200
    assert "reader@example.test" in response.text
    assert "sign in or create an account" in response.text


def test_signed_in_as_the_wrong_person_is_told_so_rather_than_quietly_joined(client, org):
    """the token is a pointer, not a key. a forwarded link opened by somebody
    else names who it was for and refuses to act."""
    from app.db import service_connection

    with service_connection() as conn:
        token = _token_for(conn, org["org_id"], "notme@example.test",
                           invited_by=org["user_id"])

    response = client.get(f"/invite/{token}", follow_redirects=False)
    assert response.status_code == 200
    assert "this invitation is for" in response.text
    assert "notme@example.test" in response.text
    assert org["email"] in response.text


def test_a_bad_link_says_so_without_revealing_whether_it_ever_existed(client):
    response = client.get(f"/invite/{uuid.uuid4().hex}", follow_redirects=False)
    assert response.status_code == 200
    assert "this link does not work" in response.text
    # no organisation name, no email, nothing to probe with.
    body = re.search(r"<body\b[^>]*>(.*?)</body>", response.text, flags=re.S)
    assert body is not None
    assert "@" not in body.group(1)


def test_mail_is_optional_and_says_so_rather_than_failing_silently(monkeypatch):
    """no smtp configured is the normal state of a laptop, not an error - but
    the admin must be told, or they will believe the person was notified."""
    from app import mailer

    for name in ("SMTP_HOST", "MAIL_FROM"):
        monkeypatch.delenv(name, raising=False)
    assert mailer.configured() is False

    result = mailer.send_invite("someone@example.test", "Acme", "member",
                                "http://localhost:8321/invite/abc")
    assert result["sent"] is False
    assert "no mail server configured" in result["detail"]


def test_a_broken_mail_server_is_reported_not_raised(monkeypatch):
    """a failed notification must not undo an invite that is already written."""
    from app import mailer

    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1")          # nothing listens on port 1
    monkeypatch.setenv("MAIL_FROM", "plan B <no-reply@example.test>")

    result = mailer.send_invite("someone@example.test", "Acme", "member",
                                "http://localhost:8321/invite/abc")
    assert result["sent"] is False
    assert "127.0.0.1" in result["detail"]


def test_the_invite_email_names_the_org_the_role_and_the_link(monkeypatch):
    from app.mailer import _body

    text, html = _body("Acme Retail", "admin", "https://planb.example/invite/xyz", "pavan@x.in")
    for body in (text, html):
        assert "waffled" in body
        assert "Acme Retail" in body
        assert "as an admin" in body
        assert "https://planb.example/invite/xyz" in body
        assert "pavan@x.in" in body
    # house style: lowercase copy, no exclamation marks.
    assert "!" not in text

    member_text, _ = _body("Acme Retail", "member", "https://x/i/1", "pavan@x.in")
    assert "as a member" in member_text


def test_the_email_escapes_an_org_name_that_contains_markup():
    from app.mailer import _body

    _, html = _body("<script>alert(1)</script>", "member", "https://x/i/1", "a@b.in")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_re_inviting_replaces_the_pending_invite_rather_than_stacking(org):
    """found live, 8 sep 2026: three pending invites to the same address, two
    of them stale, and acceptance picked one by arbitrary row order. the
    invitee got admin from a forty-minute-old invite instead of the member
    role the admin had just chosen. one pending invite per person, so there is
    nothing to pick between."""
    from app.db import scoped_connection

    email = f"repeat-{uuid.uuid4().hex[:8]}@example.test"
    with scoped_connection(org["user_id"]) as conn:
        first = conn.execute("SELECT invite_to_organization(%s, %s, %s) AS id",
                             (org["org_id"], email, "admin")).fetchone()["id"]
        second = conn.execute("SELECT invite_to_organization(%s, %s, %s) AS id",
                              (org["org_id"], email, "member")).fetchone()["id"]

        rows = conn.execute(
            """select role, token from org_invite
                where org_id = %s and lower(email) = lower(%s) and accepted_at is null""",
            (org["org_id"], email)).fetchall()

    assert first == second, "re-inviting must update the pending row, not insert another"
    assert len(rows) == 1
    # the newest decision is the one that stands.
    assert rows[0]["role"] == "member"


def test_a_link_already_shared_still_works_after_the_role_is_corrected(org):
    """an admin fixing a wrong role has often already sent the link. breaking
    it would be a worse surprise than the role changing under it."""
    from app.db import scoped_connection

    email = f"corrected-{uuid.uuid4().hex[:8]}@example.test"
    with scoped_connection(org["user_id"]) as conn:
        conn.execute("SELECT invite_to_organization(%s, %s, %s)",
                     (org["org_id"], email, "admin"))
        token = conn.execute(
            "select token from org_invite where org_id=%s and lower(email)=lower(%s)",
            (org["org_id"], email)).fetchone()["token"]

        conn.execute("SELECT invite_to_organization(%s, %s, %s)",
                     (org["org_id"], email, "member"))
        found = conn.execute("SELECT * FROM invite_by_token(%s)", (token,)).fetchone()

    assert found is not None, "the shared link must still resolve"
    assert found["role"] == "member", "and must show the corrected role"


def test_accepting_takes_one_named_invite_and_never_an_expired_one(org):
    """acceptance used to loop over every pending invite for an address (and
    once had no ORDER BY). now it takes exactly the invite whose link was
    opened, so there is nothing to order, and an expired one is never used."""
    from app.db import service_connection

    with service_connection() as conn:
        body = conn.execute(
            "select prosrc from pg_proc where proname = 'accept_invite'"
        ).fetchone()["prosrc"]

    assert "token = invite_token" in body, "acceptance is by the link's token"
    assert "expires_at > now()" in body, "and must never consume an expired invite"
    assert "email_confirmed_at" in body, "and only for a confirmed address"


def test_only_an_admin_can_invite(org, supabase_env):
    """the check that was working correctly all along, pinned so it stays that
    way: a member posting the invite call directly is refused by the database,
    not merely by a hidden form."""
    require_stack(supabase_env)
    import psycopg
    from app.db import scoped_connection, service_connection

    member_id = uuid.uuid4()
    with service_connection() as conn:
        conn.execute("""insert into auth.users (id, instance_id, email, aud, role,
                                                email_confirmed_at, created_at, updated_at)
                        values (%s, '00000000-0000-0000-0000-000000000000',
                                %s, 'authenticated', 'authenticated', now(), now(), now())""",
                     (member_id, f"plain-{member_id.hex[:8]}@example.test"))
        conn.execute("insert into org_member (org_id, user_id, role) values (%s, %s, 'member')",
                     (org["org_id"], member_id))

    try:
        with scoped_connection(str(member_id)) as conn:
            with pytest.raises(psycopg.errors.RaiseException, match="only an admin"):
                conn.execute("SELECT invite_to_organization(%s, %s, %s)",
                             (org["org_id"], "someone@example.test", "admin"))
    finally:
        with service_connection() as conn:
            conn.execute("delete from org_member where user_id = %s", (member_id,))
            conn.execute("delete from auth.users where id = %s", (member_id,))


# ---------------------------------------------------------------------------
# an invite is for someone who is not here yet; a role change is its own act.


def test_inviting_someone_already_in_the_team_is_refused(org):
    """it used to be accepted, and quietly rewrote the role they already had
    on their next sign-in - "let this person in" and "change what this person
    can do" riding one button, with only one of them named on it."""
    import psycopg
    from app.db import scoped_connection

    with scoped_connection(org["user_id"]) as conn:
        with pytest.raises(psycopg.errors.RaiseException) as raised:
            conn.execute("SELECT invite_to_organization(%s, %s, %s)",
                         (org["org_id"], org["email"], "member"))
    message = str(raised.value)
    assert "already an admin" in message
    # the refusal has to say what to do instead, or it is just a wall.
    assert "members list" in message


def test_the_member_list_names_everyone_in_your_own_org_and_no_others(org):
    from app.db import scoped_connection

    with scoped_connection(org["user_id"]) as conn:
        rows = conn.execute("SELECT * FROM org_members(%s)", (org["org_id"],)).fetchall()

    assert [row["email"] for row in rows] == [org["email"]]
    assert rows[0]["role"] == "admin"


def test_a_stranger_cannot_read_another_orgs_member_list(org, supabase_env):
    require_stack(supabase_env)
    import psycopg
    from app.db import scoped_connection, service_connection

    outsider = uuid.uuid4()
    with service_connection() as conn:
        conn.execute("""insert into auth.users (id, instance_id, email, aud, role,
                                                email_confirmed_at, created_at, updated_at)
                        values (%s, '00000000-0000-0000-0000-000000000000',
                                %s, 'authenticated', 'authenticated', now(), now(), now())""",
                     (outsider, f"outsider-{outsider.hex[:8]}@example.test"))
    try:
        with scoped_connection(str(outsider)) as conn:
            with pytest.raises(psycopg.errors.RaiseException, match="not a member"):
                conn.execute("SELECT * FROM org_members(%s)", (org["org_id"],))
    finally:
        with service_connection() as conn:
            conn.execute("delete from auth.users where id = %s", (outsider,))


def test_the_only_admin_cannot_demote_themselves(org):
    """an organisation with no admin can never invite, never change a role and
    never make itself an admin again. one click, locked forever - so it is
    refused by name rather than left as a trap."""
    import psycopg
    from app.db import scoped_connection

    with scoped_connection(org["user_id"]) as conn:
        with pytest.raises(psycopg.errors.RaiseException) as raised:
            conn.execute("SELECT set_member_role(%s, %s, %s)",
                         (org["org_id"], org["user_id"], "member"))
    assert "only admin" in str(raised.value)

    with scoped_connection(org["user_id"]) as conn:
        still = conn.execute("select role from org_member where org_id=%s and user_id=%s",
                             (org["org_id"], org["user_id"])).fetchone()
    assert still["role"] == "admin", "a refused demotion must change nothing"


def test_an_admin_can_be_demoted_once_another_admin_exists(org, supabase_env):
    require_stack(supabase_env)
    from app.db import scoped_connection, service_connection

    second = uuid.uuid4()
    with service_connection() as conn:
        conn.execute("""insert into auth.users (id, instance_id, email, aud, role,
                                                email_confirmed_at, created_at, updated_at)
                        values (%s, '00000000-0000-0000-0000-000000000000',
                                %s, 'authenticated', 'authenticated', now(), now(), now())""",
                     (second, f"second-{second.hex[:8]}@example.test"))
        conn.execute("insert into org_member (org_id, user_id, role) values (%s, %s, 'admin')",
                     (org["org_id"], second))
    try:
        with scoped_connection(org["user_id"]) as conn:
            conn.execute("SELECT set_member_role(%s, %s, %s)",
                         (org["org_id"], org["user_id"], "member"))
            role = conn.execute("select role from org_member where org_id=%s and user_id=%s",
                                (org["org_id"], org["user_id"])).fetchone()["role"]
        assert role == "member"
    finally:
        with service_connection() as conn:
            conn.execute("update org_member set role='admin' where org_id=%s and user_id=%s",
                         (org["org_id"], org["user_id"]))
            conn.execute("delete from org_member where user_id = %s", (second,))
            conn.execute("delete from auth.users where id = %s", (second,))


def test_a_member_cannot_change_anyone_s_role(org, supabase_env):
    require_stack(supabase_env)
    import psycopg
    from app.db import scoped_connection, service_connection

    plain = uuid.uuid4()
    with service_connection() as conn:
        conn.execute("""insert into auth.users (id, instance_id, email, aud, role,
                                                email_confirmed_at, created_at, updated_at)
                        values (%s, '00000000-0000-0000-0000-000000000000',
                                %s, 'authenticated', 'authenticated', now(), now(), now())""",
                     (plain, f"plain-{plain.hex[:8]}@example.test"))
        conn.execute("insert into org_member (org_id, user_id, role) values (%s, %s, 'member')",
                     (org["org_id"], plain))
    try:
        with scoped_connection(str(plain)) as conn:
            with pytest.raises(psycopg.errors.RaiseException, match="only an admin"):
                conn.execute("SELECT set_member_role(%s, %s, %s)",
                             (org["org_id"], plain, "admin"))
    finally:
        with service_connection() as conn:
            conn.execute("delete from org_member where user_id = %s", (plain,))
            conn.execute("delete from auth.users where id = %s", (plain,))


def test_a_role_is_only_ever_admin_or_member(org):
    import psycopg
    from app.db import scoped_connection

    with scoped_connection(org["user_id"]) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="admin or member"):
            conn.execute("SELECT set_member_role(%s, %s, %s)",
                         (org["org_id"], org["user_id"], "owner"))


def test_the_team_page_lists_members_and_offers_the_role_switch(client, org):
    """with a second person in the org there is a real role switch to offer -
    the single-admin case is covered separately, and shows a reason instead."""
    from app.db import service_connection

    other = uuid.uuid4()
    with service_connection() as conn:
        conn.execute("""insert into auth.users (id, instance_id, email, aud, role,
                                                email_confirmed_at, created_at, updated_at)
                        values (%s, '00000000-0000-0000-0000-000000000000',
                                %s, 'authenticated', 'authenticated', now(), now(), now())""",
                     (other, f"mate-{other.hex[:8]}@example.test"))
        conn.execute("insert into org_member (org_id, user_id, role) values (%s, %s, 'member')",
                     (org["org_id"], other))
    try:
        response = client.get("/team")
        assert response.status_code == 200
        assert org["email"] in response.text
        assert f"mate-{other.hex[:8]}@example.test" in response.text
        assert "/team/role" in response.text
        assert "make admin" in response.text      # the other one is a member
    finally:
        with service_connection() as conn:
            conn.execute("delete from org_member where user_id = %s", (other,))
            conn.execute("delete from auth.users where id = %s", (other,))


def test_the_page_says_only_admin_rather_than_offering_a_doomed_button(client, org):
    """the database refuses to leave an organisation with no admin. a button
    whose only outcome is that refusal is worse than a sentence saying why."""
    response = client.get("/team")
    assert "the only admin" in response.text
    assert "make member" not in response.text


# --- the link is the key -------------------------------------------------------

def _signed_up(email):
    """a real, confirmed account for `email`, the way auto-confirm makes one:
    no inbox needed. returns (user_id, access_token, refresh_token)."""
    import httpx
    from tests.conftest import SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
    password = uuid.uuid4().hex
    admin = {"apikey": SUPABASE_SERVICE_ROLE_KEY, "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"}
    made = httpx.post(f"{SUPABASE_URL}/auth/v1/admin/users", headers=admin,
                      json={"email": email, "password": password, "email_confirm": True}, timeout=15)
    made.raise_for_status()
    tokens = httpx.post(f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
                        headers={"apikey": SUPABASE_ANON_KEY},
                        json={"email": email, "password": password}, timeout=15).json()
    return made.json()["id"], tokens["access_token"], tokens["refresh_token"]


def _remove(user_id):
    import httpx
    from tests.conftest import SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
    from app.db import service_connection
    with service_connection() as conn:
        conn.execute("delete from org_member where user_id = %s", (user_id,))
    httpx.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}", timeout=15,
                 headers={"apikey": SUPABASE_SERVICE_ROLE_KEY,
                          "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"})


def _member_of(user_id, org_id):
    from app.db import service_connection
    with service_connection() as conn:
        return conn.execute("select role from org_member where org_id=%s and user_id=%s",
                            (org_id, user_id)).fetchone()


def _invite(org, email, role):
    from app.db import scoped_connection
    with scoped_connection(org["user_id"]) as conn:
        conn.execute("SELECT invite_to_organization(%s, %s, %s)", (org["org_id"], email, role))
        return conn.execute("select token from org_invite where org_id=%s and lower(email)=lower(%s)",
                            (org["org_id"], email)).fetchone()["token"]


def _browser():
    from fastapi.testclient import TestClient
    from app import server
    return TestClient(server.app)


def test_signing_up_as_an_invited_address_without_the_link_joins_nothing(org):
    """the takeover proven on 7 oct 2026: an admin invites an address as admin; a
    stranger signs up with that address (auto-confirm means no inbox needed) and
    signs in. they used to land in the organisation as its admin."""
    from app.db import scoped_connection
    email = f"squatted-{uuid.uuid4().hex[:8]}@example.test"
    _invite(org, email, "admin")
    stranger, access, refresh = _signed_up(email)
    try:
        with _browser() as c:
            signed_in = c.post("/auth/session", json={"access_token": access, "refresh_token": refresh})
            assert signed_in.status_code == 200
        assert _member_of(stranger, org["org_id"]) is None, "an address alone must not be a way in"
        with scoped_connection(stranger) as conn:
            # what an older deployed app still calls on sign-in: it accepts nothing now
            assert conn.execute("SELECT count(*) AS n FROM accept_pending_invites()").fetchone()["n"] == 0
        assert _member_of(stranger, org["org_id"]) is None
        with scoped_connection(org["user_id"]) as conn:
            still = conn.execute("select accepted_at from org_invite where org_id=%s and lower(email)=lower(%s)",
                                 (org["org_id"], email)).fetchone()
        assert still["accepted_at"] is None, "the invite stays open for the real person"
    finally:
        _remove(stranger)


def test_opening_the_link_while_signed_in_as_that_address_joins(org):
    email = f"invited-{uuid.uuid4().hex[:8]}@example.test"
    token = _invite(org, email, "member")
    invitee, access, refresh = _signed_up(email)
    try:
        with _browser() as c:
            c.post("/auth/session", json={"access_token": access, "refresh_token": refresh})
            response = c.get(f"/invite/{token}", follow_redirects=False)
            assert response.status_code == 303 and response.headers["location"] == "/"
            assert response.cookies.get("sb-active-org") == org["org_id"], "they land in the inviting workspace"
        assert _member_of(invitee, org["org_id"])["role"] == "member"
        with _browser() as c:
            c.cookies.set("sb-access-token", access)
            c.cookies.set("sb-refresh-token", refresh)
            again = c.get(f"/invite/{token}", follow_redirects=False)
            assert again.status_code == 303, "a used link sends its owner straight in"
    finally:
        _remove(invitee)


def test_opening_the_link_first_then_signing_up_still_joins(org):
    """the usual order: the email arrives, the link opens, then they create the
    account. the link's token waits in a short-lived httponly cookie."""
    email = f"later-{uuid.uuid4().hex[:8]}@example.test"
    token = _invite(org, email, "admin")
    with _browser() as c:
        landing = c.get(f"/invite/{token}")
        assert landing.status_code == 200
        cookie = landing.headers.get("set-cookie", "")
        assert "planb-invite=" in cookie and "HttpOnly" in cookie, cookie
        invitee, access, refresh = _signed_up(email)
        try:
            session = c.post("/auth/session", json={"access_token": access, "refresh_token": refresh})
            assert session.status_code == 200
            assert "planb-invite" not in c.cookies, "the token is spent once, then forgotten"
            assert _member_of(invitee, org["org_id"])["role"] == "admin"
        finally:
            _remove(invitee)


def test_a_forwarded_link_does_not_let_the_wrong_address_in(org):
    from app.db import scoped_connection
    token = _invite(org, f"intended-{uuid.uuid4().hex[:8]}@example.test", "admin")
    other, access, refresh = _signed_up(f"forwarded-to-{uuid.uuid4().hex[:8]}@example.test")
    try:
        with _browser() as c:
            c.get(f"/invite/{token}")  # sets the cookie, as it would for anyone
            c.post("/auth/session", json={"access_token": access, "refresh_token": refresh})
            page = c.get(f"/invite/{token}", follow_redirects=False)
            assert page.status_code == 200 and "sign out and sign in with that address" in page.text
        assert _member_of(other, org["org_id"]) is None
        with scoped_connection(other) as conn:
            assert conn.execute("SELECT accept_invite(%s) AS o", (token,)).fetchone()["o"] is None
    finally:
        _remove(other)


def test_an_expired_or_made_up_link_joins_nobody(org):
    from app.db import scoped_connection, service_connection
    email = f"too-late-{uuid.uuid4().hex[:8]}@example.test"
    with service_connection() as conn:
        token = _token_for(conn, org["org_id"], email, invited_by=org["user_id"], expires_in="-1 day")
    invitee, _, _ = _signed_up(email)
    try:
        with scoped_connection(invitee) as conn:
            for attempt in (token, uuid.uuid4().hex, "x" * 500):
                assert conn.execute("SELECT accept_invite(%s) AS o", (attempt,)).fetchone()["o"] is None
        assert _member_of(invitee, org["org_id"]) is None
    finally:
        _remove(invitee)


def test_only_a_signed_in_person_can_ask_to_accept(org):
    """anonymous callers of the database api cannot try tokens at all."""
    from app.db import service_connection
    with service_connection() as conn:
        allowed = conn.execute(
            "select has_function_privilege('anon', 'accept_invite(text)', 'execute') as anon, "
            "has_function_privilege('authenticated', 'accept_invite(text)', 'execute') as auth").fetchone()
    assert allowed["anon"] is False and allowed["auth"] is True
