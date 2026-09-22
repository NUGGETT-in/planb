"""Report launch configuration by name, never print secret values."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from app.deployment import production_config_errors, readiness, website_origin


def local_config_errors():
    errors = []
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DATABASE_URL"):
        if not os.environ.get(name):
            errors.append("local configuration missing: " + name)
    if os.environ.get("ENV") == "production":
        errors.append("local checks require ENV to be development; use launch checks for production")
    try:
        origin = website_origin(os.environ.get("PLANB_BASE_URL", "http://127.0.0.1:8321"))
        from urllib.parse import urlsplit
        if urlsplit(origin).hostname not in ("localhost", "127.0.0.1"):
            raise ValueError
    except ValueError:
        errors.append("PLANB_BASE_URL must be a localhost or 127.0.0.1 origin for local checks")
    return errors

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="also check schema/storage and Google provider")
    parser.add_argument("--json", action="store_true", help="write a redacted configuration report for the launch record")
    parser.add_argument("--local", action="store_true", help="check local demo settings instead of production deployment settings")
    args = parser.parse_args(argv)
    failures = local_config_errors() if args.local else production_config_errors()
    if not args.local and os.environ.get("ENV") != "production":
        failures.append("ENV must be production for launch")
    if args.online:
        if args.local:
            from app.google_sheets import cipher
            try:
                cipher()
            except (ValueError, TypeError, OSError):
                failures.append("Google token encryption key is invalid or unavailable")
        if not readiness():
            failures.append("database/schema, durable storage or pilot access is not ready")
        from app.v1 import google_enabled
        if not google_enabled():
            failures.append("Google provider is disabled or unavailable; live Sheets acceptance is pending")
    acceptance = "real email, private Sheets, Chrome/MoEngage and restore acceptance are still required"
    if args.json:
        from urllib.parse import urlsplit
        local_auth = urlsplit(os.environ.get("SUPABASE_URL", "")).hostname in ("127.0.0.1", "localhost", "::1")
        print(json.dumps({"target": "local" if args.local else "production",
                          "configuration_ready": not failures, "online_checks_run": args.online,
                          "errors": failures, "acceptance_required": acceptance,
                          "auth_backend": "local" if local_auth else "hosted",
                          "email_delivery": "local test inbox, not a real mailbox" if local_auth else
                              "check Supabase Auth SMTP and provider delivery logs; HTTP success does not prove delivery",
                          "setup_guide": "docs/team-local-setup.md"}, indent=2))
    else:
        for message in failures:
            print("NOT READY: " + message)
        if not failures:
            print("configuration checks passed; " + acceptance)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
