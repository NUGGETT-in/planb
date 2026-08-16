"""
campaign report ingestion: the documented download side of moengage's report
export (GET /campaign_reports/rest_api/{app_id}/{filename}, Signature header =
sha256("app_id|filename|secret_key")).

this is the only documented route to whatsapp and connected-app campaign
metadata - the campaigns/search api rejects those channels outright. the flow
fits the capture rule exactly: a human creates the export in the dashboard
(reports > campaigns > new report, delivery "rest api"), and we fetch the file
they created. reports expire 7 days after generation; ranges cap at 90 days.

the archive is kept byte-for-byte before parsing (raw before parse, always).
the csv inside varies with the export options chosen, so header matching is
tolerant: names are normalised and looked up against known aliases.
"""

import csv
import gzip
import hashlib
import io
import time
import uuid
import zipfile

import httpx

from app.collector import RAW_DIR, _TIMEOUT, _host

# normalised header -> canonical field. the dashboard lets the exporter pick
# columns, so any subset may appear; campaign_id + one of name/channel is enough.
_HEADER_ALIASES = {
    "campaign_id": "campaign_id", "campaign id": "campaign_id", "id": "campaign_id",
    "campaign_name": "name", "campaign name": "name", "name": "name",
    "channel": "channel", "campaign_type": "channel", "campaign type": "channel",
    "campaign_channel": "channel", "campaign channel": "channel",
    "status": "status", "campaign status": "status",
}


def signature(app_id: str, filename: str, secret_key: str) -> str:
    """the documented Signature header: sha256 of app_id|filename|secret_key."""
    material = f"{app_id}|{filename}|{secret_key}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _archive_raw_bytes(filename: str, payload: bytes) -> str:
    RAW_DIR.mkdir(exist_ok=True)
    name = f"moengage_report_{int(time.time())}_{uuid.uuid4().hex[:8]}_{filename}"
    (RAW_DIR / name).write_bytes(payload)
    return name


def _decompress(payload: bytes) -> list[bytes]:
    """the api answers application/gzip but the dashboard names files .zip;
    handle both, and fall back to treating the payload as a plain csv."""
    if payload[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            return [archive.read(member) for member in archive.namelist()
                    if not member.endswith("/")]
    if payload[:2] == b"\x1f\x8b":
        return [gzip.decompress(payload)]
    return [payload]


def _parse_rows(text: str) -> list[dict]:
    """csv rows with normalised, alias-mapped headers. unknown columns are kept
    under their normalised name so nothing the exporter chose is dropped."""
    reader = csv.reader(io.StringIO(text))
    try:
        raw_header = next(reader)
    except StopIteration:
        return []
    normalised = [h.strip().lower().lstrip("﻿") for h in raw_header]
    fields = [_HEADER_ALIASES.get(h, h.replace(" ", "_")) for h in normalised]
    rows = []
    for values in reader:
        if not any(v.strip() for v in values):
            continue
        rows.append({field: value.strip() for field, value in zip(fields, values)})
    return rows


def directory_from_rows(rows: list[dict]) -> dict:
    """report rows -> the same directory shape campaigns/search produces, so
    enrich_records works unchanged on either source."""
    directory: dict[str, dict] = {}
    for row in rows:
        campaign_id = row.get("campaign_id", "")
        if not campaign_id:
            continue
        directory[campaign_id] = {
            "name": row.get("name", ""),
            "channel": row.get("channel", "").lower(),
            "status": row.get("status", ""),
            "delivery_type": row.get("delivery_type", ""),
            "sent_time": row.get("sent_time", ""),
            "delivery_controls": {},
        }
    return directory


def ingest_report_bytes(filename: str, payload: bytes) -> dict:
    """parse a report file the team already has in hand (email-delivered exports
    can't be fetched through the rest api - moengage serves a report only through
    the channel it was created with). same contract as download_campaign_report."""
    raw_ref = _archive_raw_bytes(filename, payload)  # raw before parse, always
    rows: list[dict] = []
    try:
        for member in _decompress(payload):
            rows.extend(_parse_rows(member.decode("utf-8-sig", errors="replace")))
    except (zipfile.BadZipFile, gzip.BadGzipFile, OSError) as error:
        return {"ok": False, "rows": [], "raw_ref": raw_ref,
                "detail": f"could not unpack the file: {str(error)[:200]}. "
                          "the raw archive is kept for reprocessing."}
    return {"ok": True, "rows": rows, "raw_ref": raw_ref,
            "detail": f"report '{filename}': {len(rows)} campaign rows."}


def download_campaign_report(
    workspace_id: str, api_key: str, data_center: str, filename: str,
) -> dict:
    """fetch a report the team already created in the dashboard.
    returns {ok, rows, raw_ref, detail}."""
    url = f"{_host(data_center)}/campaign_reports/rest_api/{workspace_id}/{filename}"
    headers = {"Signature": signature(workspace_id, filename, api_key)}

    with httpx.Client(timeout=_TIMEOUT) as client:
        try:
            response = client.get(url, headers=headers)
        except httpx.HTTPError as error:
            return {"ok": False, "rows": [], "raw_ref": "",
                    "detail": f"could not reach the report api: {str(error)[:200]}"}

    if response.status_code == 401:
        return {"ok": False, "rows": [], "raw_ref": "",
                "detail": "the report api rejected the signature. the filename must match "
                          "the generated report exactly (report name + _YYYYMMDD + extension)."}
    if response.status_code == 400:
        return {"ok": False, "rows": [], "raw_ref": "",
                "detail": f"the report api answered http 400 - usually a wrong or expired "
                          f"filename (reports expire 7 days after generation): "
                          f"{response.text[:200]}"}
    if response.status_code >= 400:
        return {"ok": False, "rows": [], "raw_ref": "",
                "detail": f"the report api answered http {response.status_code}: "
                          f"{response.text[:200]}"}

    raw_ref = _archive_raw_bytes(filename, response.content)  # raw before parse
    rows: list[dict] = []
    try:
        for member in _decompress(response.content):
            rows.extend(_parse_rows(member.decode("utf-8-sig", errors="replace")))
    except (zipfile.BadZipFile, gzip.BadGzipFile, OSError) as error:
        return {"ok": False, "rows": [], "raw_ref": raw_ref,
                "detail": f"downloaded the file but could not unpack it: {str(error)[:200]}. "
                          "the raw archive is kept for reprocessing."}

    return {"ok": True, "rows": rows, "raw_ref": raw_ref,
            "detail": f"report '{filename}': {len(rows)} campaign rows."}
