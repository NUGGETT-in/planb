"""
the historical collector: pull what a customer actually sent, through documented
read-only apis. this is the audit's data source and, later, the ledger's.

moengage: POST https://api-{dc}.moengage.com/core-services/v1/campaign-stats
(documented in their stats-report api guide). auth is the MOE-APPKEY header plus
basic auth (workspace id, api key) - the same family as their other core-services
apis. windows are capped at 30 days and pages at 10 campaigns; rate limit 100/min.

two collector rules from the build plan, applied from day one:
- the raw response is archived before any parsing.
- the response's exact nesting (platform > locale > variation) can vary, so the
  normaliser walks defensively and sums the known metric keys; a parsing gap is
  fixable later by reprocessing the raw archive.
"""

import json
import time
import uuid
from pathlib import Path

import httpx

from app.deployment import storage_path

RAW_DIR = storage_path("raw_collect")
_TIMEOUT = httpx.Timeout(60.0, connect=10.0)

# the metric keys we aggregate when found (documented response vocabulary).
METRIC_KEYS = ("attempted", "sent", "failed", "delivered", "impression", "click",
               "opened", "read", "unsubscribe", "conversions")


def _host(data_center: str) -> str:
    value = (data_center or "").strip().lower()
    if value.startswith("http"):
        return value.rstrip("/")
    digits = "".join(c for c in value if c.isdigit()) or "1"
    return f"https://api-{int(digits):02d}.moengage.com"


def _archive_raw(vendor: str, payload: dict) -> str:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{vendor}_{int(time.time())}_{uuid.uuid4().hex[:8]}.json"
    (RAW_DIR / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return name


def _sum_metrics(node, totals: dict) -> None:
    """walk any nesting (platform > locale > variation or flatter) and add up the
    known metric keys wherever they appear as numbers."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in METRIC_KEYS and isinstance(value, (int, float)):
                totals[key] = totals.get(key, 0) + int(value)
            else:
                _sum_metrics(value, totals)
    elif isinstance(node, list):
        for item in node:
            _sum_metrics(item, totals)


def _collect_failure_reasons(node, reasons: dict) -> None:
    """merge every failure_breakdown dict found anywhere in the nesting."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "failure_breakdown" and isinstance(value, dict):
                for reason, count in value.items():
                    if isinstance(count, (int, float)):
                        reasons[reason] = reasons.get(reason, 0) + int(count)
            else:
                _collect_failure_reasons(value, reasons)
    elif isinstance(node, list):
        for item in node:
            _collect_failure_reasons(item, reasons)


def _find_name_and_channel(node) -> tuple[str, str]:
    """best-effort campaign name and channel from whatever metadata keys appear."""
    name, channel = "", ""
    if isinstance(node, dict):
        for key, value in node.items():
            lowered = key.lower()
            if not name and lowered in ("campaign_name", "name") and isinstance(value, str):
                name = value
            if not channel and lowered in ("channel", "campaign_type", "campaign_channel") and isinstance(value, str):
                channel = value
            if isinstance(value, (dict, list)):
                deeper_name, deeper_channel = _find_name_and_channel(value)
                name = name or deeper_name
                channel = channel or deeper_channel
    elif isinstance(node, list):
        for item in node:
            deeper_name, deeper_channel = _find_name_and_channel(item)
            name = name or deeper_name
            channel = channel or deeper_channel
    return name, channel


def records_from_stats_payload(payload: dict, start_date: str, end_date: str,
                               raw_ref: str = "") -> list[dict]:
    """one stats response -> the records we store. no network, no side effects.

    pulled out of the fetch loop below so that a payload read back off disk
    goes through exactly the same normalisation as one just off the wire.
    every response is archived before it is parsed (the raw-before-parse rule),
    which only pays off if the archive can actually be replayed - and a second
    copy of this arithmetic living in a script is how the replay quietly stops
    matching the real thing.
    """
    records = []
    for campaign_id, campaign_node in (payload.get("data") or {}).items():
        totals: dict = {}
        reasons: dict = {}
        _sum_metrics(campaign_node, totals)
        _collect_failure_reasons(campaign_node, reasons)
        name, channel = _find_name_and_channel(campaign_node)
        records.append({
            "vendor": "moengage", "campaign_id": str(campaign_id),
            "name": name, "channel": channel.lower(),
            "window_start": start_date, "window_end": end_date,
            "metrics": totals, "failure_reasons": reasons, "raw_ref": raw_ref,
        })
    return records


def collect_moengage_stats(
    workspace_id: str, api_key: str, data_center: str,
    start_date: str, end_date: str, max_pages: int = 50,
) -> dict:
    """pull campaign stats for a window. returns {ok, records, pages, raw_refs, detail}.
    each record: {vendor, campaign_id, name, channel, window_start, window_end,
    metrics: {...}, raw_ref}."""
    url = f"{_host(data_center)}/core-services/v1/campaign-stats"
    headers = {"MOE-APPKEY": workspace_id, "Content-Type": "application/json"}
    auth = (workspace_id, api_key)

    records, raw_refs = [], []
    limit = 10  # documented page size
    offset, pages = 0, 0

    with httpx.Client(timeout=_TIMEOUT) as client:
        while pages < max_pages:
            body = {
                "request_id": uuid.uuid4().hex,
                "start_date": start_date,
                "end_date": end_date,
                "attribution_type": "TOTAL_CONVERSIONS",
                "metric_type": "TOTAL",
                "offset": offset,
                "limit": limit,
            }
            try:
                response = client.post(url, json=body, headers=headers, auth=auth)
            except httpx.HTTPError as error:
                return {"ok": False, "records": records, "pages": pages, "raw_refs": raw_refs,
                        "detail": f"could not reach moengage's stats api: {str(error)[:200]}"}

            if response.status_code in (401, 403):
                return {"ok": False, "records": records, "pages": pages, "raw_refs": raw_refs,
                        "detail": "moengage rejected these keys for the stats api. check the workspace "
                                  "id and api key; some accounts issue separate report-api keys."}
            if response.status_code == 429:
                return {"ok": False, "records": records, "pages": pages, "raw_refs": raw_refs,
                        "detail": "moengage's stats rate limit reached (100 calls per minute). "
                                  "retry in a minute; already-collected pages are kept."}
            if response.status_code >= 400:
                return {"ok": False, "records": records, "pages": pages, "raw_refs": raw_refs,
                        "detail": f"moengage's stats api answered http {response.status_code}: "
                                  f"{response.text[:300]}"}

            payload = response.json() if response.text else {}
            raw_ref = _archive_raw("moengage", payload)  # raw before parse, always
            raw_refs.append(raw_ref)
            pages += 1

            records.extend(records_from_stats_payload(payload, start_date, end_date, raw_ref))

            # offset is a record offset, not a page number: verified live, offset+1
            # just slides the window by one campaign. advance by the page size, and
            # walk the whole declared range - the live api returns empty pages
            # mid-range for some campaign types, so an empty page is not the end.
            offset += limit
            total_campaigns = int(payload.get("total_campaigns") or 0)
            total_pages = int(payload.get("total_pages") or 1)
            known_end = total_campaigns or total_pages * limit
            if offset >= known_end:
                break

    return {"ok": True, "records": records, "pages": pages, "raw_refs": raw_refs,
            "detail": f"collected {len(records)} campaigns across {pages} page(s)."}
