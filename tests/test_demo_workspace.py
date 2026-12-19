"""the demo workspace: sample runs through the real engine, no sign-in."""
from fastapi.testclient import TestClient

from api.index import app
from app import demo_workspace

client = TestClient(app)


def test_every_sample_run_has_a_real_verdict_and_a_status_per_rule():
    ws = demo_workspace.workspace()
    assert ws["totals"]["runs"] == len(ws["runs"]) >= 6
    for summary in ws["runs"]:
        run = demo_workspace.run_detail(summary["id"])
        assert run["verdict"] in {"clean", "blocked_findings", "advisory_only", "incomplete"}
        assert len(run["checks"]) == demo_workspace.rules()["total"]
        assert sum(summary["counts"].values()) == len(run["checks"])


def test_the_story_pair_blocks_then_clears():
    assert demo_workspace.run_detail("run-107")["verdict"] == "blocked_findings"
    assert demo_workspace.run_detail("run-108")["verdict"] == "clean"


def test_a_run_with_no_brief_row_says_so_rather_than_passing_the_brief_checks():
    run = demo_workspace.run_detail("run-101")
    unverified = {n["rule_id"] for n in run["not_verified"]}
    assert "brief_offer_matches" in unverified
    assert not run["brief_matched"]


def test_runs_are_listed_newest_first():
    stamps = [r["checked_at"] for r in demo_workspace.workspace()["runs"]]
    assert stamps == sorted(stamps, reverse=True)


def test_the_same_run_checked_twice_is_identical():
    demo_workspace._runs.cache_clear()
    first = demo_workspace.run_detail("run-105")
    demo_workspace._runs.cache_clear()
    second = demo_workspace.run_detail("run-105")
    strip = lambda r: {k: v for k, v in r.items() if k != "duration_ms"}
    assert strip(first) == strip(second)


def test_api_routes():
    assert client.get("/api/workspace").status_code == 200
    assert client.get("/api/workspace/runs/run-107").json()["findings"]
    assert client.get("/api/workspace/runs/nope").status_code == 404
    assert client.get("/api/workspace/briefs").json()["briefs"][0]["rows"]
    rules = client.get("/api/workspace/rules").json()
    assert rules["total"] == 28 and not rules["ungrouped"]
