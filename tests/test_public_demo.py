"""the public demo: real engine, synthetic campaigns, no database."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.index import app  # noqa: E402
from app import demo, public_demo  # noqa: E402

client = TestClient(app)


@pytest.mark.parametrize("channel", demo.CHANNELS)
def test_the_wrong_offer_is_blocked_and_the_brief_offer_passes(channel):
    wrong = public_demo.check(channel)
    assert wrong["verdict"] == "blocked_findings"
    assert "brief_offer_matches" in [f["rule_id"] for f in wrong["findings"]]

    fixed_body = demo.fields(channel, corrected=True)["content"]["body"]
    fixed = public_demo.check(channel, body=fixed_body)
    assert fixed["verdict"] == "clean"
    assert fixed["brief_matched"] is True


def test_same_input_same_verdict():
    a = public_demo.check("sms", body="Save 30% this weekend. Use WEEKEND. Terms apply.")
    b = public_demo.check("sms", body="Save 30% this weekend. Use WEEKEND. Terms apply.")
    for v in (a, b):
        v.pop("duration_ms")
    assert a == b


def test_checks_that_cannot_run_are_reported_not_hidden():
    # the demo runs offline, so link checks cannot verify; they must say so.
    assert public_demo.check("email")["not_verified"]


def test_bad_input_is_refused_plainly():
    with pytest.raises(ValueError):
        public_demo.check("rcs")
    with pytest.raises(ValueError):
        public_demo.check("sms", body="x" * (public_demo.MAX_TEXT + 1))


def test_api_routes():
    assert client.get("/api/health").json() == {"ok": True}
    s = client.get("/api/demo/scenarios").json()
    assert [x["channel"] for x in s["scenarios"]] == list(demo.CHANNELS)
    r = client.post("/api/demo/check", json={"channel": "push"})
    assert r.status_code == 200 and r.json()["verdict"] == "blocked_findings"
    assert client.post("/api/demo/check", json={"channel": "fax"}).status_code == 422
