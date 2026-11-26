"""phase 1 pipeline: har parsing, ruleset extraction, the check engine's contract,
and the surface. all offline; the synthetic demo vendor exercises the machinery."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import check_engine  # noqa: E402
from app.check_engine import run_checks  # noqa: E402
from app.extraction import dotted_get, extract_campaign  # noqa: E402
from app.har_parser import parse_har  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "demo.har").read_bytes()


def _extracted():
    return extract_campaign(parse_har(FIXTURE), vendor="demo")


# --- har parsing -------------------------------------------------------------


def test_har_parses_and_finds_json_responses():
    capture = parse_har(FIXTURE)
    assert len(capture.responses) == 3
    json_only = capture.json_responses()
    assert len(json_only) == 1
    assert json_only[0].url.endswith("/api/campaigns/42")


def test_non_har_files_are_refused_plainly():
    with pytest.raises(ValueError, match="network tab"):
        parse_har(b"this is not json")
    with pytest.raises(ValueError, match="no log.entries"):
        parse_har(b'{"hello": "world"}')


# --- extraction --------------------------------------------------------------


def test_demo_ruleset_extracts_the_campaign():
    extracted = _extracted()
    assert extracted["matched"] is True
    fields = extracted["fields"]
    assert fields["campaign_name"] == "diwali cashback blast"
    assert fields["channel"] == "email"
    assert fields["audience_count"] == 48210
    assert fields["links"] == ["https://example.com/offer"]


MOENGAGE_FIXTURE = (Path(__file__).parent / "fixtures" / "moengage_draft.har").read_bytes()


def test_moengage_ruleset_extracts_a_push_draft():
    # the fixture is synthetic data in the response shape verified against a real
    # capture from the moengage dashboard (august 2026).
    extracted = extract_campaign(parse_har(MOENGAGE_FIXTURE), vendor="moengage")
    assert extracted["matched"] is True
    fields = extracted["fields"]
    assert fields["campaign_name"] == "synthetic push draft"
    assert fields["channel"] == "push"  # derived from "General Push Campaign"
    assert fields["subject"] == "hello {{first_name}}"
    assert fields["segment_filters"]["filter_operator"] == "and"
    assert fields["bypass_dnd"] is True


MOENGAGE_WA_FIXTURE = (Path(__file__).parent / "fixtures" / "moengage_whatsapp.har").read_bytes()


def test_whatsapp_draft_extraction_joins_draft_and_template():
    extracted = extract_campaign(parse_har(MOENGAGE_WA_FIXTURE), vendor="moengage")
    fields = extracted["fields"]
    assert fields["channel"] == "whatsapp"
    assert fields["wa_template_id"] == "aabbccddeeff001122334455"
    # the template's status came from a different response than the draft: the join works.
    assert fields["template_status"] == "PAUSED"
    # the /template_meta/filter response must not pollute the template fields.
    assert fields["template_name"] == "synthetic_template"


def test_whatsapp_verdict_catches_paused_template_and_bypassed_opt_in():
    extracted = extract_campaign(parse_har(MOENGAGE_WA_FIXTURE), vendor="moengage")
    verdict = run_checks(extracted)
    ids = [f["rule_id"] for f in verdict["findings"]]
    assert "wa_template_active" in ids       # PAUSED template
    assert "opt_in_not_bypassed" in ids      # bypass_opt_in_preference: true
    assert "fc_not_ignored" in ids           # ignoreFC: true
    assert "body_present" not in ids         # whatsapp body lives in the template, not the draft
    assert verdict["verdict"] == "blocked_findings"


@pytest.mark.parametrize("order", [(0, 1, 2), (1, 2, 0), (2, 0, 1)])
@pytest.mark.parametrize("selected_status", ["ACTIVE", "PAUSED"])
def test_whatsapp_uses_only_the_saved_drafts_selected_template(order, selected_status):
    har = json.loads(MOENGAGE_WA_FIXTURE)
    draft, selected = har["log"]["entries"][1:]
    body = json.loads(selected["response"]["content"]["text"])
    body["data"]["status"] = selected_status
    selected["response"]["content"]["text"] = json.dumps(body)
    other = json.loads(json.dumps(selected))
    body["data"].update(id="0" * 24, name="unselected template",
                        status="PAUSED" if selected_status == "ACTIVE" else "ACTIVE")
    other["request"]["url"] = other["request"]["url"].rsplit("/", 1)[0] + "/" + "0" * 24
    other["response"]["content"]["text"] = json.dumps(body)
    entries = [draft, other, selected]
    har["log"]["entries"] = [entries[i] for i in order]
    extracted = extract_campaign(parse_har(json.dumps(har).encode()), "moengage")
    assert extracted["fields"]["template_name"] == "synthetic_template"
    assert extracted["fields"]["template_status"] == selected_status
    findings = {f["rule_id"] for f in run_checks(extracted)["findings"]}
    assert ("wa_template_active" in findings) == (selected_status == "PAUSED")
    assert other["request"]["url"] not in extracted["sources"]


@pytest.mark.parametrize("selected_id", [None, "0" * 24])
def test_missing_selected_whatsapp_metadata_is_unverified(selected_id):
    har = json.loads(MOENGAGE_WA_FIXTURE)
    draft = har["log"]["entries"][1]
    body = json.loads(draft["response"]["content"]["text"])
    body["data"]["campaign_draft"]["draft"]["whatsapp_data"]["template_id"] = selected_id
    draft["response"]["content"]["text"] = json.dumps(body)
    extracted = extract_campaign(parse_har(json.dumps(har).encode()), "moengage")
    assert "template_status" not in extracted["fields"]
    assert "template_body" not in extracted["fields"]
    assert "wa_template_active" in {r["rule_id"] for r in run_checks(extracted)["not_verified"]}


def test_whatsapp_length_reads_the_template_not_the_empty_draft_body():
    # pack v7's whatsapp_length required `body`, which a whatsapp draft never
    # populates - whatsapp content lives in the template, the same reason
    # body_present excludes whatsapp above. the rule was not_verified on
    # every real whatsapp capture instead of ever running. pack v8 reads
    # template_body, the field the link harvester already trusts.
    extracted = extract_campaign(parse_har(MOENGAGE_WA_FIXTURE), vendor="moengage")
    verdict = run_checks(extracted)
    assert "whatsapp_length" not in {n["rule_id"] for n in verdict["not_verified"]}
    assert "whatsapp_length" not in {f["rule_id"] for f in verdict["findings"]}

    har = json.loads(MOENGAGE_WA_FIXTURE)
    template = har["log"]["entries"][2]
    body = json.loads(template["response"]["content"]["text"])
    body["data"]["meta_data"]["content"]["body"] = "x" * 1025
    template["response"]["content"]["text"] = json.dumps(body)
    extracted = extract_campaign(parse_har(json.dumps(har).encode()), "moengage")
    findings = {f["rule_id"] for f in run_checks(extracted)["findings"]}
    assert "whatsapp_length" in findings


def test_a_whatsapp_templates_button_url_is_not_invisible_to_deeplink_checks():
    """meta_data.content on the real captured template_meta response carries
    header and buttons alongside body, verified present in the fixture (empty
    dicts there, since the synthetic template has neither). neither was read
    anywhere, so a template's call-to-action button url - the "track your
    order" link meta itself renders on the message bubble - could not be
    caught by any link or deeplink rule no matter how broken it was.

    this does not assert meta's exact button schema (only body/status/
    category/language/provider are verified against a real capture); it
    proves the harvester finds a url wherever one sits inside the structure,
    which is why the fix reads the whole sub-object rather than guessing at
    a specific button shape."""
    har = json.loads(MOENGAGE_WA_FIXTURE)
    template = har["log"]["entries"][2]
    body = json.loads(template["response"]["content"]["text"])
    body["data"]["meta_data"]["content"]["buttons"] = {
        "quick_reply": [],
        "call_to_action": [{"type": "URL", "text": "track order",
                            "url": "https://acme.in/track/{{1}}"}],
    }
    template["response"]["content"]["text"] = json.dumps(body)
    extracted = extract_campaign(parse_har(json.dumps(har).encode()), "moengage")
    assert "https://acme.in/track/{{1}}" in extracted["fields"]["links"]

    # {{1}} on a button url is meta's own dynamic-url suffix, filled per
    # message - valid whatsapp, not a broken link. this test used to assert it
    # was flagged, which was the placeholder false positive (30 sep 2026).
    verdict = run_checks(extracted, network=False)
    assert "link_tokens_unresolved" not in {f["rule_id"] for f in verdict["findings"]}

    # the point of the test stands: a button url is visible to the link rules.
    # a placeholder in another platform's syntax is genuinely unfillable.
    body["data"]["meta_data"]["content"]["buttons"]["call_to_action"][0]["url"] = \
        "https://acme.in/track/%%order_id%%"
    template["response"]["content"]["text"] = json.dumps(body)
    extracted = extract_campaign(parse_har(json.dumps(har).encode()), "moengage")
    verdict = run_checks(extracted, network=False)
    assert "link_tokens_unresolved" in {f["rule_id"] for f in verdict["findings"]}


def test_moengage_draft_gets_a_real_verdict():
    extracted = extract_campaign(parse_har(MOENGAGE_FIXTURE), vendor="moengage")
    verdict = run_checks(extracted)
    ids = [f["rule_id"] for f in verdict["findings"]]
    # the synthetic fixture's title says {{first_name}}: well-formed, but not a
    # name moengage knows (that is {{UserAttribute['First Name']}}). since the
    # 30 sep 2026 placeholder fix that is a loud warning, not a block - a
    # draft is supposed to hold placeholders, and v1 blocked valid ones too.
    assert "unrecognised_tokens" in ids
    assert "unresolved_tokens_subject" not in ids
    assert "push_title_length" not in ids  # title fits
    assert verdict["verdict"] == "blocked_findings"  # still blocked: dnd bypass


def test_dotted_get_walks_dicts_and_lists():
    obj = {"a": {"b": [{"c": 7}]}}
    assert dotted_get(obj, "a.b.0.c") == 7
    assert dotted_get(obj, "a.missing.c") is None


# --- the check engine's contract --------------------------------------------


def test_finds_the_unresolved_token():
    verdict = run_checks(_extracted())
    ids = [f["rule_id"] for f in verdict["findings"]]
    assert "unresolved_tokens_subject" in ids  # the {{first_name}} in the subject
    assert verdict["verdict"] == "blocked_findings"
    token_finding = next(f for f in verdict["findings"] if f["rule_id"] == "unresolved_tokens_subject")
    assert "{{first_name}}" in token_finding["evidence"]["matches"]


def test_same_capture_twice_gives_identical_verdicts():
    a = run_checks(_extracted())
    b = run_checks(_extracted())
    a.pop("duration_ms"); b.pop("duration_ms")
    assert a == b  # determinism is the product's spine


def test_offline_network_checks_report_could_not_verify():
    verdict = run_checks(_extracted(), network=False)
    reasons = {n["rule_id"]: n["reason"] for n in verdict["not_verified"]}
    assert "links_resolve" in reasons
    assert "offline" in reasons["links_resolve"]


def test_missing_inputs_never_silently_pass():
    thin = {"vendor": "demo", "matched": True, "fields": {"channel": "email", "campaign_name": "x"}}
    verdict = run_checks(thin)
    not_verified_ids = [n["rule_id"] for n in verdict["not_verified"]]
    assert "unresolved_tokens" in not_verified_ids  # requires body, body absent
    finding_ids = [f["rule_id"] for f in verdict["findings"]]
    assert "subject_present" in finding_ids  # no requires: empty subject is a finding


# -------------------------------------------- an unrecognised channel

def test_an_unrecognised_channel_does_not_run_every_channels_rules():
    """a campaign type this ruleset has no `derive` entry for (rcs falling
    outside its contains_map wording, a meta/facebook channel, any future
    moengage campaign type) leaves `channel` empty. the filter used to read
    `if rule_channels and channel and channel not in rule_channels`, which
    only skipped a channel-scoped rule when `channel` was itself truthy - so
    an empty channel ran every channel-scoped rule in the pack at once and
    could be blocked on findings from channels it was never on."""
    fields = {"campaign_name": "unrecognised channel test", "channel": ""}
    verdict = run_checks({"vendor": "moengage", "matched": True, "fields": fields})
    finding_ids = {f["rule_id"] for f in verdict["findings"]}
    # none of these are legitimate on a campaign with no known channel: they
    # are email, push and whatsapp rules that must not fire cross-channel
    assert not finding_ids & {
        "subject_present", "body_present", "wa_template_chosen",
        "email_preview_text_present",
    }
    # and the gap is not just quiet - it is named, once
    channel_notes = [n for n in verdict["not_verified"] if n["rule_id"] == "channel_recognised"]
    assert len(channel_notes) == 1
    assert "channel could not be identified" in channel_notes[0]["reason"]


def test_an_unrecognised_channel_still_gets_the_universal_checks():
    """the fix must not go too far the other way: a campaign with no
    recognised channel still deserves the checks that apply to every
    channel, such as a broken link or an unresolved token."""
    # placeholders moengage cannot fill in at all: another platform's syntax.
    # (a well-formed {{name}} is the advisory unrecognised_tokens rule now.)
    fields = {"campaign_name": "", "channel": "", "body": "buy now %%missing%%",
              "links": ["https://acme.in/p/%%id%%"]}
    verdict = run_checks({"vendor": "moengage", "matched": True, "fields": fields})
    finding_ids = {f["rule_id"] for f in verdict["findings"]}
    assert {"campaign_named", "unresolved_tokens", "link_tokens_unresolved"} <= finding_ids


def test_a_recognised_channel_is_unaffected_by_the_fix():
    """the same filter, exercised on a real channel, must behave exactly as
    before: rules for other channels stay silent, not reported at all."""
    fields = {"campaign_name": "sms channel test", "channel": "sms", "body": "hi there"}
    verdict = run_checks({"vendor": "moengage", "matched": True, "fields": fields})
    all_ids = {f["rule_id"] for f in verdict["findings"]} | {n["rule_id"] for n in verdict["not_verified"]}
    assert "subject_present" not in all_ids  # email-only, must not even appear
    assert "channel_recognised" not in all_ids  # channel was identified


def test_clean_campaign_is_clean():
    fields = {"campaign_name": "clean one", "channel": "sms", "body": "short and complete."}
    verdict = run_checks({"vendor": "demo", "matched": True, "fields": fields})
    assert verdict["verdict"] == "clean"
    assert verdict["findings"] == []


def test_dead_links_become_findings(monkeypatch):
    class _Resp:
        """stands in for an httpx response: the link checker reads the final url
        and the body as well as the status, so the double carries all three."""
        def __init__(self, status, url="https://example.com/offer"):
            self.status_code = status
            self.url = url
            self.headers = {"content-type": "text/html"}
            self.text = "<title>gone</title>"

    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url): return _Resp(404, url)

    monkeypatch.setattr(check_engine.httpx, "Client", _FakeClient)
    verdict = run_checks(_extracted(), network=True)
    link_finding = next(f for f in verdict["findings"] if f["rule_id"] == "links_resolve")
    assert link_finding["evidence"]["dead_links"][0]["status"] == 404


# --- the surface -------------------------------------------------------------


def _client(tmp_path, monkeypatch, org):
    """a test client with the raw archive isolated to tmp_path, signed in as
    a fresh organisation's admin."""
    from fastapi.testclient import TestClient
    from app import server
    monkeypatch.setattr(server, "RAW_DIR", tmp_path / "raw")
    client = TestClient(server.app)
    client.cookies.set("sb-access-token", org["access_token"])
    client.cookies.set("sb-refresh-token", org["refresh_token"])
    client.headers.update({"Authorization": f"Bearer {org['access_token']}",
                           "X-Org-Id": org["org_id"]})
    return client


def test_website_end_to_end(tmp_path, monkeypatch, org):
    # the manual "upload a HAR file" browser form (POST /check) was retired
    # (pavan, 23 sep 2026): the extension's automatic capture, which posts to
    # /api/check exactly like this, is the only way a capture enters the
    # system now. this test drives that door and checks the human-readable
    # verdict page it produces, since the extension only ever sees json.
    client = _client(tmp_path, monkeypatch, org)

    page = client.get("/")
    assert page.status_code == 200 and "run a check" in page.text

    posted = client.post("/api/check", files={"file": ("demo.har", FIXTURE, "application/json")},
                         data={"vendor": "demo"})
    assert posted.status_code == 200
    run_url = f"/runs/{posted.json()['run_id']}"
    result_page = client.get(run_url)
    assert result_page.status_code == 200
    assert "blocked findings" in result_page.text     # the verdict chip
    assert "unresolved tokens subject" in result_page.text
    assert "could not verify" in result_page.text     # the honesty section renders

    # raw before parse: the capture was archived even though checks found problems.
    assert len(list((tmp_path / "raw").iterdir())) == 1

    # the run shows up in history and on the home page's recent list.
    history = client.get("/history")
    assert "diwali cashback blast" in history.text
    home = client.get("/")
    assert "diwali cashback blast" in home.text


def test_api_check_returns_json(tmp_path, monkeypatch, org):
    client = _client(tmp_path, monkeypatch, org)
    result = client.post("/api/check", files={"file": ("demo.har", FIXTURE, "application/json")},
                         data={"vendor": "demo"}).json()
    assert result["capture"]["matched"] is True
    assert result["verdict"] == "blocked_findings"
    assert result["run_id"]
    # the api run is persisted too
    assert client.get(f"/runs/{result['run_id']}").status_code == 200


def test_surface_refuses_garbage(tmp_path, monkeypatch, org):
    client = _client(tmp_path, monkeypatch, org)
    bad = client.post("/api/check", files={"file": ("x.har", b"not a har", "application/json")},
                      data={"vendor": "demo"})
    assert bad.status_code == 422
    missing = client.get("/runs/nope")
    assert missing.status_code == 404


# --- rules 16 and 17: born from a real field-test sms (aug 2026) ---

def _sms_fields(**overrides):
    fields = {"campaign_name": "t", "channel": "sms", "body": "plain gsm body",
              "message_type": "TRANS"}
    fields.update(overrides)
    return {"vendor": "moengage", "matched": True, "fields": fields}


def test_promo_copy_on_trans_route_is_flagged_advisory():
    from app.check_engine import run_checks
    verdict = run_checks(_sms_fields(body="Summer Sale! 50% OFF, offer ends soon"))
    hits = [f for f in verdict["findings"] if f["rule_id"] == "sms_promo_on_trans_route"]
    assert len(hits) == 1
    assert hits[0]["determinism"] == "advisory"
    assert verdict["verdict"] == "advisory_only"  # flagged, never blocked


def test_promo_copy_on_promo_route_is_fine():
    from app.check_engine import run_checks
    verdict = run_checks(_sms_fields(body="Summer Sale! 50% OFF", message_type="PROMO"))
    assert not any(f["rule_id"] == "sms_promo_on_trans_route" for f in verdict["findings"])


def test_missing_route_reports_not_verified_never_guesses():
    from app.check_engine import run_checks
    fields = _sms_fields(body="Summer Sale! 50% OFF")
    del fields["fields"]["message_type"]
    verdict = run_checks(fields)
    assert any(n["rule_id"] == "sms_promo_on_trans_route"
               and "message_type" in n["reason"] for n in verdict["not_verified"])


def test_emoji_that_adds_a_segment_is_flagged_with_the_math():
    from app.check_engine import run_checks
    body = ("Hey there! \U0001f31e Summer greetings to everyone on the list, "
            "this message runs past seventy characters easily.")
    assert len(body) > 70
    verdict = run_checks(_sms_fields(body=body, message_type="PROMO"))
    hits = [f for f in verdict["findings"] if f["rule_id"] == "sms_unicode_cost"]
    assert len(hits) == 1
    assert hits[0]["evidence"]["billed_segments"] == 2
    assert hits[0]["evidence"]["gsm_segments"] == 1
    assert "\U0001f31e" in hits[0]["evidence"]["unicode_chars"]


def test_short_emoji_sms_costs_nothing_extra_so_no_finding():
    from app.check_engine import run_checks
    verdict = run_checks(_sms_fields(body="Hi \U0001f31e", message_type="PROMO"))
    assert not any(f["rule_id"] == "sms_unicode_cost" for f in verdict["findings"])


def test_long_plain_gsm_sms_is_not_a_unicode_finding():
    from app.check_engine import run_checks
    verdict = run_checks(_sms_fields(body="a" * 120, message_type="PROMO"))
    assert not any(f["rule_id"] == "sms_unicode_cost" for f in verdict["findings"])


# --- pack v3: email polish rules, channel in the api response ---

def test_empty_preview_text_is_flagged_advisory_on_email_only():
    from app.check_engine import run_checks
    email = {"vendor": "moengage", "matched": True, "fields": {
        "campaign_name": "t", "channel": "email", "subject": "hi",
        "body": "hello", "email_preview_text": ""}}
    verdict = run_checks(email)
    hits = [f for f in verdict["findings"] if f["rule_id"] == "email_preview_text_present"]
    assert len(hits) == 1 and hits[0]["determinism"] == "advisory"
    # never fires off-channel
    sms = {"vendor": "moengage", "matched": True, "fields": {
        "campaign_name": "t", "channel": "sms", "body": "hello", "message_type": "PROMO"}}
    assert not any(f["rule_id"] == "email_preview_text_present"
                   for f in run_checks(sms)["findings"])


def test_long_subject_is_flagged_with_the_numbers():
    from app.check_engine import run_checks
    email = {"vendor": "moengage", "matched": True, "fields": {
        "campaign_name": "t", "channel": "email", "body": "hello",
        "subject": "a" * 75, "email_preview_text": "x"}}
    hits = [f for f in run_checks(email)["findings"] if f["rule_id"] == "email_subject_length"]
    assert len(hits) == 1
    assert "75" in hits[0]["message"] and "60" in hits[0]["message"]


def _moengage_draft(draft: dict):
    """one captured moengage draft response, shaped like the extension's har."""
    har = {"log": {"version": "1.2", "creator": {"name": "test"}, "entries": [{
        "request": {"method": "GET", "url": "https://dashboard-01.moengage.com/draft/campaigns/get/"
                    + "6af0308d394965cbea08c487?api=1", "headers": []},
        "response": {"status": 200, "headers": [], "content": {
            "mimeType": "application/json",
            "text": json.dumps({"data": {"campaign_draft": {"draft": draft}}})}}}]}}
    return extract_campaign(parse_har(json.dumps(har).encode()), vendor="moengage")


def test_an_event_triggered_v4_push_is_read_as_push():
    """26 nov 2026, a real capture: 'Autotrigger Campaign' names no channel, and
    the v4 editor keeps push copy at ANDROID.msgtitle/msg. it read as an
    unknown campaign type, so no push check ran."""
    fields = _moengage_draft({"campaignName": "AdidasProductview", "campaignType": "Autotrigger Campaign",
                              "ANDROID": {"msgtitle": "New shoes for you", "msg": "Tap to see them"}})["fields"]
    assert fields["channel"] == "push"
    assert fields["subject"] == "New shoes for you"
    assert fields["body"] == "Tap to see them"


def test_a_label_that_names_the_channel_still_wins_over_the_content():
    fields = _moengage_draft({"campaignType": "Email Campaign", "email_subject": "Hi",
                              "ANDROID": {"msgtitle": "stray push block"}})["fields"]
    assert fields["channel"] == "email"


def _push_title(title: str) -> dict:
    campaign = {"vendor": "moengage", "matched": True,
                "fields": {"channel": "push", "campaign_name": "n", "subject": title, "body": "b"}}
    result = run_checks(campaign)
    return {"finding": [f for f in result["findings"] if f["rule_id"] == "push_title_length"],
            "unverified": [n for n in result["not_verified"] if n["rule_id"] == "push_title_length"],
            "passed": "push_title_length" in result["passed"]}


LOGIC = ("{% if ProductSet.product_recommendations %}{% for p in ProductSet.product_recommendations %}"
         "{% endfor %}{% else %}MOE_NOT_SEND{% endif %}")


def test_template_logic_does_not_count_towards_a_length_limit():
    """26 nov 2026, a real capture: a 218-character push title was 36 visible
    characters plus one first name; the rest was {% if %} logic that prints
    nothing. it was flagged as too long for phones."""
    out = _push_title("hi {{UserAttribute['First Name']|default('there')}} see other shoes you like " + LOGIC)
    assert out["passed"] and not out["finding"] and not out["unverified"]


def test_visible_copy_over_the_limit_is_still_a_finding():
    out = _push_title("x" * 70 + " {{UserAttribute['First Name']|default('there')}}" + LOGIC)
    assert out["finding"]
    assert "at least 70" in out["finding"][0]["message"]


def test_a_templated_line_too_close_to_call_says_so_rather_than_passing():
    out = _push_title("y" * 60 + " {{UserAttribute['First Name']|default('there')}}")
    assert out["unverified"] and not out["passed"] and not out["finding"]
    assert "personal detail" in out["unverified"][0]["reason"]


def test_a_plain_line_is_measured_exactly_as_before():
    assert _push_title("z" * 66)["finding"]
    assert _push_title("z" * 65)["passed"]
