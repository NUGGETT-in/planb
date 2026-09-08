"""
put the real collected history into an organisation, from the archive on disk.

a demo should not depend on moengage's api being up, on rate limits, or on a
30-day window that returns http 500. every response we ever collected was
archived before it was parsed (the raw-before-parse rule), so the honest way
to make a demo repeatable is to replay that archive rather than to invent
numbers: what appears in the audit report is the same real traffic from the
same real account, normalised by the same code path that a live collection
uses (`records_from_stats_payload`), not a fixture written to look good.

nothing here fabricates a campaign, a failure or a rupee. if the archive is
empty this says so and stops.

usage:
    .venv-win\\Scripts\\python.exe scripts/seed_demo.py you@nuggett.in
    .venv-win\\Scripts\\python.exe scripts/seed_demo.py you@nuggett.in --dry-run
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RAW_COLLECT = ROOT / "raw_collect"
# the window those archived pages were collected for. named here rather than
# guessed, because the window is part of the record's primary key.
WINDOW_START, WINDOW_END = "2026-08-01", "2026-08-14"


def fail(message: str) -> None:
    print(f"\n  {message}\n")
    raise SystemExit(1)


def stats_pages() -> list[dict]:
    """every archived campaign-stats response, oldest first."""
    pages = []
    for path in sorted(RAW_COLLECT.glob("moengage_1*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and "data" in payload:
            pages.append(payload)
    return pages


def search_pages() -> list:
    """archived campaign-search responses: the name/channel directory."""
    out = []
    for path in sorted(RAW_COLLECT.glob("moengage_search_*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return out


def report_zips() -> list[tuple[str, bytes]]:
    return [(p.name, p.read_bytes()) for p in sorted(RAW_COLLECT.glob("moengage_report_*.zip"))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email", help="the signed-up user whose organisation to seed")
    parser.add_argument("--dry-run", action="store_true",
                        help="say what would be written, write nothing")
    args = parser.parse_args()

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")

    from app.collector import records_from_stats_payload
    from app.db import service_connection
    from app.enrich import enrich_records
    from app.report_ingest import directory_from_rows, ingest_report_bytes
    from app.residency import describe
    import os

    print(f"database: {describe(os.environ.get('DATABASE_URL', ''))}")

    # --- find the organisation -------------------------------------------------
    with service_connection() as conn:
        row = conn.execute(
            """select o.id, o.name, u.email
                 from organization o
                 join org_member m on m.org_id = o.id
                 join auth.users u on u.id = m.user_id
                where lower(u.email) = lower(%s)
             order by o.created_at
                limit 1""", (args.email,)).fetchone()
    if not row:
        fail(f"no organisation found for {args.email}. sign up at http://localhost:8321 "
             "first - the first account created becomes the organisation.")
    org_id, org_name = row["id"], row["name"]
    print(f"organisation: {org_name} ({str(org_id)[:8]}...)")

    # --- rebuild the records from the archive ----------------------------------
    pages = stats_pages()
    if not pages:
        fail(f"no archived stats pages in {RAW_COLLECT}. nothing to replay, and this "
             "script will not invent any.")

    records: dict[str, dict] = {}
    for payload in pages:
        for record in records_from_stats_payload(payload, WINDOW_START, WINDOW_END,
                                                 raw_ref="replayed from raw_collect/"):
            # the archive contains overlapping pages from repeated collections;
            # last one wins, same as re-collecting a window does.
            records[record["campaign_id"]] = record
    ordered = list(records.values())
    print(f"replayed {len(pages)} archived page(s) -> {len(ordered)} distinct campaigns")

    # --- names and channels ----------------------------------------------------
    directory: dict = {}
    for payload in search_pages():
        entries = payload if isinstance(payload, list) else payload.get("campaigns", [])
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            cid = str(entry.get("_id") or entry.get("campaign_id") or "")
            name = (entry.get("basic_details") or {}).get("name") or entry.get("name", "")
            if cid and name:
                directory[cid] = {"name": name, "channel": (entry.get("channel") or "").lower()}

    for filename, payload in report_zips():
        try:
            parsed = ingest_report_bytes(filename, payload)
        except Exception as error:                       # noqa: BLE001
            print(f"  could not read {filename}: {type(error).__name__}")
            continue
        directory.update(directory_from_rows(parsed.get("rows", [])))

    named = enrich_records(ordered, directory) if directory else 0
    print(f"directory: {len(directory)} entries -> named {named} of {len(ordered)}")

    failed = sum(int(r.get("metrics", {}).get("failed", 0) or 0) for r in ordered)
    print(f"total failed sends in the window: {failed:,}")
    biggest = max(ordered, key=lambda r: int(r.get("metrics", {}).get("failed", 0) or 0),
                  default=None)
    if biggest:
        print(f"largest single campaign: {biggest.get('name') or biggest['campaign_id']} "
              f"({int(biggest['metrics'].get('failed', 0)):,} failed)")

    if args.dry_run:
        print("\n  dry run: nothing written.\n")
        return

    from app.store import save_history
    with service_connection() as conn:
        written = save_history(conn, org_id, ordered)
    print(f"\n  wrote {written} campaigns into {org_name}.")
    print("  open http://localhost:8321/audit-report to see the costed audit.\n")


if __name__ == "__main__":
    main()
