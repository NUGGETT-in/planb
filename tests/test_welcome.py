"""the first-run checklist: steps tick from real workspace data, never from a click."""
from contextlib import nullcontext

from fastapi.testclient import TestClient

from app.welcome import setup_steps

FRESH = {"has_brief": False, "has_run": False, "custom_checks": 0, "teammates": 0,
         "invites": 0, "has_demo": False, "is_admin": True}


def _states(setup):
    return {s["key"]: s["done"] for s in setup["steps"]}


def test_a_fresh_workspace_has_only_the_workspace_step_done():
    setup = setup_steps(FRESH)
    assert _states(setup) == {"workspace": True, "brief": False, "extension": False,
                              "check": False, "standards": False, "team": False}
    assert (setup["done"], setup["total"], setup["ready"]) == (1, 4, False)
    assert setup["current"] == "brief"


def test_the_extension_step_ticks_only_when_a_real_check_arrives():
    setup = setup_steps({**FRESH, "has_brief": True})
    assert setup["current"] == "extension" and not _states(setup)["extension"]
    setup = setup_steps({**FRESH, "has_brief": True, "has_run": True})
    assert _states(setup)["extension"] and _states(setup)["check"]


def test_optional_steps_do_not_block_ready():
    setup = setup_steps({**FRESH, "has_brief": True, "has_run": True})
    assert setup["ready"] and setup["percent"] == 100
    assert setup["current"] == "standards"


def test_a_pending_invite_counts_as_inviting_the_team():
    assert _states(setup_steps({**FRESH, "invites": 1}))["team"]
    assert _states(setup_steps({**FRESH, "teammates": 2}))["team"]


def test_a_member_is_not_asked_to_invite_anyone():
    assert "team" not in _states(setup_steps({**FRESH, "is_admin": False}))


def _signed_in(monkeypatch, facts):
    from app import auth, server, welcome
    monkeypatch.setattr(auth, "_verify", lambda token: auth.CurrentUser("u", "new@example.test"))
    monkeypatch.setattr(auth, "_memberships", lambda uid: {"org-1"})
    monkeypatch.setattr(server, "list_memberships",
                        lambda uid: [{"id": "org-1", "name": "acme", "role": "admin"}])
    monkeypatch.setattr(server, "scoped_connection", lambda uid: nullcontext(None))
    monkeypatch.setattr(welcome, "workspace_facts", lambda conn, org_id, is_admin: facts)
    client = TestClient(server.app)
    client.cookies.set("sb-access-token", "test")
    client.cookies.set("sb-active-org", "org-1")
    return client


def test_welcome_page_points_at_the_next_step(monkeypatch):
    response = _signed_in(monkeypatch, FRESH).get("/welcome")
    assert response.status_code == 200
    assert "1 of 4 steps done" in response.text
    assert '<a class="btn" href="/connections">connect a sheet' in response.text
    assert "!" not in response.text.split("<main>")[1].split("<script")[0].replace("<!", "")


def test_welcome_page_says_ready_once_the_required_steps_are_done(monkeypatch):
    response = _signed_in(monkeypatch, {**FRESH, "has_brief": True, "has_run": True}).get("/welcome")
    assert "you are all set." in response.text
    assert "4 of 4 steps done" in response.text


def test_welcome_needs_a_session():
    from app import server
    response = TestClient(server.app).get("/welcome", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_a_real_fresh_org_lands_on_one_of_four(client):
    response = client.get("/welcome")
    assert response.status_code == 200
    assert "1 of 4 steps done" in response.text
    assert "continue setup" in client.get("/").text
