"""brief_drive: turning a pasted google sheets link into xlsx bytes, with no
oauth involved. the id extraction is a lookup key, never a url we fetch -
these tests pin that a pasted value can only select which sheet, never where
the request goes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import brief_drive  # noqa: E402

SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AB"


# ------------------------------------------------------------- id extraction

def test_extracts_id_from_a_normal_edit_link():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0"
    assert brief_drive.extract_sheet_id(url) == SHEET_ID


def test_extracts_id_from_a_share_copy_link():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?usp=sharing"
    assert brief_drive.extract_sheet_id(url) == SHEET_ID


def test_extracts_id_from_a_view_only_link():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/view"
    assert brief_drive.extract_sheet_id(url) == SHEET_ID


def test_accepts_a_bare_id_pasted_without_the_url():
    assert brief_drive.extract_sheet_id(SHEET_ID) == SHEET_ID


def test_rejects_an_unrelated_url():
    assert brief_drive.extract_sheet_id("https://example.com/not-a-sheet") is None


def test_rejects_a_short_string_that_is_not_an_id():
    assert brief_drive.extract_sheet_id("hello") is None


def test_rejects_empty_input():
    assert brief_drive.extract_sheet_id("") is None
    assert brief_drive.extract_sheet_id(None) is None


def test_a_pasted_url_never_changes_which_host_is_fetched():
    """the id is a lookup key, not a url we make a request to - a malicious
    pasted value can only select a sheet id, never redirect the request
    fetch_sheet_bytes makes to some other host."""
    tricky = "https://docs.google.com/spreadsheets/d/" + SHEET_ID + \
             "@evil.example.com/edit"
    extracted = brief_drive.extract_sheet_id(tricky)
    # whatever comes out, it is exactly the characters the id regex allows -
    # no '@', no '/', nothing that could steer a url built from it elsewhere.
    if extracted is not None:
        assert all(c.isalnum() or c in "_-" for c in extracted)


# ---------------------------------------------------------------- fetching

class _Resp:
    def __init__(self, content, status_code=200, content_type="text/html"):
        self.content = content
        self.status_code = status_code
        self.headers = {"content-type": content_type}


def _client_returning(response, capture=None):
    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def get(self, url):
            if capture is not None:
                capture["url"] = url
            return response

    return _Client


_XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_a_viewable_sheet_downloads_as_xlsx(monkeypatch):
    payload = b"PK\x03\x04 pretend this is an xlsx"
    captured = {}
    monkeypatch.setattr(brief_drive.httpx, "Client",
                        _client_returning(_Resp(payload, content_type=_XLSX_CT), captured))
    result = brief_drive.fetch_sheet_bytes(SHEET_ID)
    assert result["ok"] is True
    assert result["payload"] == payload
    assert captured["url"] == (
        f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx")


def test_a_403_is_reported_as_a_sharing_problem_not_a_traceback(monkeypatch):
    monkeypatch.setattr(brief_drive.httpx, "Client", _client_returning(_Resp(b"", 403)))
    result = brief_drive.fetch_sheet_bytes(SHEET_ID)
    assert result["ok"] is False
    assert "anyone with the link" in result["detail"]


def test_a_404_is_also_reported_as_a_sharing_problem(monkeypatch):
    monkeypatch.setattr(brief_drive.httpx, "Client", _client_returning(_Resp(b"", 404)))
    result = brief_drive.fetch_sheet_bytes(SHEET_ID)
    assert result["ok"] is False
    assert "anyone with the link" in result["detail"]


def test_an_unshared_sheet_answering_200_with_an_html_login_page_is_not_treated_as_data(monkeypatch):
    """google often answers a link with no view access as a 200 html page
    rather than a 403 - status code alone is not enough to trust the payload."""
    html = b"<html>you need access, request it from the owner</html>"
    monkeypatch.setattr(brief_drive.httpx, "Client",
                        _client_returning(_Resp(html, 200, "text/html")))
    result = brief_drive.fetch_sheet_bytes(SHEET_ID)
    assert result["ok"] is False
    assert "did not return a spreadsheet" in result["detail"]


def test_a_network_error_is_a_clean_message(monkeypatch):
    import httpx as real_httpx

    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url): raise real_httpx.ConnectError("no route to host")

    monkeypatch.setattr(brief_drive.httpx, "Client", _Client)
    result = brief_drive.fetch_sheet_bytes(SHEET_ID)
    assert result["ok"] is False
    assert "could not reach google sheets" in result["detail"]
