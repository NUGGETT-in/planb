"""
name/channel enrichment for collected history, via moengage's documented
campaigns/search api (POST /core-services/v1/campaigns/search - the "get
campaign details" api family, MOE-APPKEY + basic auth like the stats api).

verified live: the response is a bare json list; each entry carries campaign_id,
channel, status, sent_time, basic_details.name, and delivery_controls (bypass_dnd,
ignore_frequency_capping) - metadata the stats api does not return.

collector rules apply here too: raw archived before parsing, and this endpoint's
rate budget is small (observed x-ratelimit-remaining: 9 on the first call), so
pages are fetched sparingly and a 429 stops cleanly with what was already fetched.
"""

import uuid

import httpx

from app.collector import _TIMEOUT, _archive_raw, _host


# the channel enum this endpoint accepts, probed live: WHATSAPP, CONNECTED_APPS
# and their spelling variants are all rejected with http 400, and the unfiltered
# search returns only a push/sms slice. whatsapp and connected-app campaigns are
# simply not exposed here - their records keep the honest "channel not yet
# resolved" treatment downstream.
SEARCHABLE_CHANNELS = ("PUSH", "SMS", "EMAIL")


def fetch_campaign_directory(
    workspace_id: str, api_key: str, data_center: str,
    channels: tuple = SEARCHABLE_CHANNELS, limit: int = 15, max_pages: int = 20,
) -> dict:
    """page through campaigns/search per channel and return {ok, directory, pages,
    detail}. directory maps campaign_id -> {name, channel, status, delivery_type,
    sent_time, delivery_controls}. limit is capped at 15 by the api."""
    url = f"{_host(data_center)}/core-services/v1/campaigns/search"
    headers = {"MOE-APPKEY": workspace_id, "Content-Type": "application/json"}
    auth = (workspace_id, api_key)

    directory: dict[str, dict] = {}
    pages = 0

    with httpx.Client(timeout=_TIMEOUT) as client:
        page_plan = [(channel, page) for channel in channels
                     for page in range(1, max_pages + 1)]
        skip_channel = None
        for channel, page in page_plan:
            if channel == skip_channel:
                continue
            body = {"request_id": uuid.uuid4().hex, "limit": limit, "page": page,
                    "campaign_fields": {"channels": [channel]}}
            try:
                response = client.post(url, json=body, headers=headers, auth=auth)
            except httpx.HTTPError as error:
                return {"ok": bool(directory), "directory": directory, "pages": pages,
                        "detail": f"could not reach the campaigns api: {str(error)[:200]}"}

            if response.status_code in (401, 403):
                return {"ok": False, "directory": directory, "pages": pages,
                        "detail": "moengage rejected these keys for the campaigns api."}
            if response.status_code == 429:
                return {"ok": bool(directory), "directory": directory, "pages": pages,
                        "detail": "campaigns api rate limit reached; keeping the "
                                  f"{len(directory)} campaigns already fetched."}
            if response.status_code >= 400:
                return {"ok": bool(directory), "directory": directory, "pages": pages,
                        "detail": f"campaigns api answered http {response.status_code}: "
                                  f"{response.text[:300]}"}

            payload = response.json() if response.text else []
            _archive_raw("moengage_search", payload)  # raw before parse, always
            pages += 1

            entries = payload if isinstance(payload, list) else []
            for entry in entries:
                campaign_id = str(entry.get("campaign_id") or "")
                if not campaign_id:
                    continue
                directory[campaign_id] = {
                    "name": (entry.get("basic_details") or {}).get("name", ""),
                    "channel": str(entry.get("channel") or "").lower(),
                    "status": entry.get("status", ""),
                    "delivery_type": entry.get("campaign_delivery_type", ""),
                    "sent_time": entry.get("sent_time", ""),
                    "delivery_controls": entry.get("delivery_controls") or {},
                }

            if len(entries) < limit:
                skip_channel = channel  # this channel is exhausted; next channel

    return {"ok": True, "directory": directory, "pages": pages,
            "detail": f"fetched {len(directory)} campaigns across {pages} page(s)."}


def enrich_records(records: list[dict], directory: dict) -> int:
    """fill empty name/channel on collected records from the directory, in place.
    returns how many records were enriched. never overwrites a value the stats
    api did provide."""
    enriched = 0
    for record in records:
        meta = directory.get(record.get("campaign_id", ""))
        if not meta:
            continue
        changed = False
        if not record.get("name") and meta["name"]:
            record["name"] = meta["name"]
            changed = True
        if not record.get("channel") and meta["channel"]:
            record["channel"] = meta["channel"]
            changed = True
        if changed:
            enriched += 1
    return enriched
