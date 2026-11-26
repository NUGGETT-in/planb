"""the sorted view of one check run (app/presentation.py).

pavan, 26 nov 2026: "the reading is off". a message with no links and a
campaign that could not be read both arrived as "could not verify", so the
panel read as broken when it was fine and as fine when it was not. these tests
pin the four kinds apart, and pin that sorting never drops a check.
"""

from pathlib import Path

import yaml

from app.check_engine import run_checks
from app.presentation import NOT_READY, RULES, build_view

PACK = yaml.safe_load((Path(__file__).resolve().parent.parent / "rulepacks" / "pack_v1.yaml").read_text())
NO_BRIEF = "no brief is attached to this campaign, so there is nothing to check it against."


def _run(fields, not_verified=(), passed=(), matched=True, verdict="clean"):
    return {"fields": fields, "matched": matched, "verdict": verdict, "created_at": 1764150000.0,
            "not_verified": list(not_verified), "context": {"passed": list(passed)}}


def test_every_rule_in_the_pack_has_plain_words():
    """a new rule without a plain name would show up as its id."""
    missing = [r["id"] for r in PACK["rules"] if r["id"] not in RULES]
    assert not missing, f"add these to app/presentation.py RULES: {missing}"
    for rid, (name, problem, where) in RULES.items():
        assert name[0].isupper() and problem[0].isupper() and where, rid


def test_a_message_with_no_links_did_not_apply_rather_than_could_not_run():
    view = build_view(_run({"channel": "push", "body": "hi"},
                           [{"rule_id": "links_resolve", "reason": "missing input: links"}]), [])
    assert view["couldnt_check"] == []
    assert view["didnt_apply"][0]["reason"] == "There are no links in this message"


def test_the_six_sheet_checks_are_one_counted_row_with_a_fix():
    rules = [r["id"] for r in PACK["rules"] if r["id"].startswith("brief_")]
    view = build_view(_run({"channel": "email"}, [{"rule_id": r, "reason": NO_BRIEF} for r in rules]), [])
    assert len(view["didnt_apply"]) == 1
    row = view["didnt_apply"][0]
    assert row["count"] == len(rules) and sorted(row["rule_ids"]) == sorted(rules)
    assert row["name"] == f"{len(rules)} sheet checks"
    assert row["action"] == "connect_sheet"


def test_a_check_waiting_on_a_missing_template_is_not_a_second_problem():
    finding = {"rule_id": "wa_template_chosen", "determinism": "strict", "severity": "high",
               "message": "no whatsapp template is attached. the campaign cannot send without one."}
    view = build_view(_run({"channel": "whatsapp"},
                           [{"rule_id": "wa_template_active", "reason": "missing input: template_status"}],
                           verdict="blocked_findings"), [finding])
    assert view["couldnt_check"] == []
    assert view["didnt_apply"][0]["reason"].startswith("Waits on the step above")
    problem = view["problems"][0]
    assert problem["not_ready"] == NOT_READY["wa_template_chosen"]
    assert problem["title"] == "No WhatsApp template is picked"
    assert problem["where"] == "Content, template"
    assert problem["why"].startswith("No whatsapp template")


def test_a_template_status_missing_with_a_template_picked_is_a_real_gap():
    view = build_view(_run({"channel": "whatsapp", "wa_template_id": "t1"},
                           [{"rule_id": "wa_template_active", "reason": "missing input: template_status"}]), [])
    assert [c["rule_id"] for c in view["couldnt_check"]] == ["wa_template_active"]


def test_an_unrecognised_channel_is_could_not_read_never_clean():
    view = build_view(_run({"campaign_name": "x"}, [{"rule_id": "channel_recognised",
                                                     "reason": "this campaign's channel could not be identified"}],
                           passed=["campaign_named"]), [])
    assert view["read"]["ok"] is False
    assert view["read"]["why"] and view["read"]["todo"]
    assert [p["name"] for p in view["passed"]] == ["Campaign has a name"]


def test_an_unmatched_capture_and_an_incomplete_run_are_could_not_read():
    assert build_view(_run({}, matched=False), [])["read"]["ok"] is False
    assert build_view(_run({"channel": "sms"}, verdict="incomplete"), [])["read"]["ok"] is False


def test_settings_moengage_did_not_load_and_live_links_off_are_real_gaps():
    view = build_view(_run({"channel": "push"}, [
        {"rule_id": "dnd_not_bypassed", "reason": "missing input: bypass_dnd"},
        {"rule_id": "links_resolve", "reason": "live link checks are unavailable on this hosted deployment. x"},
    ]), [])
    reasons = [c["reason"] for c in view["couldnt_check"]]
    assert "do-not-disturb" in reasons[0]
    assert "Live link checks" in reasons[1]


def test_sorting_never_drops_a_check():
    """every not_verified row ends up in exactly one list (or is the one
    could-not-read line). quieter is allowed, silent is not."""
    rows = [{"rule_id": r["id"], "reason": reason} for r in PACK["rules"]
            for reason in ["missing input: links", NO_BRIEF, "missing input: bypass_dnd",
                           "turned off for this workspace: off", "something new the engine says"]]
    view = build_view(_run({"channel": "email"}, rows), [])
    shown = len(view["couldnt_check"]) + sum(r["count"] for r in view["didnt_apply"])
    assert shown == len(rows)


def test_the_engine_reports_which_rules_passed():
    campaign = {"vendor": "demo", "matched": True,
                "fields": {"channel": "sms", "campaign_name": "n", "body": "hello there"}}
    result = run_checks(campaign)
    assert "campaign_named" in result["passed"] and "sms_length" in result["passed"]
    assert result["passed"] == sorted(result["passed"])
    assert len(result["passed"]) == result["checks_run"] - len(result["findings"])


def test_no_links_is_only_claimed_when_the_message_text_was_read():
    row = [{"rule_id": "links_resolve", "reason": "missing input: links"}]
    unread_text = build_view(_run({"channel": "push"}, row), [])
    assert unread_text["didnt_apply"] == []
    assert unread_text["couldnt_check"][0]["reason"] == "The message text was not in what MoEngage loaded"


def test_a_custom_check_says_its_name_once():
    run = _run({"channel": "sms", "body": "x"}, [{"rule_id": "custom_rbi", "reason": "no rbi mention: body was not captured"}])
    run["context"]["custom_checks"] = [{"rule_id": "custom_rbi", "name": "no rbi mention"}]
    row = build_view(run, [])["couldnt_check"][0]
    assert row["name"] == "no rbi mention" and row["reason"] == "Body was not captured"
