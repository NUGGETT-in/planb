"""the check catalog (documentation/11-check-catalog.md, 26 nov 2026).

pavan: "act as a master CRM manager ... add all of those as part of the QA
check, for each and every channel." each test pins one new check firing on the
mistake it exists for and staying quiet on the healthy version, plus the
workspace overrides that let a company change a check's numbers and
strictness without being able to break its logic.
"""

from pathlib import Path

import pytest

from app.check_engine import apply_overrides, load_rulepack, run_checks, validate_override

ROOT = Path(__file__).resolve().parent.parent


def _run(channel, overrides=None, **fields):
    fields = {"channel": channel, "campaign_name": "n", **fields}
    return run_checks({"vendor": "moengage", "matched": True, "fields": fields}, overrides=overrides)


def _ids(result):
    return {f["rule_id"] for f in result["findings"]}


def _finding(result, rule_id):
    return next(f for f in result["findings"] if f["rule_id"] == rule_id)


def test_leftover_draft_text_blocks_and_a_normal_message_passes():
    bad = _run("sms", body="Hi [insert name], your order TBD is ready", sms_sender="S")
    f = _finding(bad, "leftover_draft_text")
    assert f["determinism"] == "strict" and "[insert name]" in f["message"]
    assert "leftover_draft_text" not in _ids(_run("sms", body="Your order is ready", sms_sender="S"))


def test_a_placeholder_is_not_mistaken_for_draft_filler():
    body = "Hi {{UserAttribute['First Name']|default('there')}}, your order is ready"
    assert "leftover_draft_text" not in _ids(_run("sms", body=body, sms_sender="S"))


def test_repeated_word_warns():
    f = _finding(_run("sms", body="Get the the best deal", sms_sender="S"), "repeated_word")
    assert f["determinism"] == "advisory" and "the the" in f["message"]


def test_http_and_shortener_links_warn_https_own_domain_passes():
    result = _run("sms", body="x", sms_sender="S", links=["http://shop.in/a", "https://bit.ly/x"])
    assert {"links_https", "link_shortener"} <= _ids(result)
    clean = _run("sms", body="x", sms_sender="S", links=["https://shop.in/a"])
    assert not {"links_https", "link_shortener"} & _ids(clean)


def test_a_tap_link_with_no_scheme_blocks():
    """a real capture (26 nov 2026) held 'google.com' as the push tap-through."""
    f = _finding(_run("push", subject="t", body="b", push_click_url="google.com"), "push_tap_destination_valid")
    assert f["determinism"] == "strict" and "google.com" in f["message"]
    for ok in ("https://shop.in/p/1", "myapp://product/1", "{{ProductURL}}", ""):
        assert "push_tap_destination_valid" not in _ids(_run("push", subject="t", body="b", push_click_url=ok)), ok


def test_a_schedule_in_another_time_zone_or_at_night_warns():
    result = _run("push", subject="t", body="b", delivery="later", timezone_offset="+0800", send_clock="11:30 pm")
    assert {"scheduled_timezone", "quiet_hours"} <= _ids(result)
    clean = _run("push", subject="t", body="b", delivery="later", timezone_offset="+0530", send_clock="4:41 pm")
    assert not {"scheduled_timezone", "quiet_hours"} & _ids(clean)


def test_schedule_checks_skip_triggered_campaigns():
    """an event-triggered push carries a time field too, but nothing sends at it."""
    result = _run("push", subject="t", body="b", delivery="trigger", timezone_offset="+0000", send_clock="1:44 am")
    assert not {"scheduled_timezone", "quiet_hours"} & _ids(result)
    assert not {n["rule_id"] for n in result["not_verified"]} & {"scheduled_timezone", "quiet_hours"}


def test_an_unreadable_send_time_is_could_not_verify_never_a_guess():
    result = _run("push", subject="t", body="b", delivery="later", send_clock="soon")
    assert "quiet_hours" in {n["rule_id"] for n in result["not_verified"]}


def test_push_expiry_counts_days_as_hours():
    assert "push_expiry_reasonable" in _ids(_run("push", subject="t", body="b", ttl="5", ttl_unit="day"))
    assert "push_expiry_reasonable" not in _ids(_run("push", subject="t", body="b", ttl="36", ttl_unit="hour"))


def test_title_repeating_body_capitals_and_emojis_warn():
    result = _run("push", subject="BIG SALE TODAY ONLY", body="big sale today only")
    assert {"push_title_repeats_body", "shouting_subject"} <= _ids(result)
    assert "emoji_overload" in _ids(_run("push", subject="Sale 🔥🔥🎉🎁 now", body="b"))
    assert "emoji_overload" not in _ids(_run("push", subject="Sale 🔥 now", body="b"))


def test_free_mail_from_address_blocks_own_domain_passes():
    """a real capture sent from a gmail address."""
    f = _finding(_run("email", subject="s", email_from="brand@gmail.com", email_sender="Brand"), "email_from_free_domain")
    assert f["determinism"] == "strict"
    clean = _run("email", subject="s", email_from="hello@brand.in", email_sender="Brand")
    assert "email_from_free_domain" not in _ids(clean)


def test_sender_name_is_only_judged_when_the_sender_section_loaded():
    result = _run("email", subject="s")
    assert "email_sender_name_set" not in _ids(result)
    assert "email_sender_name_set" in {n["rule_id"] for n in result["not_verified"]}
    assert "email_sender_name_set" in _ids(_run("email", subject="s", email_from="hello@brand.in"))


def test_promotional_email_without_a_category_warns_transactional_does_not():
    promo = _run("email", subject="s", email_content_type="Promotional")
    assert "email_subscription_category_set" in _ids(promo)
    trans = _run("email", subject="s", email_content_type="Transactional")
    assert "email_subscription_category_set" not in _ids(trans)


def test_spam_words_and_repeated_preview_warn():
    result = _run("email", subject="Act now: 100% FREE", email_preview_text="act now: 100% free")
    assert {"spammy_subject", "email_preview_repeats_subject"} <= _ids(result)


def test_an_empty_sender_blocks_sms_and_whatsapp():
    assert "sms_sender_set" in _ids(_run("sms", body="x", sms_sender=""))
    assert "wa_sender_set" in _ids(_run("whatsapp", wa_template_id="t", wa_sender=""))


def test_a_sender_setting_the_capture_never_carried_is_unknown_not_empty():
    result = _run("sms", body="x")
    assert "sms_sender_set" not in _ids(result)
    assert "sms_sender_set" in {n["rule_id"] for n in result["not_verified"]}


def test_every_new_check_is_written_in_the_catalog_doc():
    doc = (ROOT / "documentation" / "11-check-catalog.md").read_text(encoding="utf-8")
    missing = [r["id"] for r in load_rulepack()["rules"] if f"`{r['id']}`" not in doc
               and not r["id"].startswith("brief_") and r["id"] not in _OLDER_RULES_LISTED_TOGETHER]
    assert not missing, f"describe these in documentation/11-check-catalog.md: {missing}"


_OLDER_RULES_LISTED_TOGETHER = {
    "unrecognised_tokens", "unresolved_tokens_subject", "personalisation_fallback",
}


# --- a company's own changes to built-in checks -----------------------------

def _rule(rule_id):
    return next(r for r in load_rulepack()["rules"] if r["id"] == rule_id)


def test_a_company_can_change_a_limit_and_the_finding_quotes_it():
    result = _run("push", subject="x" * 45, body="b", overrides={"push_title_length": {"max": 40}})
    f = _finding(result, "push_title_length")
    assert "40" in f["message"]
    assert "push_title_length" not in _ids(_run("push", subject="x" * 45, body="b"))


def test_a_company_can_turn_a_block_into_a_warning_and_back():
    warned = _run("push", subject="t", body="b", push_click_url="google.com",
                  overrides={"push_tap_destination_valid": {"effect": "warn"}})
    assert warned["verdict"] == "advisory_only"
    raised = _run("push", subject="t", body="b", ttl="5", ttl_unit="day",
                  overrides={"push_expiry_reasonable": {"effect": "block"}})
    assert raised["verdict"] == "blocked_findings"


@pytest.mark.parametrize("override", [
    {"max": "abc"}, {"max": 0}, {"max": 99999}, {"pattern": ".*"}, {"logic": {}}, {"effect": "ignore"},
])
def test_an_edit_can_never_reach_the_logic_or_go_out_of_bounds(override):
    with pytest.raises(ValueError):
        validate_override(_rule("push_title_length"), override)


def test_a_stale_override_is_ignored_rather_than_breaking_the_run():
    rule = _rule("campaign_named")
    assert apply_overrides(rule, {"max": 5})["logic"] == rule["logic"]


def test_every_tunable_default_sits_inside_its_own_bounds():
    for rule in load_rulepack()["rules"]:
        for key, bounds in (rule.get("tunable") or {}).items():
            assert key in rule["logic"], (rule["id"], key)
            assert bounds["min"] <= rule["logic"][key] <= bounds["max"], (rule["id"], key)
            assert bounds.get("label"), (rule["id"], key)


# --- storing a company's edits (no database: a stand-in connection) ---------

class _Conn:
    """records the writes save_override makes; answers the one schema question."""
    def __init__(self, migrated=True, rows=()):
        self.migrated, self.rows, self.writes = migrated, list(rows), []

    def execute(self, sql, params=()):
        self.last = sql
        if "information_schema.columns" in sql:
            return _Result([{"?": 1}] if self.migrated else [])
        if sql.lstrip().upper().startswith("SELECT"):
            return _Result(self.rows)
        self.writes.append((sql, params))
        return _Result([])


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def test_saving_an_edit_stores_only_what_differs_from_the_default():
    from app.custom_checks import save_override
    conn = _Conn()
    saved = save_override(conn, "org", "user", "push_title_length",
                          {"max": "40", "effect": "block", "severity": "medium"})
    assert saved == {"max": 40}  # block and medium are this rule's defaults already
    assert conn.writes and conn.writes[0][1][3].obj == {"max": 40}


def test_back_to_default_stores_an_empty_override():
    from app.custom_checks import save_override
    conn = _Conn()
    assert save_override(conn, "org", "user", "push_title_length", {}) == {}


def test_a_bad_edit_is_refused_before_anything_is_written():
    from app.custom_checks import save_override
    conn = _Conn()
    with pytest.raises(ValueError):
        save_override(conn, "org", "user", "push_title_length", {"max": "5"})
    with pytest.raises(ValueError):
        save_override(conn, "org", "user", "no_such_check", {"max": "40"})
    assert conn.writes == []


def test_before_the_database_update_saving_says_so_and_checks_still_run():
    from app.custom_checks import builtin_settings, save_override
    conn = _Conn(migrated=False, rows=[{"rule_id": "sms_length", "state": "disabled", "version": 2}])
    with pytest.raises(ValueError, match="database update"):
        save_override(conn, "org", "user", "push_title_length", {"max": "40"})
    assert conn.writes == []
    assert builtin_settings(conn, "org") == {"sms_length": {"state": "disabled", "version": 2, "overrides": {}}}


def test_the_catalog_shows_the_running_numbers_and_the_defaults():
    from app.custom_checks import builtin_catalog
    conn = _Conn(rows=[{"rule_id": "push_title_length", "state": "enabled", "version": 3,
                        "overrides": {"max": 40, "effect": "block"}}])
    row = next(c for c in builtin_catalog(conn, "org") if c["id"] == "push_title_length")
    assert row["logic"]["max"] == 40 and row["determinism"] == "strict"
    assert row["defaults"]["logic"]["max"] == 65 and row["overrides"] == {"max": 40, "effect": "block"}


def test_the_checks_page_offers_the_edit_form_and_says_what_changed():
    from jinja2 import Environment, FileSystemLoader
    from app.custom_checks import builtin_catalog
    conn = _Conn(rows=[{"rule_id": "push_title_length", "state": "enabled", "version": 3,
                        "overrides": {"max": 40}}])
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    source = env.loader.get_source(env, "checks.html")[0]
    start = source.index("{% for check in builtins %}")
    block = source[start:source.index('<div class="card empty-state"', start)]
    macros = source[source.index("{% macro controls"):source.index("{% set campaigns")]
    html = env.from_string(macros + block).render(builtins=builtin_catalog(conn, "org"), current_role="admin")
    assert 'action="/checks/builtin"' in html
    assert "changed for your workspace." in html and "characters 40 (default: 65)" in html
    assert "back to default" in html
    readonly = env.from_string(macros + block).render(builtins=builtin_catalog(conn, "org"), current_role="member")
    assert 'action="/checks/builtin"' not in readonly


@pytest.fixture(autouse=True)
def _fresh_schema_answer():
    """overrides_ready remembers a yes for the process; each test asks fresh."""
    import app.custom_checks as cc
    cc._OVERRIDES_READY = False
    yield
    cc._OVERRIDES_READY = False


# --- from the code review, 26 nov 2026 ---------------------------------------

def test_ordinary_words_are_not_draft_filler():
    for body in ("Clear your todo list before Monday", "Miss you, xxx", "tbd means to be decided"):
        assert "leftover_draft_text" not in _ids(_run("sms", body=body, sms_sender="S")), body
    assert "leftover_draft_text" in _ids(_run("sms", body="Use code XXX at checkout", sms_sender="S"))


def test_scheme_only_tap_links_open():
    for ok in ("tel:+911234567890", "mailto:help@brand.in", "intent:#Intent;scheme=app;end"):
        assert "push_tap_destination_valid" not in _ids(_run("push", subject="t", body="b", push_click_url=ok)), ok


def test_a_repeated_word_never_spans_two_fields():
    result = _run("push", subject="Weekend Sale", body="Sale ends Sunday")
    assert "repeated_word" not in _ids(result)


def test_a_time_window_has_to_open_before_it_closes():
    rule = _rule("quiet_hours")
    with pytest.raises(ValueError, match="earliest hour"):
        validate_override(rule, {"from": 22, "to": 7})
    with pytest.raises(ValueError, match="earliest hour"):
        validate_override(rule, {"from": 22})  # past the default latest hour of 21
    assert validate_override(rule, {"from": 9, "to": 20}) == {"from": 9, "to": 20}


def test_a_non_finite_expiry_is_could_not_verify_not_a_crash():
    result = _run("push", subject="t", body="b", ttl="inf", ttl_unit="hour")
    assert "push_expiry_reasonable" in {n["rule_id"] for n in result["not_verified"]}


def test_a_stale_override_does_not_break_the_checks_page():
    from jinja2 import Environment, FileSystemLoader
    from app.custom_checks import builtin_catalog
    conn = _Conn(rows=[{"rule_id": "campaign_named", "state": "enabled", "version": 2,
                        "overrides": {"max": 40}}])
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    source = env.loader.get_source(env, "checks.html")[0]
    start = source.index("{% for check in builtins %}")
    block = source[start:source.index('<div class="card empty-state"', start)]
    macros = source[source.index("{% macro controls"):source.index("{% set campaigns")]
    html = env.from_string(macros + block).render(builtins=builtin_catalog(conn, "org"), current_role="admin")
    assert "changed for your workspace" not in html
