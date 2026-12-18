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


@pytest.mark.parametrize("channel", demo.CHANNELS)
def test_every_rule_gets_exactly_one_status(channel):
    v = public_demo.check(channel)
    assert len(v["checks"]) == len(public_demo._rules())
    statuses = [c["status"] for c in v["checks"]]
    assert statuses.count("passed") + statuses.count("failed") == v["checks_run"]
    assert {c["rule_id"] for c in v["checks"] if c["status"] == "failed"} == {f["rule_id"] for f in v["findings"]}
    assert {c["rule_id"] for c in v["checks"] if c["status"] == "could_not_verify"} == {n["rule_id"] for n in v["not_verified"]}


def test_squares_come_in_question_order_and_every_rule_has_a_group():
    s = public_demo.scenarios()
    assert sum(g["count"] for g in s["groups"]) == len(s["checks"]) == 28
    assert [c["group"] for c in s["checks"]] == sorted((c["group"] for c in s["checks"]),
                                                        key=["briefed", "reach", "read", "tap"].index)
    assert public_demo.check("sms")["findings"][0]["fix_in"] == "content \u203a message body"
