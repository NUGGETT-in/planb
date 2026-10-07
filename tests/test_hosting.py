"""
the free demo deployment: render.yaml and the helper that bootstraps its database.

Docker is not available on the machines this is developed on, so the image
itself is only ever built by the host. what can be checked here is the part
that fails most often on a first deploy: a blueprint whose settings do not
satisfy the app's own startup checks, which shows up as a crash loop and a log
line. these tests run the real validator against the blueprint.
"""

import os
import re
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
BLUEPRINT = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
SERVICE = BLUEPRINT["services"][0]
ENV_VARS = {item["key"]: item for item in SERVICE["envVars"]}


def _placeholders() -> dict:
    """what a person types into the dashboard for each `sync: false` setting."""
    return {
        "PLANB_BASE_URL": "https://waffled-demo.onrender.com",
        "SUPABASE_URL": "https://abcdefghijklmnop.supabase.co",
        "SUPABASE_ANON_KEY": "anon-key",
        "DATABASE_URL": "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres",
        "PLANB_TOKEN_KEY": Fernet.generate_key().decode(),
    }


def _environment_as_rendered(monkeypatch) -> None:
    # the image is linux, where /var/lib/planb is an absolute path. on the
    # windows laptop this is developed on it has no drive letter and reads as
    # relative, so judge it the way the host will.
    from pathlib import PurePosixPath
    monkeypatch.setattr("app.deployment.Path", PurePosixPath)
    for key in list(os.environ):
        if key.startswith(("PLANB_", "SUPABASE_")) or key in ("ENV", "DATABASE_URL"):
            monkeypatch.delenv(key, raising=False)
    filled = _placeholders()
    for key, item in ENV_VARS.items():
        monkeypatch.setenv(key, str(item["value"]) if "value" in item else filled[key])


def test_the_blueprint_satisfies_the_apps_own_production_checks(monkeypatch):
    """the real validator, run over exactly what the blueprint would set."""
    from app.deployment import production_config_errors

    _environment_as_rendered(monkeypatch)
    assert production_config_errors() == []


def test_a_blueprint_missing_a_required_setting_would_be_caught(monkeypatch):
    """the check above must be able to fail, or it proves nothing."""
    from app.deployment import production_config_errors

    _environment_as_rendered(monkeypatch)
    monkeypatch.delenv("PLANB_TOKEN_KEY")
    assert any("PLANB_TOKEN_KEY" in error for error in production_config_errors())


def test_it_is_a_docker_service_on_the_free_plan():
    assert SERVICE["type"] == "web"
    assert SERVICE["runtime"] == "docker"
    assert SERVICE["plan"] == "free"
    assert SERVICE["region"] in ("oregon", "ohio", "virginia", "frankfurt", "singapore")
    assert (ROOT / SERVICE["dockerfilePath"]).is_file()


def test_the_port_matches_the_one_the_image_serves_on():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    served = re.search(r'"--port",\s*"(\d+)"', dockerfile).group(1)
    assert ENV_VARS["PORT"]["value"] == served == re.search(r"EXPOSE (\d+)", dockerfile).group(1)


def test_the_health_check_is_liveness_not_readiness():
    """a platform health check that also needs the database would restart the
    service on a brief database blip. /readyz is for people."""
    assert SERVICE["healthCheckPath"] == "/healthz"
    from app import server
    routes = {r.path: set(r.methods) for r in server.app.routes if hasattr(r, "methods")}
    assert {"GET", "HEAD"} <= routes["/healthz"], "the platform probe and uptime monitors must both be answered"


def test_the_demo_only_changes_when_someone_presses_deploy():
    assert SERVICE["autoDeployTrigger"] == "off"


def test_no_secret_is_written_into_the_blueprint():
    for key, item in ENV_VARS.items():
        if key in _placeholders():
            assert item.get("sync") is False and "value" not in item, key


def test_the_database_admin_key_is_never_given_to_the_hosted_app():
    """it bypasses row level security entirely and the running app does not use
    it - only setup scripts, run from a laptop."""
    assert "SUPABASE_SERVICE_ROLE_KEY" not in ENV_VARS
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert not re.search(r"^\s*-?\s*key:\s*SUPABASE_SERVICE_ROLE_KEY", text, re.M)


def test_invite_only_and_production_mode_are_on():
    assert ENV_VARS["ENV"]["value"] == "production"
    assert ENV_VARS["PLANB_INVITE_ONLY"]["value"] == "1"


def test_the_honest_caveats_are_written_next_to_the_config():
    """residency, sleep, ephemeral disk and blocked email are the four ways a
    reader could be surprised by this deployment."""
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    for caveat in ("NOT for", "Singapore", "15 minutes", "ephemeral"):
        assert caveat in text, caveat


def test_the_env_template_is_blank_and_ignored_when_filled_in():
    template = (ROOT / "deploy" / "demo.env.example").read_text(encoding="utf-8")
    for key in ("SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL", "PLANB_TOKEN_KEY"):
        assert re.search(rf"^{key}=$", template, re.M), key
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env.*" in ignore


# --- the helper that bootstraps the demo project -----------------------------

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


def test_the_helper_refuses_to_run_the_demo_setup_on_the_development_database(tmp_path):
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
        helper.load(tmp_path / ".env.demo")
    assert "does not exist" in str(missing.value)

    empty = tmp_path / ".env.demo"
    empty.write_text("SUPABASE_URL=https://x.supabase.co\nDATABASE_URL=\n")
    with pytest.raises(SystemExit) as no_database:
        helper.load(empty)
    assert "no DATABASE_URL" in str(no_database.value)
    assert "supabase.co" not in str(no_database.value)
