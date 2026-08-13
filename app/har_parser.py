"""
har parsing: turn a browser's HAR export into the list of api responses the page
received. HAR is a standard format (json with log.entries), so this module is
vendor-agnostic; deciding which responses matter is the extraction ruleset's job.

the raw file is kept exactly as received by the caller (raw-before-parse rule);
this module only reads.
"""

import base64
import json
from dataclasses import dataclass, field


@dataclass
class CapturedResponse:
    """one request/response pair the page made, with the response body parsed as
    json when it is json."""
    url: str
    method: str
    status: int
    mime_type: str
    body_json: dict | list | None = None
    body_size: int = 0


@dataclass
class HarCapture:
    """everything useful pulled from one HAR file."""
    page_urls: list[str] = field(default_factory=list)
    responses: list[CapturedResponse] = field(default_factory=list)

    def json_responses(self, host_contains: str = "") -> list[CapturedResponse]:
        """the json api responses, optionally filtered to a vendor's host."""
        return [
            r for r in self.responses
            if r.body_json is not None and host_contains.lower() in r.url.lower()
        ]


def parse_har(data: bytes) -> HarCapture:
    """parse a HAR file's bytes. raises ValueError with a plain explanation when
    the file is not a HAR."""
    try:
        document = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("that file is not readable as a HAR. save it from the browser's "
                         "network tab with 'save all as HAR with content'.")

    log = document.get("log")
    if not isinstance(log, dict) or "entries" not in log:
        raise ValueError("that json is not a HAR (no log.entries). save it from the "
                         "browser's network tab.")

    capture = HarCapture()
    for page in log.get("pages", []) or []:
        title = page.get("title", "")
        if title.startswith("http"):
            capture.page_urls.append(title)

    for entry in log.get("entries", []) or []:
        request = entry.get("request", {}) or {}
        response = entry.get("response", {}) or {}
        content = response.get("content", {}) or {}
        mime = str(content.get("mimeType", ""))
        body_json = None
        text = content.get("text")
        if text and "json" in mime.lower():
            raw_text = text
            if content.get("encoding") == "base64":
                try:
                    raw_text = base64.b64decode(text).decode("utf-8", errors="replace")
                except Exception:  # noqa: BLE001
                    raw_text = ""
            try:
                body_json = json.loads(raw_text) if raw_text else None
            except json.JSONDecodeError:
                body_json = None
        capture.responses.append(
            CapturedResponse(
                url=str(request.get("url", "")),
                method=str(request.get("method", "")),
                status=int(response.get("status", 0) or 0),
                mime_type=mime,
                body_json=body_json,
                body_size=int(content.get("size", 0) or 0),
            )
        )
    return capture
