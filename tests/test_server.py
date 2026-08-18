"""the site itself: every browser route answers, human mistakes get human pages
(not raw json), and the api keeps its json contract."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import server, store
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "app.db")
    monkeypatch.setattr(server, "RAW_DIR", tmp_path / "raw")
    with TestClient(server.app) as c:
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


def test_bad_upload_on_the_api_stays_json(client):
    response = client.post("/api/check", files={"file": ("junk.txt", b"not a har", "text/plain")})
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


def test_api_response_names_the_channel(client):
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
    out = client.post("/api/check", files={"file": ("t.har", har, "application/json")}).json()
    assert out["capture"]["channel"] == "sms"
    assert out["capture"]["campaign_name"] == "channel smoke"
