"""
the findings checklist: a marketer marking a finding intentional.

the feature is small and the two invariants around it are not.

  determinism. run_checks must be untouched by any of this, and the verdict
  stored against a run must stay exactly what the engine returned. a judgement
  is a layer read on top, never an edit underneath.

  nothing disappears. an acknowledged finding is still in the payload, still on
  the page, moved to the bottom and marked. a checklist that hid things would be
  the never-silently-pass rule broken by another route.

the third thing worth pinning is that a judgement follows the campaign rather
than the run, because a check re-run after a fix makes a new run and the
marketer should not have to say "yes, deliberate" a second time.
"""
import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import server, store
from app.acknowledge import apply_to_findings, campaign_key, outstanding
from app.check_engine import run_checks

DASHBOARD = "https://dashboard-01.moengage.com"


# ------------------------------------------------------------------- fixtures

def har_for(campaign_id, name="diwali sale", message="hi {{name}}, 40% off. " + "x" * 200):
    draft = {"data": {"campaign_draft": {"draft": {
        "campaignName": name, "campaignType": "SMS Campaign", "message": message}}}}
    body = json.dumps(draft)
    return json.dumps({"log": {
        "version": "1.2", "creator": {"name": "t", "version": "1"},
        "entries": [{
            "request": {"method": "GET", "headers": [],
                        "url": DASHBOARD + "/draft/campaigns/get/" + campaign_id},
            "response": {"status": 200, "headers": [], "content": {
                "mimeType": "application/json", "text": body, "size": len(body)}},
        }]}}).encode()


def check(client, campaign_id="cid999", **kw):
    response = client.post(
        "/api/check",
        files={"file": ("x.har", har_for(campaign_id, **kw), "application/json")},
        data={"vendor": "moengage"})
    assert response.status_code == 200, response.text
    return response.json()


def tick_off(client, run_id, rule_id, on=True):
    response = client.post("/api/acknowledge", data={
        "run_id": run_id, "rule_id": rule_id, "acknowledged": "1" if on else "0"})
    assert response.status_code == 200, response.text
    return response.json()


def rules(payload):
    return [(f["rule_id"], f["acknowledged"]) for f in payload["findings"]]


# --------------------------------------------------------------- the pure layer

def test_acknowledged_findings_sink_but_stay():
    findings = [{"rule_id": "a", "severity": "high", "determinism": "strict"},
                {"rule_id": "b", "severity": "high", "determinism": "strict"},
                {"rule_id": "c", "severity": "low", "determinism": "advisory"}]
    view = apply_to_findings(findings, {"a"})

    assert len(view) == 3, "a judgement must never remove a finding"
    assert [f["rule_id"] for f in view] == ["b", "c", "a"]
    assert [f["acknowledged"] for f in view] == [False, False, True]


def test_the_original_findings_are_not_touched():
    findings = [{"rule_id": "a", "severity": "high", "determinism": "strict"}]
    view = apply_to_findings(findings, {"a"})
    assert view[0]["acknowledged"] is True
    assert "acknowledged" not in findings[0], "the stored verdict must stay as it was"


def test_unacknowledged_findings_keep_the_engines_own_order():
    """the engine sorts by severity then rule id. the checklist may only sink
    the marked ones, never reshuffle the rest."""
    findings = [{"rule_id": "high_one", "severity": "high", "determinism": "strict"},
                {"rule_id": "mid", "severity": "medium", "determinism": "strict"},
                {"rule_id": "low_one", "severity": "low", "determinism": "advisory"}]
    view = apply_to_findings(findings, {"mid"})
    assert [f["rule_id"] for f in view] == ["high_one", "low_one", "mid"]


def test_outstanding_ignores_what_was_marked():
    findings = [{"rule_id": "a", "severity": "high", "determinism": "strict"},
                {"rule_id": "b", "severity": "low", "determinism": "advisory"}]

    none_marked = outstanding(apply_to_findings(findings, set()), checks_run=5)
    assert none_marked["verdict"] == "blocked_findings"
    assert none_marked["live_count"] == 2

    blocker_marked = outstanding(apply_to_findings(findings, {"a"}), checks_run=5)
    assert blocker_marked["verdict"] == "advisory_only"
    assert blocker_marked["acknowledged_count"] == 1

    all_marked = outstanding(apply_to_findings(findings, {"a", "b"}), checks_run=5)
    assert all_marked["verdict"] == "clean"
    assert all_marked["all_acknowledged"] is True


def test_a_campaign_keeps_one_key_across_runs():
    fields = {"campaign_id": "cid999", "campaign_name": "diwali sale"}
    assert campaign_key("moengage", fields, "run1") == campaign_key(
        "moengage", fields, "run2")


def test_the_key_falls_back_without_ever_guessing_a_shared_one():
    """two nameless captures must not end up sharing judgements."""
    assert campaign_key("moengage", {}, "run1") != campaign_key("moengage", {}, "run2")
    assert campaign_key("moengage", {"campaign_name": "Diwali Sale!"}) == \
        campaign_key("moengage", {"campaign_name": "diwali sale"})


# ------------------------------------------------------------------ the surface

def test_findings_arrive_ticked_by_default(client):
    payload = check(client)
    assert payload["findings"], "this fixture is meant to produce findings"
    assert all(f["acknowledged"] is False for f in payload["findings"])
    assert payload["outstanding"]["acknowledged_count"] == 0


def test_unticking_moves_a_finding_down_without_dropping_it(client):
    payload = check(client)
    before = [f["rule_id"] for f in payload["findings"]]
    assert "sms_length" in before

    result = tick_off(client, payload["run_id"], "sms_length")
    assert result["order"][-1] == "sms_length", "an unticked finding goes to the bottom"
    assert sorted(result["order"]) == sorted(before), "and nothing else moves or leaves"


def test_ticking_a_box_back_on_restores_it(client):
    payload = check(client)
    tick_off(client, payload["run_id"], "sms_length")
    back = tick_off(client, payload["run_id"], "sms_length", on=False)
    assert back["acknowledged"] is False
    assert back["outstanding"]["acknowledged_count"] == 0


def test_the_stored_verdict_is_never_edited_by_a_judgement(client, org):
    """the hard one. the engine said blocked; that is what the run says forever,
    whatever the marketer decides about it afterwards."""
    payload = check(client)
    run_id = payload["run_id"]
    assert payload["verdict"] == "blocked_findings"

    for finding in payload["findings"]:
        tick_off(client, run_id, finding["rule_id"])

    from app.db import scoped_connection
    with scoped_connection(org["user_id"]) as conn:
        stored = store.get_run(conn, org["org_id"], run_id)
    assert stored["verdict"] == "blocked_findings"
    assert len(stored["findings"]) == len(payload["findings"])
    assert all("acknowledged" not in f for f in stored["findings"]), (
        "the judgement must not be written into the stored verdict"
    )


def test_marking_everything_leaves_nothing_outstanding_but_still_shows_it(client):
    payload = check(client)
    run_id = payload["run_id"]
    last = None
    for finding in payload["findings"]:
        last = tick_off(client, run_id, finding["rule_id"])

    assert last["outstanding"]["live_count"] == 0
    assert last["outstanding"]["all_acknowledged"] is True
    assert len(last["order"]) == len(payload["findings"]), "still all listed"

    page = client.get("/runs/" + run_id)
    assert page.status_code == 200
    for finding in payload["findings"]:
        assert finding["rule_id"] in page.text, "an acknowledged finding stays on the page"


def test_a_judgement_carries_to_the_next_check_of_the_same_campaign(client):
    first = check(client, campaign_id="cid999")
    tick_off(client, first["run_id"], "sms_length")

    second = check(client, campaign_id="cid999")
    assert second["run_id"] != first["run_id"]
    assert dict(rules(second))["sms_length"] is True
    assert second["findings"][-1]["rule_id"] == "sms_length"


def test_a_judgement_does_not_leak_to_a_different_campaign(client):
    """'this sms is deliberately long' is true of one campaign, not of the next."""
    first = check(client, campaign_id="cid999")
    tick_off(client, first["run_id"], "sms_length")

    other = check(client, campaign_id="cid111", name="new year promo")
    assert dict(rules(other))["sms_length"] is False


def test_renaming_a_campaign_keeps_its_judgements(client):
    """the key is the vendor's id, so the marketer's decisions survive an edit
    to the campaign's name."""
    first = check(client, campaign_id="cid999", name="diwali sale")
    tick_off(client, first["run_id"], "sms_length")

    renamed = check(client, campaign_id="cid999", name="diwali sale (final)")
    assert dict(rules(renamed))["sms_length"] is True


def test_an_unknown_rule_is_refused(client):
    payload = check(client)
    response = client.post("/api/acknowledge", data={
        "run_id": payload["run_id"], "rule_id": "not_a_rule", "acknowledged": "1"})
    assert response.status_code == 422
    assert "not a finding on this run" in response.json()["detail"]


def test_an_unknown_run_is_refused(client):
    response = client.post("/api/acknowledge", data={
        "run_id": "deadbeef", "rule_id": "sms_length", "acknowledged": "1"})
    assert response.status_code == 404


def test_the_run_page_renders_a_checklist(client):
    payload = check(client)
    page = client.get("/runs/" + payload["run_id"]).text
    assert 'type="checkbox"' in page
    assert 'data-rule="sms_length"' in page
    # The browser uses its cookie-authenticated route; /api/acknowledge is
    # retained for the bearer-authenticated extension.
    assert 'fetch("/runs/" + list.dataset.run + "/acknowledge"' in page


def test_the_page_marks_an_acknowledged_card_rather_than_removing_it(client):
    payload = check(client)
    tick_off(client, payload["run_id"], "sms_length")
    page = client.get("/runs/" + payload["run_id"]).text
    assert "acknowledged" in page
    assert "sms_length" in page


# ----------------------------------------------------------------- the deliverable

def test_the_audit_does_not_sell_back_a_decision_the_team_already_made(client, org):
    """the audit is what a customer pays for. a finding their own team marked
    intentional is not a defect to bill them for - but it is also not silently
    deleted: a run with some marked says how many were set aside."""
    from app.audit import check_run_findings
    from app.db import scoped_connection

    payload = check(client)
    assert len(payload["findings"]) >= 2

    # one marked: the run still reports, and says what was set aside
    tick_off(client, payload["run_id"], "sms_length")
    with scoped_connection(org["user_id"]) as conn:
        reported = check_run_findings(conn, org["org_id"])
    assert len(reported) == 1
    assert "1 further finding" in reported[0]["what"]
    assert "marked intentional by your team" in reported[0]["what"]

    # all marked: nothing left to report on this campaign
    for finding in payload["findings"]:
        tick_off(client, payload["run_id"], finding["rule_id"])
    with scoped_connection(org["user_id"]) as conn:
        assert check_run_findings(conn, org["org_id"]) == []


def test_determinism_survives_the_whole_feature(client):
    """the product promise this feature sits closest to."""
    fields = {"vendor": "moengage", "matched": True,
              "fields": {"campaign_name": "x", "channel": "sms", "body": "y" * 300}}
    first = run_checks(fields, network=False)
    second = run_checks(fields, network=False)
    first.pop("duration_ms"), second.pop("duration_ms")
    assert first == second
    assert all("acknowledged" not in f for f in first["findings"]), (
        "run_checks must know nothing about acknowledgements"
    )
