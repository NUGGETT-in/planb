"""
placeholders read the way moengage reads them.

found on real captures, 30 sep 2026: the v1 token rule blocked every
personalised campaign, because a draft is supposed to hold placeholders and v1
treated any {{...}} as unresolved. the real email that exposed it carried only
valid moengage tokens, most with |default('') fallbacks, and came back blocked
as high severity with a rupee figure attached. these tests pin the corrected
reading, using those real placeholder shapes (attribute names only - no
customer content).
"""

import json
from pathlib import Path

import pytest

from app.check_engine import run_checks
from app.personalisation import analyse

GRAMMAR = json.loads((Path(__file__).resolve().parent.parent / "rulesets" / "moengage.json")
                     .read_text(encoding="utf-8"))["personalisation"]

# the placeholders from the real email that was wrongly blocked.
REAL_EMAIL = ("{{ UserAttribute['Email'] }} {{UserAttributeIDString|default('')|urlencode}} "
              "{{UserAttributeSentDate|default('')|urlencode}} "
              "{{UserAttributeSignature|default('')|urlencode}} "
              "{{UserAttributeTags|default('')|urlencode}}")


def verdict(body, subject="order update", links=None, vendor="moengage"):
    fields = {"channel": "push", "campaign_name": "x", "body": body, "subject": subject}
    if links is not None:
        fields["links"] = links
    return run_checks({"vendor": vendor, "fields": fields})


def rules(result, determinism=None):
    return {f["rule_id"] for f in result["findings"]
            if determinism is None or f["determinism"] == determinism}


# --- valid moengage personalisation never blocks ---------------------------

@pytest.mark.parametrize("body", [
    "Hi {{UserAttribute['First Name']|default('there')}}, your order shipped.",
    "{# a note for the team #}Your order shipped.",
    "{% for p in ProductSet %}{{ p.name }}{% endfor %} is back in stock",
    "{% set aux = UserAttribute['uid']|getAuxData('dues') %}Hi {{aux.First_Name|default('User')}}",
    "Hi {{UserAttribute['First Name']|default('MOE_NOT_SEND')}}",
    "Hi {{ UserAttribute[\"First Name\"] | default(\"there\") }}",
    "Your code is {{1}}",  # meta's own whatsapp template variables
    "Your order shipped.",
])
def test_valid_personalisation_is_clean(body):
    result = verdict(body)
    assert result["verdict"] == "clean", result["findings"]


def test_the_real_email_that_was_wrongly_blocked_is_no_longer_blocked():
    result = verdict(REAL_EMAIL)
    assert result["verdict"] != "blocked_findings"
    assert not rules(result, "strict")
    # it does get one true, advisory finding: {{ UserAttribute['Email'] }} has
    # no fallback, and moengage does not send a message containing a null.
    assert rules(result) == {"personalisation_fallback"}


def test_email_css_braces_are_not_placeholders():
    """html email bodies carry css, and minified media queries end in }}. a
    lone closer is printed as text by jinja - flagging it would block nearly
    every html email. caught in review before it shipped, 30 sep 2026."""
    body = ("<style>@media only screen and (max-width:600px){.hero{width:100%!important}}"
            "td{padding:0}</style><p>Hi {{UserAttribute['First Name']|default('there')}}</p>")
    result = verdict(body)
    assert result["verdict"] == "clean", result["findings"]


def test_a_valid_personalised_link_is_not_a_broken_link():
    link = "https://shop.example.com/t?u={{UserAttribute['ID']|default('')|urlencode}}"
    result = verdict("Track: " + link, links=[link])
    assert "link_tokens_unresolved" not in rules(result)
    assert result["verdict"] == "clean"


def test_a_valid_placeholder_carries_no_rupee_figure():
    """the fake saving was the worst part of the false positive: it made a
    wrong alarm look like a measured loss."""
    history = [{"channel": "push", "metrics": {"sent": 240000}}]
    result = run_checks({"vendor": "moengage", "fields": {
        "channel": "push", "campaign_name": "x", "subject": "s",
        "body": "Hi {{UserAttribute['First Name']}}, your order shipped."}}, history=history)
    assert result["estimated_saving_paise"] == 0


# --- what must still be caught ----------------------------------------------

@pytest.mark.parametrize("body", [
    "Hi {{UserAttribute['First Name'], 40% off",   # unclosed
    "Hi {{ }}, 40% off",                            # empty
    "Hi %%first_name%%, 40% off",                   # another platform's syntax
    "Hi ${first_name}, 40% off",                    # another platform's syntax
    "{% if UserAttribute['vip'] %}vip offer {% if", # unclosed statement
    "{% if UserAttribute['vip'] %}vip offer",       # if with no endif
    "{% for p in ProductSet %}{{ p.name }}",         # for with no endfor
])
def test_placeholders_the_platform_cannot_fill_in_still_block(body):
    result = verdict(body)
    assert "unresolved_tokens" in rules(result, "strict")
    assert result["verdict"] == "blocked_findings"


def test_an_unknown_name_is_a_loud_warning_not_a_block():
    result = verdict("Hi {{user_name}}, 40% off")
    assert rules(result) == {"unrecognised_tokens"}
    assert result["verdict"] == "advisory_only"
    finding = result["findings"][0]
    assert finding["severity"] == "high"
    assert "{{user_name}}" in finding["message"]


def test_a_missing_fallback_is_named():
    result = verdict("Hi {{UserAttribute['First Name']}}!")
    finding = next(f for f in result["findings"] if f["rule_id"] == "personalisation_fallback")
    assert finding["determinism"] == "advisory"
    assert "UserAttribute['First Name']" in finding["message"]
    assert "|default" in finding["message"]


def test_a_broken_placeholder_in_a_link_is_a_broken_link():
    link = "https://shop.example.com/t?u=%%user_id%%"
    result = verdict("Track: " + link, links=[link])
    assert "link_tokens_unresolved" in rules(result, "strict")


def test_a_name_set_in_the_body_is_valid_in_a_link():
    body = ("{% set aux = UserAttribute['uid']|getAuxData('orders') %}"
            "Track: https://shop.example.com/o/{{aux.order_id|default('')}}")
    result = verdict(body, links=["https://shop.example.com/o/{{aux.order_id|default('')}}"])
    assert "unrecognised_tokens" not in rules(result)


# --- vendors with no described grammar keep the original reading ------------

def test_without_a_grammar_every_placeholder_is_still_reported():
    result = verdict("hi {{first_name}}", vendor="demo")
    assert "unresolved_tokens" in rules(result, "strict")


def test_without_a_grammar_the_advisory_rules_say_they_could_not_judge():
    result = verdict("hi {{first_name}}", vendor="demo")
    unverified = {n["rule_id"] for n in result["not_verified"]}
    assert {"unrecognised_tokens", "personalisation_fallback"} <= unverified


def test_without_placeholders_the_advisory_rules_have_nothing_to_judge():
    result = verdict("plain text", vendor="demo")
    unverified = {n["rule_id"] for n in result["not_verified"]}
    assert not {"unrecognised_tokens", "personalisation_fallback"} & unverified


# --- the analyser directly -------------------------------------------------

def test_analyse_is_deterministic_and_deduplicates():
    text = "{{user_name}} {{user_name}} {{UserAttribute['A']}}"
    first, second = analyse(text, GRAMMAR), analyse(text, GRAMMAR)
    assert first == second
    assert first["unrecognised"] == ["{{user_name}}"]
    assert first["no_fallback"] == ["{{UserAttribute['A']}}"]


def test_analyse_reads_lists_of_links():
    found = analyse(["https://a.in/{{UserAttribute['x']|default('')}}", "https://b.in/%%y%%"], GRAMMAR)
    assert found["broken"] == ["%%y%%"]
    assert not found["unrecognised"]
