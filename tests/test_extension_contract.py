"""the extension contract: the synthetic HAR the panel builds (extension/panel.js
toHar) must flow through the same parse -> extract -> check pipeline as a manual
browser export. this test constructs that exact shape; if either side drifts,
this breaks before a user does."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.check_engine import run_checks  # noqa: E402
from app.extraction import extract_campaign  # noqa: E402
from app.har_parser import parse_har  # noqa: E402

# a draft body in the verified moengage shape, minimal and synthetic.
_DRAFT = {
    "data": {"campaign_draft": {"draft": {
        "campaignName": "extension smoke test",
        "campaignType": "push",
        "IOS": {"title": "hello", "body": ""},
        "bypass_dnd": False,
    }}},
}


def _panel_har(entries: list[tuple[str, dict]]) -> bytes:
    """byte-identical structure to extension/panel.js toHar()."""
    return json.dumps({
        "log": {
            "version": "1.2",
            "creator": {"name": "plan B extension", "version": "0.1.0"},
            "entries": [
                {
                    "request": {"method": "GET", "url": url, "headers": []},
                    "response": {
                        "status": 200, "headers": [],
                        "content": {"mimeType": "application/json",
                                    "text": json.dumps(body),
                                    "size": len(json.dumps(body))},
                    },
                }
                for url, body in entries
            ],
        },
    }).encode()


def test_extension_capture_flows_through_the_pipeline():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/draft/campaigns/get/abc123?x=1", _DRAFT),
    ])
    capture = parse_har(har)
    extracted = extract_campaign(capture, vendor="moengage")
    assert extracted["matched"] is True
    assert extracted["fields"]["campaign_name"] == "extension smoke test"
    assert extracted["fields"]["channel"] == "push"

    verdict = run_checks(extracted, network=False)
    # empty ios body -> a real finding, proving checks ran on the capture
    assert verdict["verdict"] == "blocked_findings"
    assert any("body" in str(f.get("evidence", {})) for f in verdict["findings"])


# the sms draft shape, verified from a live extension capture (aug 2026):
# body under "message", not IOS.body; sender under selectedConnector.
_SMS_DRAFT = {
    "data": {"campaign_draft": {"draft": {
        "campaignName": "sms smoke test",
        "campaignType": "sms",
        "message": "hello from a complete sms campaign",
        "messageType": "TRANS",
        "selectedConnector": {"name": "test sender"},
        "bypass_dnd": False,
    }}},
}


def test_sms_draft_extracts_and_checks_on_its_own_fields():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/draft/campaigns/get/sms1?api=1", _SMS_DRAFT),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["matched"] is True
    assert extracted["fields"]["channel"] == "sms"
    assert extracted["fields"]["body"] == "hello from a complete sms campaign"
    assert extracted["fields"]["sms_sender"] == "test sender"

    verdict = run_checks(extracted, network=False)
    # a complete sms draft must not trip email or whatsapp rules
    assert verdict["verdict"] == "clean"
    assert not any("subject" in f["rule_id"] or "wa_" in f["rule_id"]
                   for f in verdict["findings"])


# the merlin-era rich-push editor (verified from a live capture, aug 2026):
# content nests under ANDROID.moeFeatures.richPush with plain-text backups at
# ANDROID.moeBackup - the backups are what extraction reads.
_RICH_PUSH_DRAFT = {
    "data": {"campaign_draft": {"draft": {
        "campaignName": "rich push smoke test",
        "campaignType": "General Push Campaign",
        "ANDROID": {
            "moeFeatures": {"richPush": {"title": "hey<b>!</b>", "body": "<div>come back</div>"}},
            "moeBackup": {"msgtitle": "hey!", "msg": "come back"},
        },
        "bypass_dnd": False,
    }}},
}


def test_rich_push_editor_content_extracts_from_the_backup_paths():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/draft/campaigns/get/rp1", _RICH_PUSH_DRAFT),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["fields"]["channel"] == "push"
    assert extracted["fields"]["subject"] == "hey!"       # plain text, not the html
    assert extracted["fields"]["body"] == "come back"

    verdict = run_checks(extracted, network=False)
    # the field-test false positive: a filled android-only rich push must not
    # be called empty
    assert not any(f["rule_id"] in ("body_present", "subject_present")
                   for f in verdict["findings"])


# the in-app v4 editor (verified from a real HAR, aug 2026): draft from
# /v3/campaigns/inapp/draft/{id}/partial, everything under data.campaignState
# with {value, isValid} wrappers. the creative is a widget tree, deliberately
# unmapped - so no body rule may claim an in-app body is empty.
_INAPP_DRAFT = {
    "db_name": "x",
    "data": {"campaignState": {
        "stepShellState": {
            "campaignName": {"value": "inapp smoke test", "isValid": True},
            "platforms": {"value": ["Android", "iOS"], "isValid": True},
            "segmentation": {"value": {"included_filters": {"filters": [{}]}}},
        },
        "campaignShellState": {
            "triggerType": {"value": "APP_OPEN", "isValid": True},
            "campaignPriority": {"value": 3, "isValid": True},
        },
    }},
}


def test_inapp_draft_extracts_and_never_claims_an_empty_body():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v3/campaigns/inapp/draft/abc123def456/partial",
         _INAPP_DRAFT),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["matched"] is True
    assert extracted["fields"]["channel"] == "inapp"
    assert extracted["fields"]["campaign_name"] == "inapp smoke test"
    # identity comes from the url segment after 'draft', for acknowledgements
    assert extracted["fields"]["campaign_id"] == "abc123def456"
    assert extracted["fields"]["inapp_trigger"] == "APP_OPEN"

    verdict = run_checks(extracted, network=False)
    # the widget-tree body is unmapped; the false-positive class stays dead
    assert not any(f["rule_id"] == "body_present" for f in verdict["findings"])


# the email draft shape, verified from a live extension capture (aug 2026):
# campaignType "Email Campaign", subject/body under email_subject/email_content.
_EMAIL_DRAFT = {
    "data": {"campaign_draft": {"draft": {
        "campaignName": "email smoke test",
        "campaignType": "Email Campaign",
        "email_subject": "welcome aboard",
        "email_content": "hello and welcome",
        "email_preview_text": "your account is ready",
        "email_sender_name": "test sender",
        "email_from_id": "sender@example.com",
    }}},
}


def test_email_draft_extracts_and_checks_on_its_own_fields():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/draft/campaigns/get/em1?api=1", _EMAIL_DRAFT),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["matched"] is True
    assert extracted["fields"]["channel"] == "email"
    assert extracted["fields"]["subject"] == "welcome aboard"
    assert extracted["fields"]["body"] == "hello and welcome"

    verdict = run_checks(extracted, network=False)
    # a complete email draft must be clean - no sms or whatsapp rules tripped
    assert verdict["verdict"] == "clean"


def test_extension_har_with_no_matching_response_is_incomplete():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/unrelated/endpoint", {"data": {}}),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["matched"] is False
