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


def test_storage_root_preserves_archive_layout(monkeypatch, tmp_path):
    monkeypatch.setenv("PLANB_STORAGE_DIR", str(tmp_path))
    assert deployment.storage_path("raw_uploads") == tmp_path / "raw_uploads"
    monkeypatch.delenv("PLANB_STORAGE_DIR")
    assert deployment.storage_path("raw_uploads") == deployment.ROOT / "raw_uploads"


def test_production_rejects_missing_key_and_region_override(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENV", "production")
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
    result = subprocess.run([node, "--test", "tests/js/recovery.cjs"], cwd=deployment.ROOT,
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
