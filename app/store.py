"""
storage: every capture and every check run, kept.

postgres, via app.db.scoped_connection - the swap the old docstring here named
as the production plan. every function below takes the connection and the
org_id explicitly rather than reaching for a global: org_id is never optional
and never inferred, because a forgotten filter here is a customer seeing
another customer's campaigns. row level security (see the migration in
supabase/migrations/) is the real backstop if a filter is ever forgotten
anyway, but that is defense in depth, not a reason to skip the filter.

the shapes mirror the build plan's data model: capture and check_run, plus
brief (a snapshot of what a campaign was asked to be) and acknowledgement,
which records a marketer marking a finding intentional. that table is the
only one holding a human judgement rather than a machine result, and it is
deliberately separate from check_run so a stored verdict is never edited by
one.
"""

import uuid as _uuid

from psycopg import Connection
from psycopg.types.json import Jsonb


def _looks_like_uuid(value: str) -> bool:
    """postgres's uuid columns are typed and reject a malformed id outright,
    where sqlite's untyped TEXT primary key just matched zero rows. run_id is
    the one id that reaches store.py straight from a url or form field, so it
    is the one place that gap needs closing - a stale or hand-typed link
    should read as "no such run", never as a 500."""
    try:
        _uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def save_brief(conn: Connection, org_id: str, user_id: str, vendor: str, filename: str,
               raw_ref: str, content_hash: str, campaigns: dict,
               source: str = "upload", source_url: str = "") -> str:
    """store one snapshot of a brief. snapshots are never updated in place: an
    edited sheet is a new brief, so a verdict can always name the exact intent
    it was checked against.

    `source` is just provenance ("upload" or "drive_link") for the briefs page
    to display - it plays no part in matching or comparison, which read the
    same `campaigns` shape either way."""
    row = conn.execute(
        """INSERT INTO brief (org_id, created_by, vendor, filename, raw_ref, content_hash,
                              campaigns, source, source_url)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (org_id, user_id, vendor, filename, raw_ref, content_hash, Jsonb(campaigns),
         source, source_url),
    ).fetchone()
    return str(row["id"])


def latest_brief(conn: Connection, org_id: str, vendor: str) -> dict | None:
    """the newest snapshot for this vendor, whole.

    matching needs the entire sheet, not one row: telling a marketer "no row is
    a push campaign called X, did you mean one of these" requires seeing the
    rows that did not match.
    """
    row = conn.execute(
        """SELECT * FROM brief WHERE org_id = %s AND vendor = %s
           ORDER BY created_at DESC LIMIT 1""",
        (org_id, vendor),
    ).fetchone()
    if row is None:
        return None
    return {"brief_id": str(row["id"]), "filename": row["filename"],
            "content_hash": row["content_hash"], "created_at": row["created_at"].timestamp(),
            "campaigns": row["campaigns"], "source": row["source"],
            "source_url": row["source_url"]}


def set_brief_pin(conn: Connection, org_id: str, campaign_key: str, brief_row_key: str) -> None:
    """a human confirming which sheet row this campaign is.

    stored against the campaign's own key, which is its moengage id where one
    was captured, so the pin survives the campaign being renamed and survives
    the sheet being re-uploaded.
    """
    conn.execute(
        """INSERT INTO brief_pin (org_id, campaign_key, brief_row_key)
           VALUES (%s,%s,%s)
           ON CONFLICT (org_id, campaign_key)
           DO UPDATE SET brief_row_key = excluded.brief_row_key, updated_at = now()""",
        (org_id, campaign_key, brief_row_key),
    )


def clear_brief_pin(conn: Connection, org_id: str, campaign_key: str) -> None:
    conn.execute(
        "DELETE FROM brief_pin WHERE org_id = %s AND campaign_key = %s",
        (org_id, campaign_key),
    )


def get_brief_pin(conn: Connection, org_id: str, campaign_key: str) -> str:
    row = conn.execute(
        "SELECT brief_row_key FROM brief_pin WHERE org_id = %s AND campaign_key = %s",
        (org_id, campaign_key),
    ).fetchone()
    return row["brief_row_key"] if row else ""


def brief_for_campaign(conn: Connection, org_id: str, vendor: str, key: str) -> dict | None:
    """the most recent snapshot that has a row for this campaign.

    newest wins because a re-uploaded sheet is the team correcting the intent.
    a campaign no brief mentions returns None, which the rules report as
    could_not_verify rather than as a pass.
    """
    rows = conn.execute(
        "SELECT * FROM brief WHERE org_id = %s AND vendor = %s ORDER BY created_at DESC",
        (org_id, vendor),
    ).fetchall()
    for row in rows:
        campaigns = row["campaigns"]
        if key in campaigns:
            found = dict(campaigns[key])
            found["brief_id"] = str(row["id"])
            found["content_hash"] = row["content_hash"]
            found["filename"] = row["filename"]
            found["created_at"] = row["created_at"].timestamp()
            return found
    return None


def list_briefs(conn: Connection, org_id: str, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM brief WHERE org_id = %s ORDER BY created_at DESC LIMIT %s",
        (org_id, limit),
    ).fetchall()
    return [{"id": str(r["id"]), "vendor": r["vendor"], "filename": r["filename"],
             "content_hash": r["content_hash"], "created_at": r["created_at"].timestamp(),
             "campaigns": len(r["campaigns"]), "source": r["source"],
             "source_url": r["source_url"]} for r in rows]


def set_acknowledgement(conn: Connection, org_id: str, user_id: str, campaign_key: str,
                        rule_id: str, acknowledged: bool) -> None:
    """record (or clear) one marketer judgement. last write wins, so ticking a
    box back on is the same operation as ticking it off."""
    conn.execute(
        """INSERT INTO acknowledgement (org_id, campaign_key, rule_id, acknowledged, updated_by)
           VALUES (%s,%s,%s,%s,%s)
           ON CONFLICT (org_id, campaign_key, rule_id)
           DO UPDATE SET acknowledged = excluded.acknowledged, updated_by = excluded.updated_by,
                         updated_at = now()""",
        (org_id, campaign_key, rule_id, bool(acknowledged), user_id),
    )


def get_acknowledgements(conn: Connection, org_id: str, campaign_key: str) -> set[str]:
    """the rule ids marked intentional for this campaign."""
    rows = conn.execute(
        """SELECT rule_id FROM acknowledgement
           WHERE org_id = %s AND campaign_key = %s AND acknowledged = true""",
        (org_id, campaign_key),
    ).fetchall()
    return {row["rule_id"] for row in rows}


def save_history(conn: Connection, org_id: str, records: list[dict]) -> int:
    """upsert collected campaign records; re-collecting a window overwrites it."""
    for record in records:
        metrics = dict(record.get("metrics", {}))
        if record.get("failure_reasons"):
            metrics["failure_reasons"] = record["failure_reasons"]
        conn.execute(
            """INSERT INTO campaign_history
                   (org_id, vendor, campaign_id, window_start, window_end, name, channel,
                    metrics, raw_ref)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (org_id, vendor, campaign_id, window_start, window_end)
               DO UPDATE SET name = excluded.name, channel = excluded.channel,
                             metrics = excluded.metrics, raw_ref = excluded.raw_ref,
                             collected_at = now()""",
            (org_id, record["vendor"], record["campaign_id"], record["window_start"],
             record["window_end"], record.get("name", ""), record.get("channel", ""),
             Jsonb(metrics), record.get("raw_ref", "")),
        )
    return len(records)


def list_history(conn: Connection, org_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM campaign_history WHERE org_id = %s
           ORDER BY window_start DESC, campaign_id""",
        (org_id,),
    ).fetchall()
    return [
        {"vendor": r["vendor"], "campaign_id": r["campaign_id"],
         "window_start": r["window_start"], "window_end": r["window_end"],
         "name": r["name"], "channel": r["channel"],
         "metrics": r["metrics"], "raw_ref": r["raw_ref"]}
        for r in rows
    ]


def save_capture(conn: Connection, org_id: str, user_id: str, filename: str, vendor: str,
                 raw_ref: str, extracted: dict) -> str:
    row = conn.execute(
        """INSERT INTO capture (org_id, created_by, filename, vendor, raw_ref, matched, fields)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (org_id, user_id, filename, vendor, raw_ref, bool(extracted.get("matched", False)),
         Jsonb(extracted.get("fields", {}))),
    ).fetchone()
    return str(row["id"])


def save_check_run(conn: Connection, org_id: str, capture_id: str, verdict: dict) -> str:
    row = conn.execute(
        """INSERT INTO check_run
               (org_id, capture_id, verdict, rulepack_version, duration_ms, checks_run,
                findings, not_verified, context)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (org_id, capture_id, verdict["verdict"], verdict["rulepack_version"],
         verdict["duration_ms"], verdict["checks_run"], Jsonb(verdict["findings"]),
         Jsonb(verdict["not_verified"]), Jsonb(verdict.get("context", {}))),
    ).fetchone()
    return str(row["id"])


def get_run(conn: Connection, org_id: str, run_id: str) -> dict | None:
    if not _looks_like_uuid(run_id):
        return None
    row = conn.execute(
        """SELECT r.*, c.filename, c.vendor, c.matched, c.fields
           FROM check_run r JOIN capture c ON c.id = r.capture_id
           WHERE r.org_id = %s AND r.id = %s""", (org_id, run_id),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": str(row["id"]), "capture_id": str(row["capture_id"]),
        "verdict": row["verdict"], "rulepack_version": row["rulepack_version"],
        "duration_ms": row["duration_ms"], "checks_run": row["checks_run"],
        "findings": row["findings"], "not_verified": row["not_verified"],
        "created_at": row["created_at"].timestamp(),
        "filename": row["filename"], "vendor": row["vendor"],
        "matched": bool(row["matched"]), "fields": row["fields"],
        "context": row.get("context", {}),
    }


def list_runs(conn: Connection, org_id: str, limit: int = 100, *, query: str = "",
              channel: str = "", verdict: str = "", offset: int = 0) -> list[dict]:
    rows = conn.execute(
        """SELECT r.id, r.verdict, r.checks_run, r.created_at,
                  c.filename, c.vendor, c.fields
           FROM check_run r JOIN capture c ON c.id = r.capture_id
           WHERE r.org_id = %s
             AND (%s = '' OR COALESCE(c.fields->>'campaign_name', c.filename) ILIKE %s)
             AND (%s = '' OR c.fields->>'channel' = %s)
             AND (%s = '' OR r.verdict = %s)
           ORDER BY r.created_at DESC, r.id DESC LIMIT %s OFFSET %s""",
        (org_id, query, '%' + query + '%', channel, channel, verdict, verdict, min(limit, 501), max(0, offset)),
    ).fetchall()
    out = []
    for row in rows:
        fields = row["fields"]
        out.append({
            "id": str(row["id"]), "verdict": row["verdict"], "checks_run": row["checks_run"],
            "created_at": row["created_at"].timestamp(), "filename": row["filename"],
            "vendor": row["vendor"],
            "campaign_name": fields.get("campaign_name", ""),
            "channel": fields.get("channel", ""),
        })
    return out
