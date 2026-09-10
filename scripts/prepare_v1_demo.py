"""Create one dedicated synthetic demo account and save its login locally, never in git."""
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
import httpx
from app.db import scoped_connection


def main():
    destination = ROOT / "data" / "v1-demo-login.json"
    if destination.exists():
        print(f"demo login already saved at {destination}")
        return
    email = f"waffled-demo-{uuid.uuid4().hex[:10]}@example.test"
    password = secrets.token_urlsafe(24)
    response = httpx.post(os.environ["SUPABASE_URL"] + "/auth/v1/admin/users",
        headers={"apikey": os.environ["SUPABASE_SERVICE_ROLE_KEY"],
                 "Authorization": "Bearer " + os.environ["SUPABASE_SERVICE_ROLE_KEY"]},
        json={"email": email, "password": password, "email_confirm": True,
              "user_metadata": {"purpose": "waffled V1 synthetic demo"}}, timeout=20)
    response.raise_for_status()
    user_id = response.json()["id"]
    with scoped_connection(user_id) as conn:
        org_id = str(conn.execute("SELECT create_organization(%s) AS id", ("waffled demo studio",)).fetchone()["id"])
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps({"url": "http://127.0.0.1:8321", "email": email,
        "password": password, "user_id": user_id, "org_id": org_id,
        "note": "synthetic demo only; use your own account for real sheets and campaigns"}, indent=2))
    print(f"demo account ready. login saved at {destination}")


if __name__ == "__main__":
    main()
