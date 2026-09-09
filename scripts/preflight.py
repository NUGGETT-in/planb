"""Report launch configuration by name, never print secret values."""
import argparse
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()
from app.deployment import validate_production, readiness, extension_package

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="also check schema/storage and Google provider")
    args = parser.parse_args()
    failures = []
    if os.environ.get("ENV") != "production":
        failures.append("ENV must be production for launch")
    try:
        validate_production()
        extension_package(os.environ.get("PLANB_BASE_URL", ""), os.environ.get("SUPABASE_URL", ""))
    except ValueError as error:
        failures.append(str(error))
    if args.online:
        if not readiness():
            failures.append("database/schema, durable storage or pilot access is not ready")
        from app.v1 import google_enabled
        if not google_enabled():
            failures.append("Google provider is disabled or unavailable; live Sheets acceptance is pending")
    for message in failures:
        print("NOT READY: " + message)
    if not failures:
        print("configuration checks passed; real email, Chrome/MoEngage and restore acceptance are still required")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
