"""the campaign review list: curated, grouped by dashboard step, read-only.
only captured fields appear; compliance switches are loud only when on."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.summary import build_summary  # noqa: E402


def test_sms_summary_groups_and_locates():
    groups = build_summary({
        "campaign_name": "SummerOffer", "channel": "sms", "message_type": "TRANS",
        "body": "Hey there! Summer Sale is here!", "sms_sender": "New Sinch Sender",
        "delivery": "later", "bypass_dnd": False, "ignore_fc": False,
        "target_audience": "custom_filters",
    })
    titles = [g["title"] for g in groups]
    assert titles == ["campaign", "audience", "content", "sender", "delivery & compliance"]
    # every group says where in the dashboard it lives
    assert all(g["where"] for g in groups)
    sender = next(g for g in groups if g["title"] == "sender")
    assert sender["rows"] == [{"label": "sms sender", "value": "New Sinch Sender", "warn": False}]


def test_compliance_switches_quiet_when_off_loud_when_on():
    groups = build_summary({"campaign_name": "t", "channel": "push",
                            "bypass_dnd": True, "ignore_fc": False})
    compliance = next(g for g in groups if g["title"] == "delivery & compliance")
    dnd = next(r for r in compliance["rows"] if r["label"] == "bypass do-not-disturb")
    fc = next(r for r in compliance["rows"] if r["label"] == "ignore frequency cap")
    assert dnd["warn"] is True and "dnd hours" in dnd["value"]
    assert fc["warn"] is False and fc["value"] == "off"


def test_missing_fields_never_invent_rows():
    groups = build_summary({"campaign_name": "bare", "channel": "sms"})
    labels = [r["label"] for g in groups for r in g["rows"]]
    assert labels == ["name", "channel"]  # nothing guessed, nothing padded


def test_inactive_template_status_is_warned():
    groups = build_summary({"campaign_name": "t", "channel": "whatsapp",
                            "wa_template_id": "abc", "template_status": "PAUSED"})
    content = next(g for g in groups if g["title"] == "content")
    status = next(r for r in content["rows"] if r["label"] == "template status")
    assert status["warn"] is True


def test_long_bodies_are_clipped():
    groups = build_summary({"campaign_name": "t", "channel": "sms", "body": "x" * 500})
    content = next(g for g in groups if g["title"] == "content")
    body = next(r for r in content["rows"] if r["label"] == "body")
    assert len(body["value"]) <= 161 and body["value"].endswith("…")
