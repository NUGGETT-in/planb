"""
storage: every capture and every check run, kept.

sqlite for now, deliberately thin (stdlib, no orm). the production plan is postgres
for the control plane; this module is the seam where that swap happens. the shapes
mirror the build plan's data model: campaign_capture and check_run, plus
brief (a snapshot of what a campaign was asked to be) and
acknowledgement, which records a marketer marking a finding intentional. that
table is the only one holding a human judgement rather than a machine result,
and it is deliberately separate from check_run so a stored verdict is never
edited by one.
"""

import json
import sqlite3
import time
import uuid
from pathlib import Path

from app.workspace import db_path

# resolved once at import so tests can still monkeypatch it wholesale
DB_PATH = db_path()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_store() -> None:
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS capture (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                vendor TEXT NOT NULL,
                raw_ref TEXT NOT NULL,
                matched INTEGER NOT NULL,
                fields_json TEXT NOT NULL,
                created_at REAL NOT NULL
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS check_run (
                id TEXT PRIMARY KEY,
                capture_id TEXT NOT NULL REFERENCES capture(id),
                verdict TEXT NOT NULL,
                rulepack_version INTEGER NOT NULL,
                duration_ms INTEGER NOT NULL,
                checks_run INTEGER NOT NULL,
                findings_json TEXT NOT NULL,
                not_verified_json TEXT NOT NULL,
                created_at REAL NOT NULL
            )""")
        _ensure_acknowledgement_table(db)
        _ensure_brief_table(db)
        _ensure_pin_table(db)


def _ensure_brief_table(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS brief (
            id TEXT PRIMARY KEY,
            vendor TEXT NOT NULL,
            filename TEXT NOT NULL,
            raw_ref TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            campaigns_json TEXT NOT NULL,
            created_at REAL NOT NULL
        )""")


def save_brief(vendor: str, filename: str, raw_ref: str, content_hash: str,
               campaigns: dict) -> str:
    """store one snapshot of a brief. snapshots are never updated in place: an
    edited sheet is a new brief, so a verdict can always name the exact intent
    it was checked against."""
    brief_id = uuid.uuid4().hex[:12]
    with _connect() as db:
        _ensure_brief_table(db)
        db.execute("INSERT INTO brief VALUES (?,?,?,?,?,?,?)",
                   (brief_id, vendor, filename, raw_ref, content_hash,
                    json.dumps(campaigns), time.time()))
    return brief_id


def latest_brief(vendor: str) -> dict | None:
    """the newest snapshot for this vendor, whole.

    matching needs the entire sheet, not one row: telling a marketer "no row is
    a push campaign called X, did you mean one of these" requires seeing the
    rows that did not match.
    """
    with _connect() as db:
        _ensure_brief_table(db)
        row = db.execute(
            "SELECT * FROM brief WHERE vendor = ? ORDER BY created_at DESC LIMIT 1",
            (vendor,)).fetchone()
    if row is None:
        return None
    return {"brief_id": row["id"], "filename": row["filename"],
            "content_hash": row["content_hash"], "created_at": row["created_at"],
            "campaigns": json.loads(row["campaigns_json"])}


def _ensure_pin_table(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS brief_pin (
            campaign_key TEXT PRIMARY KEY,
            brief_row_key TEXT NOT NULL,
            updated_at REAL NOT NULL
        )""")


def set_brief_pin(campaign_key: str, brief_row_key: str) -> None:
    """a human confirming which sheet row this campaign is.

    stored against the campaign's own key, which is its moengage id where one
    was captured, so the pin survives the campaign being renamed and survives
    the sheet being re-uploaded.
    """
    with _connect() as db:
        _ensure_pin_table(db)
        db.execute("INSERT OR REPLACE INTO brief_pin VALUES (?,?,?)",
                   (campaign_key, brief_row_key, time.time()))


def clear_brief_pin(campaign_key: str) -> None:
    with _connect() as db:
        _ensure_pin_table(db)
        db.execute("DELETE FROM brief_pin WHERE campaign_key = ?", (campaign_key,))


def get_brief_pin(campaign_key: str) -> str:
    with _connect() as db:
        _ensure_pin_table(db)
        row = db.execute(
            "SELECT brief_row_key FROM brief_pin WHERE campaign_key = ?",
            (campaign_key,)).fetchone()
        return row["brief_row_key"] if row else ""


def brief_for_campaign(vendor: str, key: str) -> dict | None:
    """the most recent snapshot that has a row for this campaign.

    newest wins because a re-uploaded sheet is the team correcting the intent.
    a campaign no brief mentions returns None, which the rules report as
    could_not_verify rather than as a pass.
    """
    with _connect() as db:
        _ensure_brief_table(db)
        rows = db.execute(
            "SELECT * FROM brief WHERE vendor = ? ORDER BY created_at DESC", (vendor,),
        ).fetchall()
    for row in rows:
        campaigns = json.loads(row["campaigns_json"])
        if key in campaigns:
            found = dict(campaigns[key])
            found["brief_id"] = row["id"]
            found["content_hash"] = row["content_hash"]
            found["filename"] = row["filename"]
            found["created_at"] = row["created_at"]
            return found
    return None


def list_briefs(limit: int = 20) -> list[dict]:
    with _connect() as db:
        _ensure_brief_table(db)
        rows = db.execute(
            "SELECT * FROM brief ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": r["id"], "vendor": r["vendor"], "filename": r["filename"],
                 "content_hash": r["content_hash"], "created_at": r["created_at"],
                 "campaigns": len(json.loads(r["campaigns_json"]))} for r in rows]


def _ensure_acknowledgement_table(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS acknowledgement (
            campaign_key TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            acknowledged INTEGER NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (campaign_key, rule_id)
        )""")


def set_acknowledgement(campaign_key: str, rule_id: str, acknowledged: bool) -> None:
    """record (or clear) one marketer judgement. last write wins, so ticking a
    box back on is the same operation as ticking it off."""
    with _connect() as db:
        _ensure_acknowledgement_table(db)
        db.execute(
            "INSERT OR REPLACE INTO acknowledgement VALUES (?,?,?,?)",
            (campaign_key, rule_id, int(bool(acknowledged)), time.time()),
        )


def get_acknowledgements(campaign_key: str) -> set[str]:
    """the rule ids marked intentional for this campaign."""
    with _connect() as db:
        _ensure_acknowledgement_table(db)
        rows = db.execute(
            "SELECT rule_id FROM acknowledgement WHERE campaign_key = ? AND acknowledged = 1",
            (campaign_key,),
        ).fetchall()
        return {row["rule_id"] for row in rows}


def _ensure_history_table(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS campaign_history (
            vendor TEXT NOT NULL,
            campaign_id TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            name TEXT NOT NULL,
            channel TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            raw_ref TEXT NOT NULL,
            collected_at REAL NOT NULL,
            PRIMARY KEY (vendor, campaign_id, window_start, window_end)
        )""")


def save_history(records: list[dict]) -> int:
    """upsert collected campaign records; re-collecting a window overwrites it."""
    with _connect() as db:
        _ensure_history_table(db)
        for record in records:
            metrics = dict(record.get("metrics", {}))
            if record.get("failure_reasons"):
                metrics["failure_reasons"] = record["failure_reasons"]
            db.execute(
                "INSERT OR REPLACE INTO campaign_history VALUES (?,?,?,?,?,?,?,?,?)",
                (record["vendor"], record["campaign_id"], record["window_start"],
                 record["window_end"], record.get("name", ""), record.get("channel", ""),
                 json.dumps(metrics), record.get("raw_ref", ""), time.time()),
            )
    return len(records)


def list_history() -> list[dict]:
    with _connect() as db:
        _ensure_history_table(db)
        rows = db.execute(
            "SELECT * FROM campaign_history ORDER BY window_start DESC, campaign_id"
        ).fetchall()
        return [
            {"vendor": r["vendor"], "campaign_id": r["campaign_id"],
             "window_start": r["window_start"], "window_end": r["window_end"],
             "name": r["name"], "channel": r["channel"],
             "metrics": json.loads(r["metrics_json"]), "raw_ref": r["raw_ref"]}
            for r in rows
        ]


def save_capture(filename: str, vendor: str, raw_ref: str, extracted: dict) -> str:
    capture_id = uuid.uuid4().hex[:12]
    with _connect() as db:
        db.execute(
            "INSERT INTO capture VALUES (?,?,?,?,?,?,?)",
            (capture_id, filename, vendor, raw_ref, int(extracted.get("matched", False)),
             json.dumps(extracted.get("fields", {})), time.time()),
        )
    return capture_id


def save_check_run(capture_id: str, verdict: dict) -> str:
    run_id = uuid.uuid4().hex[:12]
    with _connect() as db:
        db.execute(
            "INSERT INTO check_run VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, capture_id, verdict["verdict"], verdict["rulepack_version"],
             verdict["duration_ms"], verdict["checks_run"],
             json.dumps(verdict["findings"]), json.dumps(verdict["not_verified"]), time.time()),
        )
    return run_id


def get_run(run_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(
            """SELECT r.*, c.filename, c.vendor, c.matched, c.fields_json
               FROM check_run r JOIN capture c ON c.id = r.capture_id
               WHERE r.id = ?""", (run_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"], "capture_id": row["capture_id"],
            "verdict": row["verdict"], "rulepack_version": row["rulepack_version"],
            "duration_ms": row["duration_ms"], "checks_run": row["checks_run"],
            "findings": json.loads(row["findings_json"]),
            "not_verified": json.loads(row["not_verified_json"]),
            "created_at": row["created_at"],
            "filename": row["filename"], "vendor": row["vendor"],
            "matched": bool(row["matched"]), "fields": json.loads(row["fields_json"]),
        }


def list_runs(limit: int = 100) -> list[dict]:
    with _connect() as db:
        rows = db.execute(
            """SELECT r.id, r.verdict, r.checks_run, r.created_at,
                      c.filename, c.vendor, c.fields_json
               FROM check_run r JOIN capture c ON c.id = r.capture_id
               ORDER BY r.created_at DESC LIMIT ?""", (limit,),
        ).fetchall()
        out = []
        for row in rows:
            fields = json.loads(row["fields_json"])
            out.append({
                "id": row["id"], "verdict": row["verdict"], "checks_run": row["checks_run"],
                "created_at": row["created_at"], "filename": row["filename"],
                "vendor": row["vendor"],
                "campaign_name": fields.get("campaign_name", ""),
                "channel": fields.get("channel", ""),
            })
        return out
