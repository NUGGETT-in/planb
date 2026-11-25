"""Deployment configuration, durable paths and origin-specific extension packages."""
import io
import json
import os
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent


def storage_path(name):
    """Keep existing developer paths; production mounts one private durable root."""
    return Path(os.environ.get("PLANB_STORAGE_DIR", str(ROOT))) / name


def website_origin(value):
    try:
        url = urlsplit(value)
        port = url.port
        if (url.scheme, port) in (("https", 443), ("http", 80)):
            port = None
        local = url.hostname in ("localhost", "127.0.0.1")
        if (url.scheme not in ("http", "https") or not url.hostname or
                (url.scheme != "https" and not local) or url.username or url.password or
                url.path not in ("", "/") or url.query or url.fragment or
                any(c in value for c in ("\\", "\n", "\r", "\t", " ")) or
                "*" in value or ":" in (url.hostname or "")):
            raise ValueError
        hostname = url.hostname.encode("idna").decode("ascii")
        return f"{url.scheme}://{hostname}" + (f":{port}" if port else "")
    except ValueError:
        raise ValueError("use an HTTPS website origin without a path (HTTP is local-only)") from None


def production_config_errors():
    """Inspect launch settings without creating files or revealing their values."""
    errors = []
    required = ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DATABASE_URL", "PLANB_BASE_URL",
                "PLANB_TOKEN_KEY", "PLANB_STORAGE_DIR")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        errors.append("production configuration missing: " + ", ".join(missing))
    # Production hardening no longer forces the invite-only gate: sign-ups stay
    # open unless PLANB_INVITE_ONLY=1. Reject anything else so a typo like
    # "true" cannot silently leave the gate off.
    if os.environ.get("PLANB_INVITE_ONLY", "") not in ("", "0", "1"):
        errors.append("PLANB_INVITE_ONLY must be 1 (invite-only) or 0 (open sign-ups)")
    for name in ("PLANB_BASE_URL", "SUPABASE_URL"):
        if os.environ.get(name):
            try:
                origin = website_origin(os.environ[name])
                if not origin.startswith("https://") or urlsplit(origin).hostname in ("localhost", "127.0.0.1"):
                    raise ValueError
            except ValueError:
                errors.append(name + " must be a public HTTPS origin without credentials or a path")
    if os.environ.get("PLANB_TOKEN_KEY"):
        try:
            Fernet(os.environ["PLANB_TOKEN_KEY"])
        except (ValueError, TypeError):
            errors.append("PLANB_TOKEN_KEY must be a valid Fernet key")
    if os.environ.get("PLANB_STORAGE_DIR") and not Path(os.environ["PLANB_STORAGE_DIR"]).is_absolute():
        errors.append("PLANB_STORAGE_DIR must be an absolute persistent-volume path")
    if os.environ.get("PLANB_ALLOW_NON_INDIA_DB"):
        errors.append("remove the development database-region override before production")
    elif os.environ.get("DATABASE_URL"):
        from app.residency import check_configured_database, ResidencyError
        try:
            check_configured_database(os.environ["DATABASE_URL"])
        except ResidencyError:
            errors.append("DATABASE_URL must use the approved Mumbai region or a local test database")
    return errors


def validate_production():
    if os.environ.get("ENV") != "production":
        return
    errors = production_config_errors()
    if errors:
        raise ValueError("; ".join(errors))
    for name in ("raw_uploads", "raw_briefs", "raw_collect", "data"):
        storage_path(name).mkdir(parents=True, exist_ok=True)


def extension_package(base_url="", provider_url=""):
    folder = ROOT / "extension"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    origin = website_origin(base_url) if base_url else "http://127.0.0.1:8321"
    origins = [origin] if base_url else [origin, "http://localhost:8321"]
    provider = website_origin(provider_url) if provider_url else ""
    # A hosted package can only read the configured website's cookies. Never
    # derive this authority from the incoming Host header or accept wildcards.
    manifest["host_permissions"] = ["*://*.moengage.com/*"] + [u + "/*" for u in origins]
    if provider:
        manifest["host_permissions"].append(provider + "/*")
    config = {"origins": origins, "defaultServer": origin, "providerOrigin": provider,
              "networkChecksEnabled": os.environ.get("ENV") != "production"}
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        archive.writestr("config.js", "const PLANB_CONFIG = " + json.dumps(config) + ";\n" +
                         (folder / "config.js").read_text(encoding="utf-8").split("// origin validation\n", 1)[1])
        files = [folder / "panel.html", *sorted(folder.glob("*.js")), *sorted((folder / "icons").glob("*.png"))]
        for file in files:
            if file.name == "config.js":
                continue
            archive.write(file, file.relative_to(folder).as_posix())
    return manifest["version"], output.getvalue()


def readiness():
    """Read-only database/schema check plus a disposable durable-storage probe."""
    import tempfile
    try:
        from app.db import _get_pool
        with _get_pool().connection(timeout=5) as conn:
            with conn.transaction():
                conn.execute("SET LOCAL statement_timeout = '5s'")
                applied = {r["filename"] for r in conn.execute("SELECT filename FROM applied_migration").fetchall()}
                expected = {p.name for p in (ROOT / "supabase" / "migrations").glob("*.sql")}
                if not expected.issubset(applied):
                    return False
                if os.environ.get("PLANB_INVITE_ONLY") == "1":
                    row = conn.execute("SELECT invite_only FROM pilot_access WHERE singleton").fetchone()
                    if not row or not row["invite_only"]:
                        return False
        for name in ("raw_uploads", "raw_briefs", "raw_collect", "data"):
            directory = storage_path(name)
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=directory) as probe:
                probe.write(b"planb readiness")
                probe.flush()
        return True
    except Exception:
        # Public health endpoints must never expose a DSN, path or token.
        return False
