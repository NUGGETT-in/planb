"""The V1 acceptance path and trust boundaries, with no live Google or MoEngage calls."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import custom_checks as cc, demo, google_sheets as gs, server
from app.brief import parse_brief
from app.brief_match import resolve
from app.check_engine import run_checks
from app.extraction import extract_campaign
from app.har_parser import parse_har


def rule(**kw):
    return {**cc.CheckDefinition(name="terms required", field="body", operator="contains", value="Terms apply").model_dump(),
            "id": "test-rule", "version": 1, **kw}


def test_custom_rule_passes_and_fails_with_evidence():
    r = cc.evaluate([rule()], {"channel": "sms", "body": "Hello. TERMS   apply"}, None)
    assert r["passed"] == 1 and not r["findings"]
    r = cc.evaluate([rule()], {"channel": "sms", "body": "Hello"}, None)
    assert r["findings"][0]["evidence"]["actual"] == "Hello"
    assert r["results"][0]["definition"]["value"] == "Terms apply"


def test_missing_field_never_passes_custom_rule():
    r = cc.evaluate([rule(operator="required")], {"channel": "sms"}, None)
    assert r["not_verified"] and r["passed"] == 0
    r = cc.evaluate([rule(operator="required")], {"channel": "sms", "body": ""}, None)
    assert r["findings"]


def test_custom_channel_and_disable_controls():
    assert not cc.evaluate([rule(channels=["email"])], {"channel": "sms"}, None)["results"]
    assert cc.evaluate([rule(channels=["email"])], {}, None)["not_verified"]
    assert not cc.evaluate([rule(enabled=False)], {}, None)["results"]


def test_custom_sheet_comparison_and_missing_sheet():
    r = rule(operator="matches_brief", value="")
    assert cc.evaluate([r], {"body": "hello"}, None)["not_verified"]
    assert cc.evaluate([r], {"body": "hello"}, {"expectations": {"body": "Hello"}})["passed"] == 1


def test_custom_lengths_and_advisories():
    r = cc.evaluate([rule(operator="max_length", value="4", effect="advise")], {"body": "12345"}, None)
    assert r["findings"][0]["determinism"] == "advisory"
    assert cc.evaluate([rule(operator="min_length", value="4")], {"body": "1234"}, None)["passed"] == 1


def test_custom_validation_rejects_code_unknown_fields_and_bad_lengths():
    base = {k: v for k, v in rule().items() if k not in ("id", "version")}
    for change in [{"operator": "eval"}, {"field": "__class__"}, {"operator": "max_length", "value": "-1"},
                   {"operator": "contains", "value": ""}, {"channels": ["invalid"]}, {"effect": "ignore"}]:
        with pytest.raises(ValueError):
            cc.CheckDefinition.model_validate({**base, **change})


def test_custom_verdict_deterministic_and_version_fingerprinted():
    a = cc.evaluate([rule()], {"body": "hello"}, None)
    assert a == cc.evaluate([rule()], {"body": "hello"}, None)
    assert a["fingerprint"] != cc.evaluate([rule(version=2)], {"body": "hello"}, None)["fingerprint"]


def test_custom_tokens_are_literal_and_acknowledgements_do_not_cross_versions():
    assert cc.evaluate([rule(value="{{first_name}}")], {"body": "{{last_name}}"}, None)["findings"]
    a = cc.evaluate([rule(version=1)], {"body": "hello"}, None)
    b = cc.evaluate([rule(version=2)], {"body": "hello"}, None)
    assert a["findings"][0]["rule_id"] != b["findings"][0]["rule_id"]


def test_five_channel_wrong_offer_and_correction(tmp_path, monkeypatch):
    from app import brief
    monkeypatch.setattr(brief, "RAW_DIR", tmp_path)
    parsed = parse_brief("brief.csv", demo.brief_bytes(), vendor="demo")
    assert len(parsed["campaigns"]) == 5
    for channel in demo.CHANNELS:
        for fixed in (False, True):
            campaign = extract_campaign(parse_har(demo.capture_bytes(channel, fixed)), "demo")
            matched = resolve("demo", campaign["fields"], parsed["campaigns"], "")
            verdict = run_checks(campaign, brief=matched["brief"])
            assert verdict["verdict"] == ("clean" if fixed else "blocked_findings")
            assert bool([f for f in verdict["findings"] if f["rule_id"] == "brief_offer_matches"]) is not fixed
            assert verdict["not_verified"]  # synthetic captures never claim complete live coverage


def test_google_state_tampering_and_expiry(monkeypatch):
    monkeypatch.setattr(gs, "cipher", lambda: Fernet(Fernet.generate_key()))
    stable = Fernet(Fernet.generate_key())
    monkeypatch.setattr(gs, "cipher", lambda: stable)
    sealed = gs.seal_state("u", "nonce")
    assert gs.read_state(sealed) == {"user_id": "u", "nonce": "nonce", "scope": gs.requested_scope()}
    for invalid in [sealed[:-3] + "abc", "", stable.encrypt_at_time(b'{}', 1).decode()]:
        with pytest.raises(ValueError):
            gs.read_state(invalid)


def test_picker_mode_requires_complete_config_and_fresh_grant(monkeypatch):
    from datetime import timedelta
    from unittest.mock import Mock
    monkeypatch.setenv("WAFFLED_PICKER_PROJECT_NUMBER", "123")
    monkeypatch.delenv("WAFFLED_PICKER_BROWSER_KEY", raising=False)
    with pytest.raises(ValueError, match="incomplete"):
        gs.picker_config()
    monkeypatch.setenv("WAFFLED_PICKER_BROWSER_KEY", "demo-browser-key")
    assert gs.picker_config()["appId"] == "123"
    assert gs.requested_scope() == "https://www.googleapis.com/auth/drive.file"
    conn = Mock()
    connection = {"encrypted_token": "old-broad-grant", "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5)}
    conn.execute.return_value.fetchone.return_value = connection
    with pytest.raises(ValueError, match="reconnect"):
        gs.access_token(conn, "user")
    stable = Fernet(Fernet.generate_key())
    monkeypatch.setattr(gs, "cipher", lambda: stable)
    connection["encrypted_token"] = "file1:" + stable.encrypt(b"selected-files").decode()
    assert gs.access_token(conn, "user") == "selected-files"


def test_google_list_only_uses_readonly_endpoint(monkeypatch):
    seen = {}
    def get(url, **kw):
        seen.update(url=url, **kw)
        return httpx.Response(200, json={"files": [{"id": "sheet", "name": "brief"}]})
    monkeypatch.setattr(gs.httpx, "get", get)
    assert gs.list_sheets("test-token")["files"][0]["name"] == "brief"
    assert seen["url"] == gs.API + "/files"
    assert "spreadsheet" in seen["params"]["q"]
    assert seen["headers"]["Authorization"] == "Bearer test-token"


def test_google_denied_and_network_errors_are_actionable(monkeypatch):
    monkeypatch.setattr(gs.httpx, "get", lambda *a, **k: httpx.Response(403))
    with pytest.raises(ValueError, match="reconnect"):
        gs.list_sheets("expired")
    def fail(*a, **k):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(gs.httpx, "get", fail)
    with pytest.raises(ValueError, match="could not be reached"):
        gs.list_sheets("expired")


def test_google_export_rejects_arbitrary_hosts_and_oversize(monkeypatch):
    with pytest.raises(ValueError, match="valid google sheet"):
        gs.export_sheet("token", "https://attacker.test")
    real_client = httpx.Client
    def handle(request):
        if request.url.path.endswith("/export"):
            return httpx.Response(200, content=b"x" * 21)
        return httpx.Response(200, json={"name": "brief", "mimeType": "application/vnd.google-apps.spreadsheet"})
    monkeypatch.setattr(gs, "MAX_BYTES", 20)
    monkeypatch.setattr(gs.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    with pytest.raises(ValueError, match="over 10 mb"):
        gs.export_sheet("token", "a" * 25)


def test_google_export_preserves_workbook_bytes(monkeypatch):
    real_client = httpx.Client
    seen = []
    def handle(request):
        seen.append(request)
        if request.url.path.endswith("/export"):
            return httpx.Response(200, content=b"PK-workbook-bytes")
        return httpx.Response(200, json={"name": "private campaign brief", "mimeType": "application/vnd.google-apps.spreadsheet"})
    monkeypatch.setattr(gs.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    name, payload = gs.export_sheet("token", "a" * 25)
    assert name == "private campaign brief.xlsx" and payload == b"PK-workbook-bytes"
    assert all(r.method == "GET" and r.url.host == "www.googleapis.com" for r in seen)


def test_invalid_session_and_cross_site_posts_are_rejected(monkeypatch):
    from app import auth
    monkeypatch.setattr(auth, "_verify", lambda token: None)
    with TestClient(server.app) as c:
        response = c.post("/auth/session", json={"access_token": "bad", "refresh_token": "bad"})
        assert response.status_code == 401 and not response.cookies
        assert c.post("/auth/session", json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_callback_never_inserts_oauth_errors_as_html():
    from pathlib import Path
    page = (Path(server.__file__).parents[1] / "templates/auth_callback.html").read_text()
    assert "errorBox.innerHTML" not in page
    assert 'errorBox.textContent' in page


def test_full_v1_demo_custom_check_history_and_versioning(client, org):
    payload = {"name": "coupon required", "field": "body", "operator": "contains", "value": "SPECIAL"}
    created = client.post("/api/custom-checks", json=payload)
    assert created.status_code == 200, created.text
    rid = created.json()["id"]
    assert client.post("/demo/brief", follow_redirects=False).status_code == 303
    response = client.post("/demo/check", data={"channel": "push", "corrected": "yes"}, follow_redirects=False)
    assert response.status_code == 303, response.text
    run_id = response.headers["location"].split("/")[-1]
    original = client.get("/api/runs/" + run_id).json()
    assert original["verdict"] == "blocked_findings"
    assert original["context"]["brief_matched"] and original["context"]["brief_hash"]
    assert original["context"]["custom_checks"][0]["status"] == "failed"
    assert client.post("/api/custom-checks", json={**payload, "id": rid, "value": "WEEKEND"}).status_code == 200
    assert client.get("/api/runs/" + run_id).json() == original
    response = client.post("/demo/check", data={"channel": "push", "corrected": "yes"}, follow_redirects=False)
    fixed = client.get("/api/runs/" + response.headers["location"].split("/")[-1]).json()
    assert fixed["verdict"] == "clean"
    assert fixed["context"]["custom_checks"][0]["version"] == 2
    for path in ["/", "/checks", "/connections", "/demo", "/history", "/runs/" + run_id]:
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
    assert run_id in client.get("/history").text
    assert run_id not in client.get("/history?channel=email").text
    assert run_id not in client.get("/history?q=does-not-exist").text
    # Real browser requests carry cookies only, unlike this suite's default
    # API client. Verify acknowledgements and reruns through that actual path.
    client.headers.pop("Authorization")
    finding = original["findings"][0]["rule_id"]
    response = client.post(f"/runs/{run_id}/acknowledge", data={"rule_id": finding, "acknowledged": "1"})
    assert response.status_code == 200 and response.json()["acknowledged"]
    response = client.post(f"/runs/{run_id}/recheck", follow_redirects=False)
    assert response.status_code == 303 and run_id not in response.headers["location"]
    assert client.get(response.headers["location"]).status_code == 200


def test_new_tables_enforce_tenant_and_personal_isolation(org):
    from app.db import scoped_connection
    # A random authenticated identity has no membership and cannot read these
    # rows even when the query deliberately omits every application filter.
    with scoped_connection(org["user_id"]) as conn:
        rid = cc.save_check(conn, org["org_id"], org["user_id"], {"name": "private rule", "field": "body", "operator": "required"})
        conn.execute("INSERT INTO google_connection VALUES (%s,%s,%s,%s)",
                     (org["user_id"], "encrypted-test-value", org["email"], datetime.now(timezone.utc) + timedelta(minutes=5)))
    with scoped_connection(str(uuid.uuid4())) as conn:
        assert not conn.execute("SELECT * FROM custom_check WHERE id=%s", (rid,)).fetchall()
        assert not conn.execute("SELECT * FROM google_connection WHERE user_id=%s", (org["user_id"],)).fetchall()


def test_google_callback_requires_started_request_and_same_user(client, org, monkeypatch):
    assert client.post("/connections/google/complete", json={}).status_code == 422
    stable = Fernet(Fernet.generate_key())
    monkeypatch.setattr(gs, "cipher", lambda: stable)
    client.cookies.set("planb-google-state", gs.seal_state("different-user", "nonce"))
    assert client.post("/connections/google/complete", json={"nonce": "nonce"}).status_code == 422


def test_private_sheet_import_uses_same_snapshot_pipeline(client, org, tmp_path, monkeypatch):
    import io
    from openpyxl import Workbook
    book = Workbook()
    book.active.title = "push"
    book.active.append(["campaign name", "approved copy"])
    book.active.append(["private launch", "Save 20%"])
    second = book.create_sheet("sms")
    second.append(["campaign name", "approved copy"])
    second.append(["private sms", "Save 20%"])
    buffer = io.BytesIO()
    book.save(buffer)
    from app import brief
    monkeypatch.setattr(brief, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(gs, "access_token", lambda conn, uid: "test-token")
    monkeypatch.setattr(gs, "export_sheet", lambda token, sid: ("private.xlsx", buffer.getvalue()))
    response = client.post("/connections/google/import", data={"sheet_id": "a" * 25}, follow_redirects=False)
    assert response.status_code == 303
    from app.db import scoped_connection
    with scoped_connection(org["user_id"]) as conn:
        snapshot = server.latest_brief(conn, org["org_id"], "moengage")
    assert snapshot["source"] == "google_oauth" and len(snapshot["campaigns"]) == 2
    assert next((tmp_path / "raw" / org["org_id"]).iterdir()).read_bytes() == buffer.getvalue()


def test_google_grant_rejects_mismatched_account(monkeypatch):
    real_client = httpx.Client
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"email_verified": True, "email": "someone-else@example.test"}))
    monkeypatch.setattr(gs.httpx, "Client", lambda **kw: real_client(transport=transport, **kw))
    from app.auth import CurrentUser
    with pytest.raises(ValueError, match="same google email"):
        gs.connect(None, CurrentUser("user", "me@example.test"), "token")


def test_non_admin_cannot_write_rules(client, org, monkeypatch):
    monkeypatch.setattr(server, "list_memberships", lambda uid: [{"id": org["org_id"], "name": "workspace", "role": "member"}])
    assert client.post("/api/custom-checks", json={"name": "not allowed"}).status_code == 403


def test_refresh_cookies_reach_actual_template_response(monkeypatch):
    from app import auth
    monkeypatch.setattr(auth, "_verify", lambda token: auth.CurrentUser("u", "demo@example.test") if token == "fresh" else None)
    monkeypatch.setattr(auth, "_refresh", lambda token: {"access_token": "fresh", "refresh_token": "fresh-refresh"})
    monkeypatch.setattr(auth, "_memberships", lambda uid: set())
    monkeypatch.setattr(server, "_can_create_workspace", lambda uid: True)
    with TestClient(server.app) as c:
        c.cookies.set("sb-refresh-token", "old")
        response = c.get("/onboarding")
        assert response.status_code == 200
        assert response.cookies.get("sb-access-token") == "fresh"
    monkeypatch.setattr(auth, "_refresh", lambda token: None)
    with TestClient(server.app) as c:
        c.cookies.set("sb-refresh-token", "expired")
        response = c.post("/demo/brief", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/login"


def test_downloaded_extension_is_installable_and_contains_only_runtime_files():
    import io
    import json
    import zipfile
    from fastapi.testclient import TestClient
    from app.server import app
    response = TestClient(app).get("/extension/download")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["version"] == "0.2.8"
        assert manifest["name"] == "waffled - campaign checks"
        assert "waffled-extension-v0.2.8.zip" in response.headers["content-disposition"]
        assert "side_panel" not in manifest
        assert "cookies" in manifest["permissions"]
        assert b'type="password"' not in archive.read("panel.html")
        assert "session.js" in archive.namelist()
        assert all(name.endswith((".js", ".json", ".html", ".png")) for name in archive.namelist())
        assert all(".." not in name and not name.startswith("/") for name in archive.namelist())


def test_extension_sheet_listing_uses_personal_grant_and_workspace_auth(client, org, monkeypatch):
    monkeypatch.setattr(gs, "status", lambda conn, uid: {"connected": False, "email": "", "expired": True})
    assert client.get("/api/google/sheets").json()["files"] == []
    monkeypatch.setattr(gs, "status", lambda conn, uid: {"connected": True, "email": org["email"]})
    def token(conn, uid):
        assert uid == org["user_id"]
        return "private-token"
    monkeypatch.setattr(gs, "access_token", token)
    def listing(token, page):
        assert token == "private-token" and page == "next"
        return {"files": [{"id": "a" * 25, "name": "approved"}], "nextPageToken": "last"}
    monkeypatch.setattr(gs, "list_sheets", listing)
    response = client.get("/api/google/sheets?page_token=next")
    assert response.status_code == 200 and response.json()["next_page_token"] == "last"
    assert "private-token" not in response.text
    assert client.get("/api/google/sheets", headers={"X-Org-Id": str(uuid.uuid4())}).status_code == 403
    client.headers.pop("Authorization")
    assert client.get("/api/google/sheets").status_code == 401


def test_extension_import_and_check_keep_selected_snapshot_when_latest_changes(client, monkeypatch):
    monkeypatch.setattr(gs, "access_token", lambda conn, uid: "private-token")
    monkeypatch.setattr(gs, "export_sheet", lambda token, sid: ("approved.csv", demo.brief_bytes()))
    first = client.post("/api/google/sheets/import", data={"sheet_id": "a" * 25})
    assert first.status_code == 200, first.text
    chosen = first.json()["brief_id"]
    client.post("/api/brief-upload", data={"vendor": "moengage"},
                files={"file": ("changed.csv", demo.brief_bytes().replace(b"20%", b"25%"))})
    draft = {"campaignName": "weekend offer push", "campaignType": "Push Campaign",
             "ANDROID": {"title": "your weekend offer", "body": "Save 20% this weekend. Use WEEKEND. Terms apply."}}
    har = json.dumps({"log": {"entries": [{"request": {"url": "https://dashboard.moengage.com/draft/campaigns/get/test"},
        "response": {"status": 200, "content": {"mimeType": "application/json", "text": json.dumps({"data": {"campaign_draft": {"draft": draft}}})}}}]}}).encode()
    def check(brief_id=""):
        return client.post("/api/check", data={"vendor": "moengage", "brief_id": brief_id}, files={"file": ("synthetic.har", har)})
    selected = check(chosen)
    assert selected.status_code == 200, selected.text
    assert selected.json()["context"]["brief_id"] == chosen
    assert not any(f["rule_id"] == "brief_offer_matches" for f in selected.json()["findings"])
    assert any(f["rule_id"] == "brief_offer_matches" for f in check().json()["findings"])
    assert check(str(uuid.uuid4())).status_code == 422
    def expired(conn, uid):
        raise ValueError("google access expired. reconnect")
    monkeypatch.setattr(gs, "access_token", expired)
    assert client.post("/api/google/sheets/import", data={"sheet_id": "a" * 25}).status_code == 422


def test_builtin_controls_change_future_runs_and_preserve_history(client, org):
    from app.check_engine import load_rulepack
    page = client.get("/checks").text
    assert all(r["id"].replace("_", " ") in page for r in load_rulepack()["rules"])
    client.post("/demo/brief")
    def run():
        response = client.post("/demo/check", data={"channel": "push"}, follow_redirects=False)
        return response.headers["location"].split("/")[-1]
    before = run()
    original = client.get("/api/runs/" + before).json()
    assert any(f["rule_id"] == "brief_offer_matches" for f in original["findings"])
    for state in ("disabled", "removed"):
        response = client.post("/checks/state", data={"kind": "builtin", "id": "brief_offer_matches", "state": state}, follow_redirects=False)
        assert response.status_code == 303
        current = client.get("/api/runs/" + run()).json()
        assert not any(f["rule_id"] == "brief_offer_matches" for f in current["findings"])
        assert any(n["rule_id"] == "brief_offer_matches" and state in n["reason"] for n in current["not_verified"])
        assert current["context"]["builtin_settings"]["brief_offer_matches"]["state"] == state
    assert client.get("/api/runs/" + before).json() == original
    client.post("/checks/state", data={"kind":"builtin", "id":"brief_offer_matches", "state":"enabled"})
    assert any(f["rule_id"] == "brief_offer_matches" for f in client.get("/api/runs/" + run()).json()["findings"])
    assert client.post("/checks/state", data={"kind":"builtin", "id":"invented", "state":"disabled"}).status_code == 422


def test_custom_remove_restore_and_preview_do_not_save(client, org):
    payload = {"name":"terms rule", "field":"body", "operator":"contains", "value":"Terms", "severity":"high", "effect":"block", "enabled":"on"}
    for sample, extra, status in [("hello Terms", {}, "passed"), ("hello", {}, "failed"), ("", {"sample_missing":"on"}, "could not verify")]:
        response = client.post("/checks/test", data={**payload, "sample":sample, **extra})
        assert response.status_code == 200, response.text
        assert "test result: " + status in response.text
        assert not client.get("/api/custom-checks").json()["checks"]
    rid = client.post("/api/custom-checks", json={**payload, "enabled":True}).json()["id"]
    assert client.post("/checks/state", data={"kind":"custom", "id":rid, "state":"removed"}).status_code == 200
    assert not client.get("/api/custom-checks").json()["checks"]
    assert "terms rule" in client.get("/checks").text
    assert client.post("/api/custom-checks", json={**payload, "id":rid, "enabled":True}).status_code == 422
    client.post("/checks/state", data={"kind":"custom", "id":rid, "state":"disabled"})
    restored = client.get("/api/custom-checks").json()["checks"][0]
    assert restored["version"] == 3 and not restored["enabled"]
    assert not cc.evaluate([restored], {"body":"hello"}, None)["results"]


def test_check_controls_enforce_membership_admin_and_csrf(client, org, monkeypatch):
    from app.db import scoped_connection
    from psycopg.errors import InsufficientPrivilege
    with scoped_connection(org["user_id"]) as conn:
        cc.change_state(conn, org["org_id"], org["user_id"], "builtin", "campaign_named", "disabled")
    outsider = str(uuid.uuid4())
    with scoped_connection(outsider) as conn:
        assert not cc.builtin_settings(conn, org["org_id"])
    with pytest.raises(InsufficientPrivilege), scoped_connection(outsider) as conn:
        cc.change_state(conn, org["org_id"], outsider, "builtin", "body_present", "disabled")
    client.headers.pop("Authorization")
    assert client.post("/checks/state", data={}, headers={"Origin":"https://evil.example"}).status_code == 403
    monkeypatch.setattr(server, "list_memberships", lambda uid: [{"id":org["org_id"], "name":"workspace", "role":"member"}])
    for path in ("/checks/state", "/checks/test"):
        assert client.post(path, data={}).status_code == 403
    assert 'action="/checks/state"' not in client.get("/checks").text


def test_all_builtin_checks_off_never_reports_clean():
    from app.check_engine import load_rulepack
    disabled = {r["id"]:"disabled" for r in load_rulepack()["rules"]}
    result = run_checks({"matched":True,"fields":{"channel":"push","campaign_name":"test","body":"hello"}}, disabled_rules=disabled)
    assert result["verdict"] == "incomplete" and result["checks_run"] == 0
    assert result["not_verified"] and all("turned off" in n["reason"] for n in result["not_verified"])


def test_custom_check_campaign_scope():
    check = dict(cc.CheckDefinition.model_validate({"name": "diwali terms", "field": "body", "operator": "contains",
        "value": "T&C", "campaign": "Diwali  Sale"}).model_dump(), id="x", version=1)
    run = lambda fields: cc.evaluate([check], fields, None)["results"]
    assert run({"channel": "push", "campaign_name": "diwali sale - day 2", "body": "50% off T&C"})[0]["status"] == "passed"
    assert run({"channel": "push", "campaign_name": "weekend drop", "body": "50% off"}) == []
    assert run({"channel": "push", "body": "50% off"})[0]["status"] == "could_not_verify"
    legacy = {k: v for k, v in check.items() if k != "campaign"}
    assert cc.evaluate([legacy], {"channel": "sms", "body": "T&C"}, None)["results"][0]["status"] == "passed"


def test_checks_page_groups_rules_into_folders(client, org):
    payload = {"name": "diwali terms", "field": "body", "operator": "contains", "value": "T&C",
               "channels": ["push"], "campaign": "Diwali Sale"}
    assert client.post("/api/custom-checks", json=payload).status_code == 200
    page = client.get("/checks").text
    assert 'data-view="channel:push"' in page and 'data-view="campaign:diwali sale"' in page
    assert 'data-campaign="diwali sale"' in page
