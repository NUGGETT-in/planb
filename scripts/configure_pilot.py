"""Enable invitation-only workspace creation; preserve existing organisations."""
import argparse
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()
from app.db import service_connection

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--creator-email", action="append", required=True,
                        help="approved founder/admin who can create pilot workspaces; repeat for each owner")
    args = parser.parse_args()
    emails = sorted({value.strip().lower() for value in args.creator_email})
    if any("@" not in value or len(value) > 254 for value in emails):
        parser.error("provide valid workspace-owner email addresses")
    with service_connection() as conn:
        # Only a server/database administrator can edit this RLS-protected row.
        conn.execute("UPDATE pilot_access SET invite_only=true, workspace_creators=%s WHERE singleton", (emails,))
        row = conn.execute("SELECT invite_only FROM pilot_access WHERE singleton").fetchone()
        if not row or not row["invite_only"]:
            raise RuntimeError("apply the pilot migration before configuring access")
    print("pilot access enabled; existing workspaces and invitations are preserved")

if __name__ == "__main__":
    main()
