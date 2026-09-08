"""
invites that can reach a person, without becoming a way in for the wrong one.

the token is a pointer, not a key: it tells someone which organisation invited
them and which address to use, and acceptance still matches their *verified*
email. these tests hold that line, and the expiry line with it.
"""

import uuid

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
    assert "@" not in response.text.split("<body>")[-1]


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
