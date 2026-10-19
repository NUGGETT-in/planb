"""
signing in with google, and the properties that make it safe to.

the shape worth protecting: this backend has never seen a credential, and
adding google must not change that. the tokens arrive in a url fragment, which
a browser does not transmit, so the callback route cannot see them even in
principle - it renders a page that reads them client-side and posts them to
the same /auth/session door password sign-in already uses.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(*parts: str) -> str:
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_database_checkout_replaces_a_dead_idle_connection(monkeypatch, supabase_env):
    from tests.conftest import require_stack
    from app import db
    require_stack(supabase_env)
    monkeypatch.setattr(db, "_pool", None)
    pool = db._get_pool()
    try:
        with pool.connection() as connection:
            connection.execute("SELECT 1")
        # Lose the transport while idle, before the next request starts.
        connection.pgconn.finish()
        with pool.connection() as replacement:
            assert replacement is not connection
            assert replacement.execute("SELECT 1 AS value").fetchone()["value"] == 1
    finally:
        pool.close()


def test_the_callback_route_renders_without_a_session(client):
    """someone arriving from google is by definition not signed in yet. the
    callback must answer them, not bounce them to /login."""
    client.cookies.clear()
    response = client.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 200
    assert "signing you in" in response.text


def test_the_callback_route_never_reads_a_token_server_side():
    """the fragment is the whole security property. if this route ever starts
    reading query parameters for tokens, the tokens are in the access log."""
    server = _read("app", "server.py")
    body = server.split('@app.get("/auth/callback")')[1].split("@app.post")[0]
    for leak in ("access_token", "refresh_token", "request.query_params", "request.url"):
        assert leak not in body, f"the callback route must not touch {leak}"


def test_the_login_page_offers_google_and_keeps_password_sign_in():
    login = _read("templates", "login.html")
    assert "continue with google" in login
    assert "provider=google" in login
    # Both website login methods remain supported; the extension now reuses either session.
    assert "grant_type=password" in login


def test_the_authorize_url_is_built_from_the_projects_own_supabase_url():
    """never a host from the page's own location or anything a visitor can
    influence - the same instinct as brief_drive constructing its own url."""
    login = _read("templates", "login.html")
    authorize = re.search(r"\$\{SUPABASE_URL\}/auth/v1/authorize", login)
    assert authorize, "the authorize url must be built from SUPABASE_URL"
    assert "redirect_to=${encodeURIComponent(back)}" in login, "the return url must be encoded"


def test_the_return_url_is_this_apps_own_origin():
    """so a deployment behind any domain returns to itself, and a pasted or
    injected redirect_to cannot send a session somewhere else."""
    login = _read("templates", "login.html")
    assert "${window.location.origin}/auth/callback" in login


def test_the_callback_page_clears_the_tokens_out_of_the_address_bar():
    page = _read("templates", "auth_callback.html")
    assert "history.replaceState" in page


def test_the_callback_page_reports_what_google_actually_said():
    """never silently pass, and never flatten a real reason into 'something
    went wrong' - the same rule the check engine lives by."""
    page = _read("templates", "auth_callback.html")
    assert "error_description" in page
    assert 'fragment.get("error")' in page


def test_the_callback_page_posts_to_the_existing_session_door():
    """one place turns tokens into a cookie session, for both sign-in paths.
    two would eventually disagree about cookie flags or invite acceptance."""
    page = _read("templates", "auth_callback.html")
    assert '"/auth/session"' in page
    assert "access_token, refresh_token" in page


def test_a_google_sign_in_still_accepts_the_invite_it_was_started_from(client, org):
    """someone who opened an invite link and then chose google lands in the org
    that invited them rather than a new empty one: /auth/session accepts the
    link's token the invite page left in a cookie. it no longer accepts by
    address alone (see test_invites)."""
    server = _read("app", "server.py")
    session_route = server.split('@app.post("/auth/session")')[1].split("@app.post")[0]
    assert "INVITE_COOKIE" in session_route and "_accept_invite" in session_route
    assert "accept_pending_invites" not in session_route


def test_the_callback_page_never_builds_its_error_with_innerhtml():
    """the error text comes out of the url fragment, so anybody can put
    anything in it. built with innerHTML - as this page was when it shipped -
    a crafted sign-in link runs script on our own origin, which on a deployed
    instance is a session-theft vector. text nodes only.
    """
    page = _read("templates", "auth_callback.html")
    # the assignment, not the word: the comment above the fix names it.
    assert not re.search(r"innerHTML\s*=", page)
    assert "errorBox.textContent" in page
    assert "createElement" in page
