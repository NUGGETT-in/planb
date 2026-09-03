"""
a brief sheet as a pasted google sheets link, instead of a file.

no oauth, no google cloud project, no token to store or revoke. the access
model is the sheet's own sharing setting: a human sets it to "anyone with the
link - viewer" (or leaves it fully public) and pastes the url. turning that
sharing setting back off is the human's one control, in the same place they
made it - google sheets' own share dialog - which is the same "revocable from
the same control" property capture arming has, just living on google's side
of the fence instead of ours.

this only ever GETs a url we build ourselves from an extracted sheet id, never
the url the human pasted verbatim - so a pasted value can only ever select
which google sheet we ask for, never which host we talk to.

the fetch happens once, on the human's own click ("load this sheet"), the same
per-run action an upload already is. nothing here polls or watches a sheet for
changes: re-checking a campaign later means clicking that button again, which
makes a new immutable snapshot exactly like a re-upload would.
"""

import re

import httpx

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)

# a bare id (what "share > copy link" gives you if you strip the boilerplate)
# is 25-60 url-safe characters. a full link carries the same id between
# /d/ and the next /.
_ID_IN_URL = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")
_BARE_ID = re.compile(r"^[a-zA-Z0-9_-]{20,}$")


def extract_sheet_id(url_or_id: str) -> str | None:
    """a pasted google sheets link or bare id -> the sheet id, or None.

    deliberately narrow: this is a lookup key, not a url we fetch. everything
    else about reaching the sheet - host, path, query - is ours to construct,
    which is what keeps a pasted value from ever choosing where we send a
    request.
    """
    text = (url_or_id or "").strip()
    if not text:
        return None
    match = _ID_IN_URL.search(text)
    if match:
        return match.group(1)
    if "://" in text or "/" in text:
        return None  # a link we don't recognise as a google sheets url
    return text if _BARE_ID.match(text) else None


def fetch_sheet_bytes(sheet_id: str) -> dict:
    """-> {ok, payload, detail}. never raises.

    google sheets will export a live spreadsheet as a real xlsx over a plain
    GET when it is shared "anyone with the link - viewer" or public - no
    token, no header, nothing to authenticate. a sheet that is not shared that
    way answers with an html "you need access" page instead of a 403 in most
    cases, so the content-type is checked rather than trusted from the status
    code alone.
    """
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"
    with httpx.Client(timeout=_TIMEOUT, follow_redirects=True) as client:
        try:
            response = client.get(url)
        except httpx.HTTPError as error:
            return {"ok": False, "payload": b"",
                    "detail": f"could not reach google sheets: {str(error)[:200]}"}

    if response.status_code in (401, 403, 404):
        return {"ok": False, "payload": b"",
                "detail": "that link is not viewable. in google sheets, share it as "
                          "'anyone with the link - viewer' and paste the link again."}
    if response.status_code >= 400:
        return {"ok": False, "payload": b"",
                "detail": f"google sheets answered http {response.status_code}."}

    content_type = response.headers.get("content-type", "")
    looks_like_xlsx = "spreadsheetml" in content_type or response.content[:4] == b"PK\x03\x04"
    if not looks_like_xlsx:
        return {"ok": False, "payload": b"",
                "detail": "that link did not return a spreadsheet - either it needs "
                          "'anyone with the link - viewer' access, or it isn't a "
                          "google sheets link."}

    return {"ok": True, "payload": response.content, "detail": ""}
