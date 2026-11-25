"""Launch boundaries: hosted permissions, durable data, recovery and pilot access."""
import io
import json
import os
import shutil
import subprocess
import zipfile
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import deployment


@pytest.mark.parametrize("origin", ["http://example.com", "https://u:p@example.com", "https://example.com/path",
                                    "https://example.com?x=1", "https://*.example.com", "https://example.com\\evil"])
def test_extension_rejects_unsafe_origins(origin):
    with pytest.raises(ValueError):
        deployment.extension_package(origin)


def test_hosted_extension_has_exact_authority_and_no_local_cookie_permissions():
    version, data = deployment.extension_package("https://pilot.example.test:443", "https://auth.example.test:443")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["host_permissions"] == ["*://*.moengage.com/*", "https://pilot.example.test/*", "https://auth.example.test/*"]
        assert "https://pilot.example.test" in archive.read("config.js").decode()
        assert "http://127.0.0.1" not in archive.read("config.js").decode()
        assert manifest["version"] == version
        assert all(not name.startswith(("/", "..")) for name in archive.namelist())


def test_production_extension_does_not_offer_unavailable_live_link_checks(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    _, data = deployment.extension_package("https://app.example.test", "https://auth.example.test")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        config = archive.read("config.js").decode()
        assert '"networkChecksEnabled": false' in config
        assert 'id="livelinks-status"' in archive.read("panel.html").decode()


def test_storage_root_preserves_archive_layout(monkeypatch, tmp_path):
    monkeypatch.setenv("PLANB_STORAGE_DIR", str(tmp_path))
    assert deployment.storage_path("raw_uploads") == tmp_path / "raw_uploads"
    monkeypatch.delenv("PLANB_STORAGE_DIR")
    assert deployment.storage_path("raw_uploads") == deployment.ROOT / "raw_uploads"


def test_production_rejects_missing_key_and_region_override(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("PLANB_INVITE_ONLY", "1")
    monkeypatch.setenv("PLANB_BASE_URL", "https://pilot.example.test")
    monkeypatch.setenv("PLANB_STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.test")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@aws-0-ap-south-1.pooler.supabase.com/postgres")
    monkeypatch.delenv("PLANB_TOKEN_KEY", raising=False)
    with pytest.raises(ValueError, match="PLANB_TOKEN_KEY"):
        deployment.validate_production()
    monkeypatch.setenv("PLANB_TOKEN_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("PLANB_ALLOW_NON_INDIA_DB", "temporary")
    with pytest.raises(ValueError, match="override"):
        deployment.validate_production()
    monkeypatch.delenv("PLANB_ALLOW_NON_INDIA_DB")
    deployment.validate_production()
    assert (tmp_path / "raw_briefs").is_dir()


@pytest.mark.parametrize("value", [None, "0", "true", ""])
def test_production_allows_open_signups_but_rejects_unclear_gate_values(monkeypatch, value):
    monkeypatch.setenv("ENV", "production")
    if value is None:
        monkeypatch.delenv("PLANB_INVITE_ONLY", raising=False)
    else:
        monkeypatch.setenv("PLANB_INVITE_ONLY", value)
    gate_errors = [e for e in deployment.production_config_errors() if "PLANB_INVITE_ONLY" in e]
    if value == "true":
        assert gate_errors == ["PLANB_INVITE_ONLY must be 1 (invite-only) or 0 (open sign-ups)"]
    else:
        assert gate_errors == []


@pytest.mark.parametrize("provider", ["https://owner:private@auth.example.test", "https://auth.example.test/path", "http://localhost:54321"])
def test_production_provider_errors_are_redacted(monkeypatch, provider):
    monkeypatch.setenv("SUPABASE_URL", provider)
    errors = deployment.production_config_errors()
    assert any("SUPABASE_URL must be a public HTTPS origin" in message for message in errors)
    assert provider not in " ".join(errors)
    assert "private@" not in " ".join(errors)


def test_preflight_checks_all_missing_settings_even_in_development(monkeypatch, tmp_path, capsys):
    from scripts import preflight
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DATABASE_URL", "PLANB_BASE_URL", "PLANB_TOKEN_KEY", "PLANB_INVITE_ONLY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENV", "development")
    destination = tmp_path / "not-created-by-preflight"
    monkeypatch.setenv("PLANB_STORAGE_DIR", str(destination))
    assert preflight.main(["--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["configuration_ready"] is False
    assert report["online_checks_run"] is False
    for name in ("ENV", "SUPABASE_URL", "PLANB_TOKEN_KEY"):
        assert name in " ".join(report["errors"])
    assert not destination.exists()


@pytest.mark.parametrize("invite_only", [None, "1"])
@pytest.mark.parametrize("gate", [None, {"invite_only": False}, {"invite_only": True}])
def test_production_readiness_checks_database_gate_only_when_invite_only(monkeypatch, tmp_path, gate, invite_only):
    from app import db
    monkeypatch.setenv("ENV", "production")
    if invite_only is None:
        monkeypatch.delenv("PLANB_INVITE_ONLY", raising=False)
    else:
        monkeypatch.setenv("PLANB_INVITE_ONLY", invite_only)
    monkeypatch.setenv("PLANB_STORAGE_DIR", str(tmp_path))
    class Connection:
        @contextmanager
        def transaction(self):
            yield self
        def execute(self, query):
            self.query = query
            return self
        def fetchall(self):
            assert "applied_migration" in self.query
            return [{"filename": p.name} for p in (deployment.ROOT / "supabase" / "migrations").glob("*.sql")]
        def fetchone(self):
            assert "pilot_access" in self.query
            return gate
    class Pool:
        @contextmanager
        def connection(self, **kwargs):
            yield Connection()
    monkeypatch.setattr(db, "_get_pool", Pool)
    expected = bool(gate and gate["invite_only"]) if invite_only == "1" else True
    assert deployment.readiness() is expected


def test_local_preflight_does_not_require_hosting_but_reports_google_blocker(monkeypatch, capsys):
    from scripts import preflight
    from app import google_sheets, v1
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.test")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-public-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    for name in ("PLANB_BASE_URL", "PLANB_STORAGE_DIR", "PLANB_TOKEN_KEY", "PLANB_INVITE_ONLY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(preflight, "readiness", lambda: True)
    monkeypatch.setattr(google_sheets, "cipher", lambda: None)
    monkeypatch.setattr(v1, "google_enabled", lambda: False)
    assert preflight.main(["--local", "--online", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["target"] == "local"
    assert report["errors"] == ["Google provider is disabled or unavailable; live Sheets acceptance is pending"]
    monkeypatch.setattr(v1, "google_enabled", lambda: True)
    assert preflight.main(["--local", "--online", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["configuration_ready"] is True


def test_readiness_does_not_expose_database_errors(monkeypatch):
    from app import db, server
    def broken():
        raise RuntimeError("postgresql://private:password@secret")
    monkeypatch.setattr(db, "_get_pool", broken)
    with TestClient(server.app) as client:
        response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "password" not in response.text


def test_recovery_page_is_public_and_never_contains_backend_secrets():
    from app import server
    with TestClient(server.app) as client:
        response = client.get("/auth/recovery")
    assert response.status_code == 200
    assert 'id="password-form" hidden' in response.text
    assert "history.replaceState" in response.text
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    assert not key or key not in response.text


def test_recovery_runtime_behaviour():
    node = shutil.which("node")
    if not node:
        pytest.skip("node required for recovery browser-logic tests")
    result = subprocess.run([node, "--test", "tests/js/recovery.cjs", "tests/js/auth_callback.cjs"], cwd=deployment.ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pilot_gate_applies_to_direct_rpc_without_changing_global_settings(org):
    from app.db import service_connection
    import psycopg
    with service_connection() as conn:
        # All changes roll back, including config and the allowed test workspace.
        with conn.transaction(force_rollback=True):
            conn.execute("UPDATE pilot_access SET invite_only=true, workspace_creators='{}' WHERE singleton")
            conn.execute("SET LOCAL role authenticated")
            conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": org["user_id"], "role": "authenticated"}),))
            assert not conn.execute("SELECT workspace_creation_allowed() AS ok").fetchone()["ok"]
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute("SELECT create_organization('not invited')")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute("UPDATE pilot_access SET invite_only=false WHERE singleton")
            conn.execute("RESET ROLE")
            conn.execute("UPDATE pilot_access SET workspace_creators=%s WHERE singleton", ([org["email"].lower()],))
            conn.execute("SET LOCAL role authenticated")
            assert conn.execute("SELECT workspace_creation_allowed() AS ok").fetchone()["ok"]
            assert conn.execute("SELECT create_organization('approved pilot') AS id").fetchone()["id"]


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_migration_ledger_is_private_and_admin_readable(supabase_env, role):
    from tests.conftest import require_stack
    from app.db import service_connection
    import psycopg
    require_stack(supabase_env)
    with service_connection() as conn:
        with conn.transaction(force_rollback=True):
            assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid='public.applied_migration'::regclass").fetchone()["relrowsecurity"]
            conn.execute("SELECT filename FROM public.applied_migration LIMIT 1")
            conn.execute(psycopg.sql.SQL("SET LOCAL ROLE {}").format(psycopg.sql.Identifier(role)))
            for query in ("SELECT * FROM public.applied_migration", "INSERT INTO public.applied_migration(filename) VALUES ('forged')",
                          "UPDATE public.applied_migration SET filename='forged'", "DELETE FROM public.applied_migration",
                          "TRUNCATE public.applied_migration"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    with conn.transaction():
                        conn.execute(query)


def test_pilot_waiting_page_hides_workspace_creation(monkeypatch):
    from app import auth, server
    monkeypatch.setattr(auth, "_verify", lambda token: auth.CurrentUser("test-user", "pilot@example.test"))
    monkeypatch.setattr(auth, "_memberships", lambda uid: set())
    monkeypatch.setattr(server, "_can_create_workspace", lambda uid: False)
    with TestClient(server.app) as client:
        client.cookies.set("sb-access-token", "test")
        response = client.get("/onboarding")
    assert "invited pilot teams" in response.text
    assert 'action="/onboarding"' not in response.text


@pytest.mark.parametrize("url,env,mailbox", [
    ("http://127.0.0.1:54321", "development", True),
    ("https://example.supabase.co", "development", False),
    ("http://127.0.0.1:54321", "production", False),
])
def test_recovery_explains_local_mail_delivery_only_in_development(monkeypatch, url, env, mailbox):
    from app import auth, server
    # This test covers presentation, not production deployment validation.
    monkeypatch.setattr(deployment, "validate_production", lambda: None)
    monkeypatch.setattr(auth, "SUPABASE_URL", url)
    monkeypatch.setenv("ENV", env)
    with TestClient(server.app) as client:
        response = client.get("/auth/recovery")
    assert response.status_code == 200
    assert ('href="http://127.0.0.1:54324"' in response.text) == mailbox


def test_local_auth_redirects_cover_supported_origins_and_google_state():
    import tomllib
    from pathlib import Path
    config = tomllib.loads((Path(__file__).resolve().parents[1] / "supabase/config.toml").read_text())
    allowed = config["auth"]["additional_redirect_urls"]
    for origin in ("http://127.0.0.1:8321", "http://localhost:8321"):
        for path in ("/auth/recovery", "/auth/callback", "/auth/callback?**"):
            assert origin + path in allowed


@pytest.mark.parametrize("path", ["/login", "/auth/recovery"])
def test_rendered_auth_scripts_are_valid_javascript_and_escape_script_tags(monkeypatch, path):
    import re
    from app import auth, server, v1
    node = shutil.which("node")
    assert node, "node is required to verify rendered login scripts"
    monkeypatch.setattr(v1, "google_enabled", lambda: True)
    monkeypatch.setattr(auth, "SUPABASE_ANON_KEY", 'test-key</script><script>bad()</script>"&')
    with TestClient(server.app) as client:
        response = client.get(path)
    assert response.status_code == 200
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", response.text, re.S)
    assert len(scripts) == 1
    result = subprocess.run([node, "-e", "new (require('node:vm').Script)(require('node:fs').readFileSync(0,'utf8'))"],
                            input=scripts[0], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert "<script>bad()" not in response.text
