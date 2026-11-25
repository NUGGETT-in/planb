"""
hosting: the production proxy, the post-deploy check, and the helper that runs
setup scripts against another project's env file.

Docker is not available on the machines this is developed on, so the image
itself is only ever built by the host. what is checked here is what fails
most often around a deploy: a proxy that serves a name it cannot get a
certificate for, a guide that checks different domains than the proxy forwards,
and setup run against the wrong database.

the free Render demo and its render.yaml were removed on 19 oct 2026.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# --- the helper that runs a setup script against another env file -----------

def _helper():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_with_env", ROOT / "scripts" / "run_with_env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_helper_tells_two_projects_apart_without_a_password():
    helper = _helper()
    a = "postgresql://postgres.aaa:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    b = "postgresql://postgres.bbb:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert helper.database_identity(a) != helper.database_identity(b)
    assert helper.database_identity(a) == helper.database_identity(a.replace("secret", "other"))
    assert "secret" not in "".join(helper.database_identity(a))


def test_the_helper_refuses_to_run_setup_for_another_project_on_the_development_database(tmp_path):
    """configure_pilot.py switches on the invite-only gate. on the development
    project that makes every test that creates a user fail."""
    helper = _helper()
    dev = tmp_path / ".env"
    dev.write_text("DATABASE_URL=postgresql://postgres.same:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres\n")
    with pytest.raises(SystemExit) as refused:
        helper.check_not_the_dev_database(
            {"DATABASE_URL": "postgresql://postgres.same:other@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"}, dev)
    assert "same database" in str(refused.value)

    helper.check_not_the_dev_database(
        {"DATABASE_URL": "postgresql://postgres.different:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"}, dev)


def test_the_helper_says_what_is_missing_without_printing_values(tmp_path):
    helper = _helper()
    with pytest.raises(SystemExit) as missing:
        helper.load(tmp_path / ".env.production-admin")
    assert "does not exist" in str(missing.value)

    empty = tmp_path / ".env.production-admin"
    empty.write_text("SUPABASE_URL=https://x.supabase.co\nDATABASE_URL=\n")
    with pytest.raises(SystemExit) as no_database:
        helper.load(empty)
    assert "no DATABASE_URL" in str(no_database.value)
    assert "supabase.co" not in str(no_database.value)


def test_the_production_app_cannot_inherit_an_auth_admin_key():
    import yaml
    compose = yaml.safe_load((ROOT / "compose.production.yml").read_text(encoding="utf-8"))
    assert compose["services"]["app"]["environment"]["SUPABASE_SERVICE_ROLE_KEY"] == ""



# --- the production proxy and the post-deploy check ----------------------------

def _redirect_hosts():
    caddy = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    block = re.search(r"^([a-z0-9., -]+)\{\s*redir https://\{\$PLANB_DOMAIN\}\{uri\} permanent\s*\}",
                      caddy, re.M)
    assert block, "the Caddyfile must forward the extra domains to {$PLANB_DOMAIN}, keeping the path"
    return [h.strip() for h in block.group(1).split(",") if h.strip()]


def test_every_forwarding_domain_is_forwarded_with_its_www():
    hosts = _redirect_hosts()
    roots = [h for h in hosts if not h.startswith("www.")]
    assert roots, "no forwarding domains"
    for root in roots:
        assert "www." + root in hosts, f"{root} is forwarded but www.{root} is not"
    assert len(hosts) == len(set(hosts))


def test_names_the_registries_did_not_know_are_not_in_the_proxy():
    """caddy asks for a certificate for every name it serves; a name that does
    not exist fails and retries forever. on 19 oct 2026 neither of these existed."""
    hosts = _redirect_hosts()
    for missing in ("usewaffled.com", "waffled.si"):
        assert missing not in hosts and "www." + missing not in hosts


def test_the_guide_checks_exactly_the_domains_the_proxy_forwards():
    guide = (ROOT / "docs" / "hosting-production.md").read_text(encoding="utf-8")
    command = next(line for line in guide.splitlines() if "check_hosted.py https://" in line)
    checked = set(re.findall(r"--redirect (\S+)", command))
    roots = {h for h in _redirect_hosts() if not h.startswith("www.")}
    assert checked == roots, f"guide checks {sorted(checked)}, proxy forwards {sorted(roots)}"


def _checker():
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_hosted", ROOT / "scripts" / "check_hosted.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_site(base="https://app.example.test", broken=()):
    """a hosted waffled that behaves, except for whatever `broken` names."""
    import io
    import json as _json
    import zipfile
    import httpx

    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as z:
        hosts = ["*://*.moengage.com/*", base + "/*"] + (["http://127.0.0.1:8321/*"] if "local" in broken else [])
        z.writestr("manifest.json", _json.dumps({"host_permissions": hosts}))
        config = {} if "unsafe_links" in broken else {"networkChecksEnabled": False}
        z.writestr("config.js", "const PLANB_CONFIG = " + _json.dumps(config) + ";\n")
    secure = {"x-frame-options": "DENY", "content-security-policy": "frame-ancestors 'none'",
              "x-content-type-options": "nosniff", "strict-transport-security": "max-age=31536000"}

    def respond(request):
        url = request.url
        if url.host != "app.example.test":
            target = base + url.raw_path.decode()
            if "query" in broken:
                target = base + url.path
            return httpx.Response(308, headers={"location": target})
        if url.scheme == "http":
            return httpx.Response(308, headers={"location": "https://app.example.test" + url.path})
        path = url.path
        if path == "/healthz":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/readyz":
            return httpx.Response(200, json={"status": "ready"})
        if path == "/login":
            return httpx.Response(200, text="<h1>sign in</h1>", headers=secure)
        if path in ("/docs", "/redoc", "/openapi.json"):
            return httpx.Response(200 if "docs" in broken else 404)
        if path == "/checks":
            return httpx.Response(303, headers={"location": "/login"})
        if path == "/extension/download":
            return httpx.Response(200, content=package.getvalue())
        if path == "/api/custom-checks" and request.method == "POST":
            return httpx.Response(401 if "size" in broken else 413)
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False)


def test_the_post_deploy_check_passes_a_healthy_site():
    checker = _checker()
    with _fake_site() as client:
        results = checker.run_checks("https://app.example.test", ["example.org"], client)
    failed = [name for name, ok, _ in results if not ok]
    assert not failed, failed
    assert any("www.example.org" in name for name, _, _ in results), "www is checked too"


@pytest.mark.parametrize("retry_status,expected_failure", [(413, False), (502, True)])
def test_the_post_deploy_check_retries_size_probe_after_proxy_disconnect(monkeypatch, retry_status, expected_failure):
    import httpx
    checker = _checker()
    with _fake_site() as client:
        class DisconnectOnLargeRequest:
            def __getattr__(self, name):
                return getattr(client, name)

            def post(self, *args, **kwargs):
                raise httpx.RemoteProtocolError("proxy closed the oversized upload")

        monkeypatch.setattr(checker, "_declared_oversize_probe", lambda base: retry_status)
        results = checker.run_checks("https://app.example.test", [], DisconnectOnLargeRequest())
    failures = [name for name, ok, _ in results if not ok]
    assert ("an oversized request is refused before it is read" in failures) is expected_failure


@pytest.mark.parametrize("broken,expected", [
    ("docs", "api map /docs is hidden"),
    ("query", "https://example.org forwards to the app, keeping path and query"),
    ("local", "the extension cannot reach a laptop's local server"),
    ("size", "an oversized request is refused before it is read"),
    ("unsafe_links", "the hosted extension disables server-side live link fetching"),
])
def test_the_post_deploy_check_names_what_is_wrong(broken, expected):
    checker = _checker()
    with _fake_site(broken=(broken,)) as client:
        results = checker.run_checks("https://app.example.test", ["example.org"], client)
    failed = [name for name, ok, _ in results if not ok]
    assert expected in failed, failed


def test_the_post_deploy_check_only_takes_a_site_address():
    checker = _checker()
    with pytest.raises(SystemExit):
        checker.main(["https://app.example.test/login"])


@pytest.mark.parametrize("payload", [b"<html>starting up</html>", b"null", b"[]", b'"ready"'])
def test_the_post_deploy_check_reports_bad_probe_bodies_without_crashing(payload):
    import httpx
    checker = _checker()
    with _fake_site() as healthy:
        def respond(request):
            if request.url.path in ("/healthz", "/readyz"):
                return httpx.Response(200, content=payload)
            return healthy.send(request)
        with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False) as client:
            results = checker.run_checks("https://app.example.test", [], client)
    failures = [name for name, ok, _ in results if not ok]
    assert len(failures) == 2
    assert all("/healthz" in name or "/readyz" in name for name in failures)


@pytest.mark.parametrize("base", ["https://user:secret@app.example.test", "https://app.example.test?token=secret",
                                  "https://app.example.test#secret", "https://app.example.test:wrong"])
def test_the_post_deploy_check_refuses_credentials_queries_and_bad_ports(base):
    with pytest.raises(SystemExit):
        _checker().main([base])
