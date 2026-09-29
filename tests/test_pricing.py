"""
what catching a problem was worth, and the refusal to guess when it cannot be said.

these tests exist because a rupee figure is the one number a customer will
argue with. every one of them is about the figure being defensible rather than
being large: sized on the customer's own history, computed by a formula in the
rule, and absent - loudly - when there is no basis for it.
"""

from app.check_engine import run_checks
from app.pricing import audience_from_history, quantity, rupees, value_finding

SMS_HISTORY = [
    {"channel": "sms", "metrics": {"sent": 180000}},
    {"channel": "sms", "metrics": {"sent": 240000}},
    {"channel": "sms", "metrics": {"sent": 300000}},
    {"channel": "email", "metrics": {"sent": 9_000_000}},
]

# 134 characters with one emoji: gsm-7 would bill 1 segment, ucs-2 bills 2.
LONG_SMS = ("Diwali sale is live \U0001F389 flat 50 percent off everything in store and "
            "online, today only, use code DIWALI50 at checkout to claim yours now")


def _campaign(body=LONG_SMS, channel="sms"):
    return {"vendor": "moengage",
            "fields": {"channel": channel, "campaign_name": "diwali blast", "body": body}}


# --- sizing ----------------------------------------------------------------


def test_the_audience_comes_from_the_accounts_own_history_for_that_channel():
    sized = audience_from_history(SMS_HISTORY, "sms")
    assert sized["basis"] == "history"
    assert sized["size"] == 240000                  # the median of the three sms rows
    assert "your own sms history" in sized["note"]
    # the 9-million email campaign must not leak into an sms estimate.
    assert "9,000,000" not in sized["note"]


def test_the_median_is_used_so_one_giant_campaign_cannot_distort_the_estimate():
    """the real account has an 11.8-million-send campaign in it. a mean would
    put every sms estimate an order of magnitude away from typical, and an
    indefensible figure is worse than no figure."""
    with_whale = SMS_HISTORY + [{"channel": "sms", "metrics": {"sent": 11_808_645}}]
    sized = audience_from_history(with_whale, "sms")
    assert sized["size"] == 270000                  # median of 180k/240k/300k/11.8m
    mean = (180000 + 240000 + 300000 + 11_808_645) / 4
    assert sized["size"] < mean / 10


def test_a_channel_with_no_history_is_reported_not_guessed():
    sized = audience_from_history(SMS_HISTORY, "whatsapp")
    assert sized["basis"] == "none"
    assert sized["size"] == 0
    assert "no collected whatsapp history" in sized["note"]


def test_the_denominator_matches_the_audits_own_rule():
    """some campaign types report attempted only. the audit uses
    max(sent, attempted); so does this, or the two would disagree about one
    campaign in the same product."""
    rows = [{"channel": "sms", "metrics": {"attempted": 50000, "sent": 0}}]
    assert audience_from_history(rows, "sms")["size"] == 50000


# --- valuing ---------------------------------------------------------------


def test_an_emoji_in_a_long_sms_is_priced_from_the_extra_segments():
    verdict = run_checks(_campaign(), history=SMS_HISTORY)
    found = [f for f in verdict["findings"] if f["rule_id"] == "sms_unicode_cost"]
    assert found, "the unicode rule should fire on a 134-char sms with an emoji"
    finding = found[0]

    # 1 extra segment x 240,000 recipients x 25 paise
    assert finding["estimated_saving_paise"] == 1 * 240000 * 25
    assert "1 extra billed segment" in finding["cost_math"]
    assert "240,000 recipients" in finding["cost_math"]
    assert "your own sms history" in finding["cost_math"]


def test_a_short_sms_with_an_emoji_costs_nothing_and_says_nothing():
    """under 70 characters the emoji changes the encoding but not the bill.
    reporting a saving there would be inventing one."""
    verdict = run_checks(_campaign(body="flat 50% off \U0001F389 today"), history=SMS_HISTORY)
    assert not [f for f in verdict["findings"] if f["rule_id"] == "sms_unicode_cost"]


def test_without_history_the_finding_stands_but_carries_no_figure():
    """the check still fires. what changes is that the product declines to put
    a number on it, and says why - a zero meaning "we don't know" and a zero
    meaning "this is free" must never look the same."""
    verdict = run_checks(_campaign(), history=[])
    finding = [f for f in verdict["findings"] if f["rule_id"] == "sms_unicode_cost"][0]

    assert finding["estimated_saving_paise"] == 0
    assert "cost_math" not in finding
    assert "no collected sms history" in finding["cost_unknown"]
    assert verdict["sizing_basis"] == "none"


def test_a_rule_with_no_cost_block_is_left_alone_entirely():
    """the compliance rules are legal exposure, not a per-message charge.
    dressing one as a rupee figure would make every number in the product
    arguable."""
    campaign = {"vendor": "moengage", "fields": {
        "channel": "sms", "campaign_name": "x", "body": "a plain message",
        "bypass_dnd": True}}
    verdict = run_checks(campaign, history=SMS_HISTORY)
    for finding in verdict["findings"]:
        if finding["rule_id"] == "dnd_not_bypassed":
            assert finding["estimated_saving_paise"] == 0
            assert "cost_math" not in finding
            assert "cost_unknown" not in finding, "a rule with no cost model explains nothing"
            return
    raise AssertionError("the dnd rule should have fired")


def test_an_unknown_cost_model_is_reported_rather_than_silently_zero():
    rule = {"id": "made_up", "cost": {"model": "vibes"}}
    valued = value_finding(rule, {"evidence": {}}, "sms",
                           {"basis": "history", "size": 1000, "note": "n"}, {"rates": {}, "default": 10})
    assert valued["paise"] == 0
    assert "unknown cost model" in valued["why_not"]


def test_the_run_total_is_the_sum_of_its_findings():
    verdict = run_checks(_campaign(), history=SMS_HISTORY)
    assert verdict["estimated_saving_paise"] == sum(
        f["estimated_saving_paise"] for f in verdict["findings"])
    assert verdict["estimated_saving_paise"] > 0


def test_the_same_capture_priced_twice_gives_the_same_figure():
    """determinism is a hard line, and money is the part of a verdict a
    customer would notice moving."""
    first = run_checks(_campaign(), history=SMS_HISTORY)
    second = run_checks(_campaign(), history=SMS_HISTORY)
    assert first["estimated_saving_paise"] == second["estimated_saving_paise"]
    assert [f.get("cost_math") for f in first["findings"]] == \
           [f.get("cost_math") for f in second["findings"]]


def test_quantity_refuses_evidence_it_cannot_use():
    assert quantity("extra_segments", {}, 1000) is None
    assert quantity("extra_segments", {"billed_segments": 2, "gsm_segments": 1}, 1000) == 1000
    assert quantity("extra_segments", {"billed_segments": 1, "gsm_segments": 1}, 1000) == 0
    assert quantity("wasted_sends", {}, 1000) == 1000
    assert quantity("nonsense", {}, 1000) is None


# --- how the figure reads --------------------------------------------------


def test_figures_are_written_the_way_they_are_said_in_the_room():
    assert rupees(0) == "₹0"
    assert rupees(-5) == "₹0"
    assert rupees(45000) == "₹450"
    assert rupees(1_00_000 * 100) == "₹1.00 lakh"
    assert rupees(311_05_51_012) == "₹3.11 crore"


def test_an_acknowledged_finding_stops_counting_towards_the_saving():
    """a marketer who marked something intentional has decided to send it.
    claiming credit for a saving they declined would be a lie in our favour."""
    from app.acknowledge import decorate_run

    verdict = run_checks(_campaign(), history=SMS_HISTORY)
    priced = [f["rule_id"] for f in verdict["findings"] if f["estimated_saving_paise"] > 0]
    assert priced, "need at least one priced finding for this test to mean anything"

    before = decorate_run(verdict, [])
    after = decorate_run(verdict, priced)
    assert before["saving_paise"] > 0
    assert after["saving_paise"] == 0
    # but it is still on screen, greyed and sunk, never removed.
    assert len(after["findings"]) == len(before["findings"])


def test_a_channel_with_no_known_rate_is_not_priced_at_a_guess():
    """in-app messages and connectors have no per-message price. until 30 sep
    2026 they were silently priced at a default 10 paise."""
    history = [{"channel": "inapp", "metrics": {"sent": 50000}}]
    verdict = run_checks({"vendor": "moengage", "fields": {
        "channel": "inapp", "campaign_name": "x", "body": "Hi %%name%%"}}, history=history)
    priced = [f for f in verdict["findings"] if f["estimated_saving_paise"]]
    assert not priced
    unknown = [f for f in verdict["findings"] if f.get("cost_unknown")]
    assert unknown and "no per-message rate is known" in unknown[0]["cost_unknown"]
