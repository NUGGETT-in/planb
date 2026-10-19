"""
found by attacking the app from outside before the first hosted demo.

every case here was a real failure: a crash that anyone could trigger with one
request, a file missing from the container, a probe that read as "down" while
the service was well. none needed a login to find the first of them.
"""

import re
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from app import auth, server

ROOT = Path(__file__).resolve().parent.parent


# --- the container must contain what the app reads -----------------------------

def _docker_ignore(rules: list[str]):
    """Docker's .dockerignore semantics: patterns in order, the last one that
    matches decides, `!` re-includes, `**` crosses folders, `*` does not."""
    def pattern(p: str):
        out, i = "", 0
        while i < len(p):
            if p[i:i + 2] == "**":
                out += ".*"; i += 2
            elif p[i] == "*":
                out += "[^/]*"; i += 1
            elif p[i] == "?":
                out += "[^/]"; i += 1
            else:
                out += re.escape(p[i]); i += 1
        return re.compile("^" + out + "(/.*)?$")
    compiled = [(r.startswith("!"), pattern(r.lstrip("!"))) for r in rules]

    def included(path: str) -> bool:
        keep = True
        for negated, rx in compiled:
            if rx.match(path):
                keep = negated
        return keep
    return included


def _rules():
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.lstrip().startswith("#")]


def _copied_sources():
    """what the Dockerfile copies in: whole folders and single files."""
    sources = []
    for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^COPY\s+(\S+)\s+\S+\s*$", line.strip())
        if match:
            sources.append(match.group(1))
    return sources


def _runtime_files():
    files = []
    for source in _copied_sources():
        path = ROOT / source.rstrip("/")
        found = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
        files += [p.relative_to(ROOT).as_posix() for p in found if "__pycache__" not in p.parts]
    return files


def test_every_file_the_dockerfile_copies_survives_the_dockerignore():
    """templates/brand.css was left out of the build context: every page
    includes it, so a host that honours .dockerignore would have served a
    template error on every page. render happened not to, which hid it."""
    assert _copied_sources(), "the Dockerfile copies nothing? the parser is wrong"
    included = _docker_ignore(_rules())
    dropped = sorted(f for f in _runtime_files() if not included(f))
    assert not dropped, f"copied by the Dockerfile but excluded by .dockerignore: {dropped}"


def test_the_dockerignore_check_can_fail():
    without = [r for r in _rules() if r != "!templates/*.css"]
    included = _docker_ignore(without)
    assert not included("templates/brand.css")
    assert included("templates/base.html")


def test_the_stylesheet_the_templates_include_is_one_the_image_has():
    included = _docker_ignore(_rules())
    for template in (ROOT / "templates").glob("*.html"):
        for name in re.findall(r'\{%\s*include\s+"([^"]+)"', template.read_text(encoding="utf-8")):
            assert (ROOT / "templates" / name).is_file(), f"{template.name} includes missing {name}"
            assert included(f"templates/{name}"), f"{template.name} includes {name}, which the image would not have"


# --- a person's input must never be able to crash the server -------------------

def test_a_null_byte_in_a_search_is_refused_not_a_crash(client):
    for param in ("q", "channel", "verdict"):
        response = client.get("/history", params={param: "x\x00y"})
        assert response.status_code == 422, (param, response.status_code)
        assert "could not be stored" in response.text


def test_a_null_byte_in_a_rule_is_refused_not_a_crash(client):
    form = {"name": "a\x00b rule", "field": "body", "operator": "contains", "value": "x",
            "severity": "high", "effect": "block"}
    page = client.post("/checks/save", data=form, headers={"Accept": "text/html"})
    assert page.status_code == 422 and "<html" in page.text.lower()
    api = client.post("/api/custom-checks", json={"name": "a\x00b rule", "field": "body",
                                                   "operator": "contains", "value": "x"})
    assert api.status_code == 422 and "detail" in api.json()
    assert "a\x00b" not in client.get("/api/custom-checks").text


def test_a_refusal_never_echoes_the_hostile_input_or_internals(client):
    response = client.get("/history", params={"q": "x\x00y<script>alert(1)</script>"})
    assert "<script>alert" not in response.text and "psycopg" not in response.text.lower()


@pytest.mark.parametrize("token", ["a\r\nb", "tok\x00en", "😀😀😀", "‮evil", "has space", "a" * 5000, ""])
def test_a_malformed_token_is_a_401_and_never_reaches_the_sign_in_service(monkeypatch, token):
    """a line break in an Authorization header made the http client raise, which
    surfaced as a 500 from /auth/session. a malformed token is simply not valid."""
    def never(*a, **k):
        raise AssertionError("the sign-in service must not be called for a token that cannot be real")
    monkeypatch.setattr(auth.httpx, "get", never)
    assert auth._verify(token) is None
    with TestClient(server.app) as c:
        response = c.post("/auth/session", json={"access_token": token, "refresh_token": "x"})
        assert response.status_code in (401, 422), response.status_code


@pytest.mark.parametrize("token", [12345, ["a"], {"a": 1}, True, 1.5])
def test_tokens_that_are_not_even_strings_are_a_401_not_a_crash(monkeypatch, token):
    monkeypatch.setattr(auth.httpx, "get", lambda *a, **k: pytest.fail("must not reach the sign-in service"))
    with TestClient(server.app) as c:
        for body in ({"access_token": token, "refresh_token": "abc123"},
                     {"access_token": "abc.def.ghi", "refresh_token": token}):
            assert c.post("/auth/session", json=body).status_code == 401


def test_a_valid_login_whose_refresh_token_is_hostile_sets_no_cookie_and_does_not_crash(monkeypatch):
    """the cookie used to be built before the token was checked, so an emoji in
    the refresh token crashed the response even for a perfectly valid login."""
    monkeypatch.setattr(auth, "_verify", lambda token: auth.CurrentUser(user_id="u1", email="a@b.test"))
    with TestClient(server.app) as c:
        response = c.post("/auth/session", json={"access_token": "abc.def.ghi", "refresh_token": "😀"})
        assert response.status_code == 401 and "set-cookie" not in response.headers


def test_a_real_looking_token_still_goes_to_the_sign_in_service(monkeypatch):
    seen = []
    def fake(url, headers, timeout):
        seen.append(headers["Authorization"])
        return httpx.Response(200, json={"id": "u1", "email": "a@b.test"},
                              request=httpx.Request("GET", url))
    monkeypatch.setattr(auth.httpx, "get", fake)
    token = "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln-_bmF0dXJl"
    assert auth._verify(token).id == "u1" and seen == ["Bearer " + token]


# --- an outage is reported as an outage ----------------------------------------

def test_the_sign_in_service_being_down_is_a_503_not_a_crash_or_a_logout(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("secret internal detail: db.example.internal:5432")
    monkeypatch.setattr(auth.httpx, "get", down)
    monkeypatch.setattr(auth.httpx, "post", down)
    with TestClient(server.app) as c:
        api = c.get("/api/me", headers={"Authorization": "Bearer abc.def.ghi"})
        assert api.status_code == 503 and "secret internal" not in api.text
        c.cookies.set("sb-access-token", "abc.def.ghi")
        page = c.get("/checks", headers={"Accept": "text/html"}, follow_redirects=False)
        assert page.status_code == 503, "an outage must not look like being signed out (a 303 to /login)"
        assert "temporarily unavailable" in page.text and "secret internal" not in page.text


def test_a_refresh_that_cannot_reach_the_service_is_also_a_503(monkeypatch):
    def down(*a, **k):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(auth.httpx, "get", lambda *a, **k: httpx.Response(401, request=httpx.Request("GET", "http://x")))
    monkeypatch.setattr(auth.httpx, "post", down)
    with TestClient(server.app) as c:
        c.cookies.set("sb-access-token", "expired.access.token")
        c.cookies.set("sb-refresh-token", "refreshtoken123")
        assert c.get("/checks", follow_redirects=False).status_code == 503


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_an_auth_http_outage_keeps_the_browser_session(monkeypatch, status):
    monkeypatch.setattr(auth.httpx, "get", lambda *a, **k: httpx.Response(status))
    with TestClient(server.app) as c:
        c.cookies.set("sb-access-token", "existing.access.token")
        c.cookies.set("sb-refresh-token", "existingrefresh")
        response = c.get("/checks", follow_redirects=False)
        assert response.status_code == 503
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize("payload", [None, [], {}, {"id": ""}, {"id": 123}])
def test_a_malformed_auth_success_is_an_outage_not_a_crash(monkeypatch, payload):
    monkeypatch.setattr(auth.httpx, "get", lambda *a, **k: httpx.Response(200, json=payload))
    with TestClient(server.app) as c:
        response = c.get("/api/me", headers={"Authorization": "Bearer abc.def.ghi"})
        assert response.status_code == 503


@pytest.mark.parametrize("status,payload", [(503, None), (429, None), (200, {}), (200, {"access_token": "valid.token"})])
def test_an_unavailable_refresh_does_not_clear_cookies(monkeypatch, status, payload):
    monkeypatch.setattr(auth.httpx, "get", lambda *a, **k: httpx.Response(401))
    monkeypatch.setattr(auth.httpx, "post", lambda *a, **k: httpx.Response(status, json=payload))
    with TestClient(server.app) as c:
        c.cookies.set("sb-refresh-token", "existingrefresh")
        response = c.get("/checks", follow_redirects=False)
        assert response.status_code == 503
        assert "set-cookie" not in response.headers


# --- probes, docs, headers -----------------------------------------------------

def test_health_probes_answer_head_as_well_as_get():
    """uptime monitors probe with HEAD. a 405 reads as down."""
    with TestClient(server.app) as c:
        assert c.get("/healthz").status_code == 200
        assert c.head("/healthz").status_code == 200
        assert c.head("/readyz").status_code in (200, 503)


def test_the_interactive_api_docs_are_off_unless_asked_for(monkeypatch):
    with TestClient(server.app) as c:
        for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
            assert c.get(path).status_code in (404, 405), path
    monkeypatch.delenv("PLANB_API_DOCS", raising=False)
    assert server._docs_settings()["openapi_url"] is None
    monkeypatch.setenv("PLANB_API_DOCS", "1")
    assert server._docs_settings() == {}
    monkeypatch.setenv("PLANB_API_DOCS", "true")
    assert server._docs_settings()["docs_url"] is None, "only an explicit 1 turns them on"


def test_pages_cannot_be_framed_by_another_site():
    with TestClient(server.app) as c:
        response = c.get("/login")
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "geolocation=()" in response.headers["permissions-policy"]


def test_hsts_only_on_https_never_on_plain_http():
    """pinning a browser to https on a local http run would lock the developer out."""
    with TestClient(server.app) as c:
        assert "strict-transport-security" not in c.get("/login").headers
    with TestClient(server.app, base_url="https://testserver") as c:
        assert c.get("/login").headers["strict-transport-security"].startswith("max-age=")


def test_the_error_and_redirect_paths_carry_the_same_headers():
    with TestClient(server.app) as c:
        for response in (c.get("/checks", follow_redirects=False), c.get("/nope-404"), c.get("/api/me")):
            assert response.headers["x-frame-options"] == "DENY", response.status_code


# --- every form control can be named by assistive technology -------------------

class _Controls(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    """finds form controls and what names them: a label for=, a wrapping label,
    aria-label / aria-labelledby, or a title."""
    def __init__(self):
        super().__init__()
        self.controls, self.label_for, self._in_label = [], set(), 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "label":
            self._in_label += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        if tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit", "button", "image", "reset"):
            self.controls.append((tag, a, bool(self._in_label)))
    def handle_endtag(self, tag):
        if tag == "label" and self._in_label:
            self._in_label -= 1


@pytest.mark.parametrize("path", ["/briefs", "/team", "/report-import", "/checks", "/connections", "/history", "/demo"])
def test_every_form_control_has_a_name(client, path):
    """the platform, brief sheet, invite email, role and report file fields each
    sat next to a label that was not connected to them, so a screen reader read
    them as unnamed."""
    page = client.get(path)
    assert page.status_code == 200, path
    parser = _Controls()
    parser.feed(page.text)
    nameless = [f'{tag}[name={a.get("name")}]' for tag, a, wrapped in parser.controls
                if not (wrapped or a.get("aria-label") or a.get("aria-labelledby") or a.get("title")
                        or (a.get("id") and a["id"] in parser.label_for))]
    assert not nameless, f"{path} has form controls with no accessible name: {nameless}"


# --- request size ----------------------------------------------------------------

def test_an_oversized_body_is_refused_before_anything_reads_it():
    """every handler reads its whole body into memory and the free demo host has
    512 mb: a 60 mb json body measurably pinned another 120 mb. refusing on the
    declared length means the body is never read, so no login is needed to be safe."""
    from app import v1
    with TestClient(server.app) as c:
        too_big = b"x" * (v1.DEFAULT_BODY_LIMIT + 1)
        for path in ("/api/custom-checks", "/checks/draft", "/auth/session", "/team/invite", "/api/org/invite"):
            response = c.post(path, content=too_big, headers={"Content-Type": "application/json"})
            assert response.status_code == 413, (path, response.status_code)
            assert "larger than this address accepts" in response.text


def test_a_huge_declared_length_is_a_413_not_an_integer_conversion_error():
    with TestClient(server.app) as c:
        response = c.post("/auth/session", content=b"{}", headers={"Content-Length": "9" * 5000})
    assert response.status_code == 413


@pytest.mark.parametrize("declared", [None, "1"])
def test_streamed_and_under_declared_bodies_stop_at_the_route_limit(monkeypatch, declared):
    import asyncio
    from app import request_limits
    monkeypatch.setattr(request_limits, "DEFAULT_BODY_LIMIT", 32)
    consumed = []

    async def chunks():
        for part in (b'{"unused":"', b"x" * 32, b"must not be consumed", b'"}'):
            consumed.append(part)
            yield part

    async def run():
        headers = {"Content-Type": "application/json"}
        if declared:
            headers["Content-Length"] = declared
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver") as c:
            return await c.post("/auth/session", content=chunks(), headers=headers)

    response = asyncio.run(run())
    assert response.status_code == 413
    assert len(consumed) == 2, "stop reading as soon as bytes exceed the limit"
    assert response.headers["x-frame-options"] == "DENY"


def test_a_streamed_json_body_within_the_limit_still_reaches_the_handler(monkeypatch):
    import asyncio

    async def chunks():
        yield b'{"access_token":"invalid",'
        yield b'"refresh_token":"invalid"}'

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver") as c:
            return await c.post("/auth/session", content=chunks(), headers={"Content-Type": "application/json"})

    monkeypatch.setattr(auth, "_verify", lambda token: None)
    assert asyncio.run(run()).status_code == 401


def test_the_upload_routes_take_more_but_still_have_a_ceiling():
    from app import v1
    assert v1.BODY_LIMITS["/briefs"] == v1.BODY_LIMITS["/api/brief-upload"] > 10 * 1024 * 1024, \
        "a brief may be 10 mb, plus the multipart envelope"
    assert v1.BODY_LIMITS["/api/check"] >= 100 * 1024 * 1024, "a captured session may be 100 mb"
    with TestClient(server.app) as c:
        over = c.post("/briefs", content=b"x" * (v1.BODY_LIMITS["/briefs"] + 1))
        assert over.status_code == 413
        # inside its limit it is not the size check that answers: it gets as far as the sign-in check
        inside = c.post("/api/brief-upload", content=b"x" * (5 * 1024 * 1024))
        assert inside.status_code in (401, 422), inside.status_code


def test_a_body_exactly_at_the_limit_is_not_refused_for_size():
    from app import v1
    with TestClient(server.app) as c:
        response = c.post("/api/custom-checks", content=b"x" * v1.DEFAULT_BODY_LIMIT)
        assert response.status_code != 413


def test_refusals_carry_the_security_headers_too():
    """the size check and the cross-site check return early. they used to skip the
    headers every other response gets."""
    from app import v1
    with TestClient(server.app) as c:
        too_big = c.post("/api/custom-checks", content=b"x" * (v1.DEFAULT_BODY_LIMIT + 1))
        cross = c.post("/auth/session", json={}, headers={"Origin": "https://evil.example"})
    for response in (too_big, cross):
        assert response.headers["x-frame-options"] == "DENY", response.status_code
        assert response.headers["x-content-type-options"] == "nosniff"
    assert too_big.status_code == 413 and cross.status_code == 403
