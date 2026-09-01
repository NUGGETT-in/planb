"""the site itself: every browser route answers, human mistakes get human pages
(not raw json), and the api keeps its json contract."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client(org, tmp_path, monkeypatch):
    from app import server
    monkeypatch.setattr(server, "RAW_DIR", tmp_path / "raw")
    with TestClient(server.app) as c:
        # the browser routes read a cookie session; api routes below still
        # pass `auth_headers` explicitly, the same as the extension would.
        c.cookies.set("sb-access-token", org["access_token"])
        c.cookies.set("sb-refresh-token", org["refresh_token"])
        yield c


def test_every_page_answers(client):
    for path in ("/", "/history", "/audit-report", "/healthz"):
        response = client.get(path)
        assert response.status_code == 200, path


def test_nav_links_the_three_surfaces(client):
    page = client.get("/").text
    assert 'href="/history"' in page and 'href="/audit-report"' in page


def test_bad_upload_on_the_form_gets_a_human_page(client):
    response = client.post("/check", files={"file": ("junk.txt", b"not a har", "text/plain")})
    assert response.status_code == 422
    assert "that didn't work" in response.text  # the error page, never raw json
    assert "save it from the browser" in response.text  # the actual reason, shown


def test_bad_upload_on_the_api_stays_json(client, auth_headers):
    response = client.post("/api/check", headers=auth_headers,
                           files={"file": ("junk.txt", b"not a har", "text/plain")})
    assert response.status_code == 422
    assert "detail" in response.json()


def test_missing_run_gets_a_human_page(client):
    response = client.get("/runs/nonexistent")
    assert response.status_code == 404
    assert "no such check run" in response.text


def test_form_flow_round_trips_to_a_verdict_page(client):
    har = json.dumps({"log": {"version": "1.2", "entries": [{
        "request": {"method": "GET",
                    "url": "https://dashboard-01.moengage.com/v1/draft/campaigns/get/x",
                    "headers": []},
        "response": {"status": 200, "headers": [],
                     "content": {"mimeType": "application/json",
                                 "text": json.dumps({"data": {"campaign_draft": {"draft": {
                                     "campaignName": "server smoke", "campaignType": "sms",
                                     "message": "hello", "selectedConnector": {"name": "s"},
                                 }}}})}}}]}}).encode()
    response = client.post("/check", files={"file": ("t.har", har, "application/json")},
                           follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "server smoke" in page.text and "clean" in page.text


def test_api_response_names_the_channel(client, auth_headers):
    har = json.dumps({"log": {"version": "1.2", "entries": [{
        "request": {"method": "GET",
                    "url": "https://dashboard-01.moengage.com/v1/draft/campaigns/get/ch",
                    "headers": []},
        "response": {"status": 200, "headers": [],
                     "content": {"mimeType": "application/json",
                                 "text": json.dumps({"data": {"campaign_draft": {"draft": {
                                     "campaignName": "channel smoke", "campaignType": "sms",
                                     "message": "hi", "selectedConnector": {"name": "s"},
                                 }}}})}}}]}}).encode()
    out = client.post("/api/check", headers=auth_headers,
                      files={"file": ("t.har", har, "application/json")}).json()
    assert out["capture"]["channel"] == "sms"
    assert out["capture"]["campaign_name"] == "channel smoke"


# --- the briefs page: a human loads a sheet in a browser, not with curl ------

BRIEF_SHEET = (
    "Campaign Name,Channel,Segment,Approved Copy\n"
    "Diwali Sale,sms,lapsed users,\"Enjoy 40% off this weekend\"\n"
)


def test_briefs_page_answers_and_is_in_the_nav(client):
    page = client.get("/briefs")
    assert page.status_code == 200
    assert "no brief is loaded" in page.text
    assert 'href="/briefs"' in client.get("/").text


def test_loading_a_sheet_in_the_browser_shows_what_it_became(client):
    """the form answers with the page, not json: a human should see the rows the
    sheet turned into, and never a raw payload."""
    page = client.post("/briefs", files={"file": ("brief.csv", BRIEF_SHEET.encode(), "text/csv")})
    assert page.status_code == 200
    assert "what is loaded now" in page.text
    assert "Diwali Sale" in page.text
    assert "lapsed users" in page.text          # what the brief asks for is shown
    assert "{" not in page.text.split("<body>")[1][:200]   # no json leaking into the page


def test_a_bad_sheet_gets_a_human_page_and_the_api_stays_json(client, auth_headers):
    bad = b"Subject,Copy\nhello,world\n"        # no campaign name column
    page = client.post("/briefs", files={"file": ("brief.csv", bad, "text/csv")})
    assert page.status_code == 422
    assert "that didn't work" in page.text
    assert "campaign id or campaign name" in page.text

    api = client.post("/api/brief-upload", headers=auth_headers,
                      files={"file": ("brief.csv", bad, "text/csv")})
    assert api.status_code == 422
    assert "detail" in api.json()


def test_the_page_and_the_api_load_the_same_snapshot(client, auth_headers):
    """one ingest behind both doors: a sheet loaded in the browser is the same
    snapshot the api would have made, hash for hash."""
    from_api = client.post("/api/brief-upload", headers=auth_headers,
                           files={"file": ("b.csv", BRIEF_SHEET.encode(), "text/csv")}).json()
    client.post("/briefs", files={"file": ("b.csv", BRIEF_SHEET.encode(), "text/csv")})
    listed = client.get("/api/briefs", headers=auth_headers).json()["briefs"]
    assert listed[0]["content_hash"] == from_api["content_hash"]
    assert len(listed) == 2, "each load is its own snapshot, kept"


def test_brief_problems_survive_a_refresh(client):
    """an unsendable brief row is a property of the sheet, not of the moment it
    was uploaded: the page must say the same thing when someone comes back to
    it."""
    over_length = ("Campaign Name,Channel,Approved Copy\n"
                   "Monsoon Blast,sms,\"" + "a" * 200 + "\"\n")
    posted = client.post("/briefs", files={"file": ("b.csv", over_length.encode(), "text/csv")})
    assert "problems with the brief itself" in posted.text
    assert "sms length" in posted.text   # rule ids render as words

    refreshed = client.get("/briefs")
    assert "problems with the brief itself" in refreshed.text
    assert "Monsoon Blast" in refreshed.text


# --- the report-import page: the mailed file is the usual case ---------------

def _report_zip(rows="69b4256057805c87962158fa,mega blast,WHATSAPP,Sent\n"):
    import io, zipfile
    csv = "Campaign ID,Campaign Name,Channel,Status\n" + rows
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("planbaug_20260816.csv", csv)
    return buf.getvalue()


def test_report_import_page_answers_and_is_in_the_nav(client):
    page = client.get("/report-import")
    assert page.status_code == 200
    assert "no campaign history collected yet" in page.text
    assert 'href="/report-import"' in client.get("/").text


def test_the_mailed_file_names_the_collected_campaigns(client, org, tmp_path, monkeypatch):
    """the case moengage forces on us: an email-delivered report cannot be
    fetched through the api, so the zip in the mail is the capture."""
    from app import report_ingest, store
    from app.db import scoped_connection
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path / "raw_collect")

    with scoped_connection(org["user_id"]) as conn:
        store.save_history(conn, org["org_id"], [
            {"vendor": "moengage", "campaign_id": "69b4256057805c87962158fa",
             "name": "", "channel": "", "window_start": "2026-08-01",
             "window_end": "2026-08-14", "metrics": {"failed": 5}, "raw_ref": "x"}])
    assert "still without a name" in client.get("/report-import").text

    page = client.post("/report-import",
                       files={"file": ("planbaug_20260816.zip", _report_zip(), "application/zip")})
    assert page.status_code == 200
    assert "imported" in page.text
    assert "1</b> collected campaign(s) given a name" in page.text
    # and the history now carries the name, which is the point
    with scoped_connection(org["user_id"]) as conn:
        assert store.list_history(conn, org["org_id"])[0]["name"] == "mega blast"


def test_importing_nothing_gets_a_human_page(client):
    page = client.post("/report-import", data={"filename": ""})
    assert page.status_code == 422
    assert "that didn't work" in page.text
    assert "choose the report file" in page.text


def test_a_fetch_by_name_without_keys_says_so(client, auth_headers, monkeypatch):
    monkeypatch.delenv("MOENGAGE_WORKSPACE_ID", raising=False)
    monkeypatch.delenv("MOENGAGE_API_KEY", raising=False)
    page = client.post("/report-import", data={"filename": "planbaug_20260816.zip"})
    assert page.status_code == 422
    assert "MOENGAGE_WORKSPACE_ID" in page.text
    # the api door keeps its json contract for the same failure
    api = client.post("/api/report-import", headers=auth_headers, data={"filename": "x.zip"})
    assert api.status_code == 422 and "detail" in api.json()


# --- team: inviting a teammate ------------------------------------------------

def test_the_team_page_shows_an_invite_without_crashing(client):
    """regression: _invites() used to hand postgres's own datetime object
    straight to _when(), which calls datetime.fromtimestamp() and expects a
    number - raising "'datetime.datetime' object cannot be interpreted as an
    integer" the moment an org had any invite to list."""
    invited = client.post("/team/invite", data={"email": "renuka@example.test", "role": "member"})
    assert invited.status_code == 200
    assert "renuka@example.test" in invited.text

    page = client.get("/team")
    assert page.status_code == 200
    assert "renuka@example.test" in page.text


def test_audit_report_has_a_back_link_and_a_pdf_download(client):
    page = client.get("/audit-report")
    assert page.status_code == 200
    assert 'href="/"' in page.text
    assert "/audit-report.pdf" in page.text


def test_audit_report_pdf_downloads_a_real_pdf(client):
    response = client.get("/audit-report.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
