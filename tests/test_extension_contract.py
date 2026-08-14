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


def test_extension_har_with_no_matching_response_is_incomplete():
    har = _panel_har([
        ("https://dashboard-01.moengage.com/v1/unrelated/endpoint", {"data": {}}),
    ])
    extracted = extract_campaign(parse_har(har), vendor="moengage")
    assert extracted["matched"] is False
