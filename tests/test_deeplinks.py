"""
deeplink checking: harvesting urls out of campaign copy, classifying them, and
following the web ones to see what a recipient actually lands on.

the rules under test exist because a link check that only asks "did something
answer" misses the two failures that actually happen in lifecycle messaging: a
deeplink whose personalisation token never resolved, and a deeplink to a product
that no longer exists, which redirects to the homepage with a cheerful http 200.

two silent passes are guarded here directly, because both were real:
  - a campaign whose only link is an app-scheme deeplink used to report clean
  - a link that answers 200 from the wrong page used to report clean
"""
import json

import pytest

from app import check_engine, deeplinks
from app.check_engine import run_checks
from app.extraction import extract_campaign
from app.har_parser import parse_har


# ------------------------------------------------------------------- doubles

class FakeResponse:
    def __init__(self, status=200, url="https://acme.in/p/1", body="",
                 content_type="text/html; charset=utf-8"):
        self.status_code = status
        self.url = url
        self.text = body
        self.headers = {"content-type": content_type}


def client_returning(mapping, monkeypatch, error_for=()):
    """a fake httpx.Client answering from {requested url: FakeResponse}."""
    class FakeClient:
        def __init__(self, **kw):
            self.kw = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            if url in error_for:
                raise check_engine.httpx.ConnectError("no route to host")
            return mapping.get(url, FakeResponse(url=url))

    monkeypatch.setattr(check_engine.httpx, "Client", FakeClient)
    return FakeClient


def campaign(links, channel="push", **extra):
    fields = {"campaign_name": "deeplink test", "channel": channel,
              "subject": "look", "body": "tap in", "links": links}
    fields.update(extra)
    return {"vendor": "demo", "matched": True, "fields": fields}


def outcome(verdict, rule_id):
    """-> ('finding', f) | ('not_verified', n) | ('passed', None)"""
    for finding in verdict["findings"]:
        if finding["rule_id"] == rule_id:
            return "finding", finding
    for item in verdict["not_verified"]:
        if item["rule_id"] == rule_id:
            return "not_verified", item
    return "passed", None


PAGE = "<title>running shoes</title><p>" + ("real product copy. " * 20) + "</p>"


# ------------------------------------------------------------------ harvesting

def test_urls_are_harvested_out_of_copy_and_html():
    urls = deeplinks.harvest_urls(
        "track it at https://acme.in/track/9182, or open myapp://orders/9182.",
        '<a href="https://acme.in/p/7">shop</a>',
    )
    assert urls == ["https://acme.in/track/9182", "myapp://orders/9182",
                    "https://acme.in/p/7"]


def test_a_trailing_full_stop_is_not_part_of_the_url():
    assert deeplinks.harvest_urls("visit https://acme.in/sale.") == ["https://acme.in/sale"]
    assert deeplinks.harvest_urls("(see https://acme.in/x)") == ["https://acme.in/x"]


def test_an_unresolved_token_inside_a_url_survives_harvesting():
    """truncating at the brace would hide the very url worth reporting."""
    assert deeplinks.harvest_urls(
        "buy https://acme.in/p/{{product_id}} now") == ["https://acme.in/p/{{product_id}}"]


def test_harvesting_reaches_into_the_nested_shapes_copy_arrives_in():
    urls = deeplinks.harvest_urls({"ANDROID": {"moeBackup": {"msg": "go https://acme.in/a"}}},
                                  ["https://acme.in/b"])
    assert urls == ["https://acme.in/a", "https://acme.in/b"]


def test_the_same_url_twice_is_harvested_once():
    assert deeplinks.harvest_urls("https://acme.in/x and https://acme.in/x") == \
        ["https://acme.in/x"]


# ------------------------------ two silent gaps found by adversarial testing

def test_two_urls_glued_by_a_comma_with_no_space_are_not_merged_into_one():
    """a spreadsheet-pasted list, or a character-starved sms, routinely reads
    'https://a.com/x,https://b.com/y' with no space. the old regex swallowed
    the comma as a valid url character and produced one garbled url, silently
    dropping the second link and breaking the first."""
    assert deeplinks.harvest_urls("shop https://acme.in/x,https://acme.in/y now") == \
        ["https://acme.in/x", "https://acme.in/y"]


def test_a_comma_inside_a_query_value_is_not_mistaken_for_two_urls():
    """the comma split only fires when a scheme or www. immediately follows -
    an ordinary comma in a query string must survive untouched."""
    assert deeplinks.harvest_urls("https://acme.in/p?tags=a,b,c") == \
        ["https://acme.in/p?tags=a,b,c"]


def test_a_bare_www_link_with_no_scheme_is_harvested_not_invisible():
    """sms copy routinely drops the protocol to save characters. a link that
    never even enters the harvested list cannot be flagged by any rule - the
    exact silent pass this module exists to prevent."""
    assert deeplinks.harvest_urls("visit www.acme.in/sale for 20% off") == \
        ["www.acme.in/sale"]


def test_bare_www_links_glued_by_a_comma_are_also_split():
    assert deeplinks.harvest_urls("www.acme.in/a,www.acme.in/b") == \
        ["www.acme.in/a", "www.acme.in/b"]


def test_a_scheme_link_and_a_bare_www_link_glued_together_both_survive():
    assert deeplinks.harvest_urls("https://acme.in/a,www.acme.in/b") == \
        ["https://acme.in/a", "www.acme.in/b"]


def test_a_bare_www_link_is_not_a_silent_pass_end_to_end(monkeypatch):
    """it has no scheme, so it classifies as malformed rather than fetchable -
    but it must surface as evidence to check by hand, never disappear."""
    verdict = run_checks(campaign(["visit www.acme.in/sale for the deal"], channel="sms"),
                         network=True)
    state, item = outcome(verdict, "links_resolve")
    assert state == "not_verified"
    assert "www.acme.in/sale" in item["reason"]


def test_a_domain_mentioned_in_prose_with_no_scheme_is_still_surfaced():
    """even a domain that turns out to be a mention rather than a link (no
    scheme) is reported as unopenable evidence rather than dropped - a human
    reviewer, not the harvester, gets to decide it was prose."""
    classified = deeplinks.classify_url("www.forbes.com")
    assert classified["kind"] == deeplinks.KIND_MALFORMED


@pytest.mark.parametrize("url,kind", [
    ("https://acme.in/p/1", deeplinks.KIND_WEB),
    ("http://acme.in", deeplinks.KIND_WEB),
    ("myapp://orders/1", deeplinks.KIND_APP),
    ("intent://scan/#Intent;scheme=zxing;end", deeplinks.KIND_APP),
    ("mailto:care@acme.in", deeplinks.KIND_CONTACT),
    ("tel:+911234", deeplinks.KIND_CONTACT),
    ("notaurl", deeplinks.KIND_MALFORMED),
    ("https://", deeplinks.KIND_MALFORMED),
])
def test_urls_are_classified_by_what_can_open_them(url, kind):
    assert deeplinks.classify_url(url)["kind"] == kind


# ------------------------------------- the token rule, offline and deterministic

def test_a_token_left_in_a_link_is_a_finding_without_any_network():
    verdict = run_checks(campaign(["https://acme.in/p/{{product_id}}"]), network=False)
    state, finding = outcome(verdict, "link_tokens_unresolved")
    assert state == "finding"
    assert finding["severity"] == "high"
    assert finding["determinism"] == "strict"
    assert finding["evidence"]["urls"][0]["tokens"] == ["{{product_id}}"]
    assert "{{product_id}}" in finding["message"]


@pytest.mark.parametrize("url", [
    "https://acme.in/p/{{product_id}}",
    "https://acme.in/u/%%user_id%%",
    "https://acme.in/c/${coupon}",
])
def test_every_token_spelling_is_caught(url):
    state, _ = outcome(run_checks(campaign([url]), network=False), "link_tokens_unresolved")
    assert state == "finding"


def test_a_resolved_link_raises_no_token_finding():
    state, _ = outcome(run_checks(campaign(["https://acme.in/p/9182"]), network=False),
                       "link_tokens_unresolved")
    assert state == "passed"


# ------------------------------------------------- app deeplinks never pass quietly

def test_an_app_only_campaign_is_not_reported_clean(monkeypatch):
    """the silent pass this feature was built on top of: the old rule filtered
    non-http urls away and then returned a pass over the empty list, so a push
    campaign whose only link was a deeplink looked checked when it was not."""
    client_returning({}, monkeypatch)
    verdict = run_checks(campaign(["myapp://product/12345"]), network=True)
    state, item = outcome(verdict, "links_resolve")
    assert state == "not_verified"
    assert "myapp" in item["reason"]
    assert "device" in item["reason"]


def test_an_app_only_campaign_is_not_reported_clean_by_the_landing_rule_either(monkeypatch):
    """the same silent-pass guard must hold for deeplink_lands_on_content, not
    just links_resolve: a push campaign's only link is usually the app
    deeplink, so this is the rule most likely to matter and most likely to be
    forgotten when only one of the two link rules is checked by hand."""
    client_returning({}, monkeypatch)
    verdict = run_checks(campaign(["myapp://product/12345"]), network=True)
    state, item = outcome(verdict, "deeplink_lands_on_content")
    assert state == "not_verified"
    assert "myapp" in item["reason"]


def test_a_dead_web_link_is_reported_even_when_an_app_link_is_present(monkeypatch):
    """the finding must win over the could-not-verify, or a real failure would
    hide behind an unverifiable one."""
    client_returning({"https://acme.in/gone": FakeResponse(404, "https://acme.in/gone")},
                     monkeypatch)
    verdict = run_checks(campaign(["myapp://x/1", "https://acme.in/gone"]), network=True)
    state, finding = outcome(verdict, "links_resolve")
    assert state == "finding"
    assert finding["evidence"]["dead_links"][0]["status"] == 404
    assert finding["evidence"]["unopenable"][0]["url"] == "myapp://x/1"


def test_working_web_links_alongside_an_app_link_still_say_what_was_not_checked(monkeypatch):
    client_returning({"https://acme.in/p/1": FakeResponse(200, "https://acme.in/p/1", PAGE)},
                     monkeypatch)
    verdict = run_checks(campaign(["myapp://x/1", "https://acme.in/p/1"]), network=True)
    state, item = outcome(verdict, "links_resolve")
    assert state == "not_verified"
    assert "every web link resolves" in item["reason"]


def test_a_malformed_link_is_not_a_pass(monkeypatch):
    client_returning({}, monkeypatch)
    state, item = outcome(run_checks(campaign(["notaurl"]), network=True), "links_resolve")
    assert state == "not_verified"
    assert "not a usable url" in item["reason"]


# ------------------------------------------------------------- the landing rule

def test_a_deeplink_that_falls_back_to_the_homepage_is_caught(monkeypatch):
    """answers 200, renders fine, and is still broken: the product is gone and
    the site redirected to its root. this is the failure nobody catches by hand."""
    client_returning(
        {"https://acme.in/p/9182": FakeResponse(200, "https://acme.in/", PAGE)},
        monkeypatch)
    verdict = run_checks(campaign(["https://acme.in/p/9182"]), network=True)

    state, finding = outcome(verdict, "deeplink_lands_on_content")
    assert state == "finding"
    assert finding["determinism"] == "advisory", "a homepage landing can be deliberate"
    assert finding["evidence"]["landings"][0]["problem"] == "homepage_fallback"
    assert finding["evidence"]["landings"][0]["final_url"] == "https://acme.in/"

    # and the plain resolve rule is satisfied, which is exactly why this rule exists
    assert outcome(verdict, "links_resolve")[0] == "passed"


def test_a_soft_404_is_caught(monkeypatch):
    client_returning(
        {"https://acme.in/p/9182": FakeResponse(
            200, "https://acme.in/p/9182", "<title>404 - page not found</title>" + PAGE)},
        monkeypatch)
    verdict = run_checks(campaign(["https://acme.in/p/9182"]), network=True)
    state, finding = outcome(verdict, "deeplink_lands_on_content")
    assert state == "finding"
    assert finding["evidence"]["landings"][0]["problem"] == "soft_404"
    assert outcome(verdict, "links_resolve")[0] == "passed"


def test_a_page_that_lands_where_it_pointed_passes(monkeypatch):
    client_returning(
        {"https://acme.in/p/9182": FakeResponse(200, "https://acme.in/p/9182", PAGE)},
        monkeypatch)
    verdict = run_checks(campaign(["https://acme.in/p/9182"]), network=True)
    assert outcome(verdict, "deeplink_lands_on_content")[0] == "passed"
    assert outcome(verdict, "links_resolve")[0] == "passed"


def test_a_redirect_that_keeps_the_path_is_not_a_fallback(monkeypatch):
    """http to https, or a locale prefix, must not read as a broken deeplink."""
    client_returning(
        {"http://acme.in/p/9182": FakeResponse(200, "https://acme.in/in/p/9182", PAGE)},
        monkeypatch)
    verdict = run_checks(campaign(["http://acme.in/p/9182"]), network=True)
    assert outcome(verdict, "deeplink_lands_on_content")[0] == "passed"


def test_a_link_to_a_homepage_is_not_a_fallback(monkeypatch):
    """the rule only fires when the link pointed somewhere in particular."""
    client_returning({"https://acme.in/": FakeResponse(200, "https://acme.in/", PAGE)},
                     monkeypatch)
    verdict = run_checks(campaign(["https://acme.in/"]), network=True)
    assert outcome(verdict, "deeplink_lands_on_content")[0] == "passed"


# --------------------------------------------- what a link check cannot tell you

def test_a_javascript_shell_is_not_called_rendered(monkeypatch):
    """the honest limit of a link check. a single-page app answers 200 with an
    empty div, and whether a recipient sees a product or an error is decided by
    javascript we do not run. that is could_not_verify, never a pass."""
    client_returning(
        {"https://acme.in/p/9182": FakeResponse(
            200, "https://acme.in/p/9182",
            '<title>acme</title><div id="root"></div><script src="/a.js"></script>')},
        monkeypatch)
    verdict = run_checks(campaign(["https://acme.in/p/9182"]), network=True)
    state, item = outcome(verdict, "deeplink_lands_on_content")
    assert state == "not_verified"
    assert "browser" in item["reason"]
    assert "javascript" in item["reason"]


def test_an_unreadable_page_stays_visible_behind_a_landing_finding(monkeypatch):
    """a rule reports one outcome. when one link lands astray and another cannot
    be read, the finding must not swallow the unread one."""
    client_returning({
        "https://acme.in/p/gone": FakeResponse(200, "https://acme.in/", PAGE),
        "https://acme.in/p/spa": FakeResponse(
            200, "https://acme.in/p/spa", '<title>acme</title><div id="root"></div>'),
    }, monkeypatch)
    verdict = run_checks(
        campaign(["https://acme.in/p/gone", "https://acme.in/p/spa"]), network=True)
    state, finding = outcome(verdict, "deeplink_lands_on_content")
    assert state == "finding"
    assert finding["evidence"]["landings"][0]["problem"] == "homepage_fallback"
    unread = finding["evidence"]["could_not_read"]
    assert [u["url"] for u in unread] == ["https://acme.in/p/spa"]
    assert "javascript" in unread[0]["detail"]


def test_an_unreachable_host_is_a_dead_link_not_a_crash(monkeypatch):
    client_returning({}, monkeypatch, error_for=("https://acme.in/p/1",))
    verdict = run_checks(campaign(["https://acme.in/p/1"]), network=True)
    state, finding = outcome(verdict, "links_resolve")
    assert state == "finding"
    assert "unreachable" in str(finding["evidence"]["dead_links"][0]["status"])


def test_offline_runs_say_so_rather_than_passing():
    verdict = run_checks(campaign(["https://acme.in/p/1"]), network=False)
    state, item = outcome(verdict, "links_resolve")
    assert state == "not_verified"
    assert "offline" in item["reason"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:8321/private", "http://169.254.169.254/latest/meta-data/",
                                 "https://example.test/redirect-to-private"])
def test_production_does_not_fetch_campaign_supplied_urls(monkeypatch, url):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setattr(check_engine.httpx, "Client", lambda **kw: pytest.fail("must not open campaign URLs"))
    verdict = run_checks(campaign([url]), network=True)
    for rule_id in ("links_resolve", "deeplink_lands_on_content"):
        state, item = outcome(verdict, rule_id)
        assert state == "not_verified"
        assert "not opened" in item["reason"]


def test_the_link_checker_identifies_itself(monkeypatch):
    """a marketing site's operator should be able to see what this is in their
    logs. link checking is done in the open or not at all."""
    seen = {}

    class FakeClient:
        def __init__(self, **kw):
            seen.update(kw)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            return FakeResponse(200, url, PAGE)

    monkeypatch.setattr(check_engine.httpx, "Client", FakeClient)
    run_checks(campaign(["https://acme.in/p/1"]), network=True)
    assert "waffled" in seen["headers"]["user-agent"]
    assert seen["follow_redirects"] is True


def test_the_number_of_links_followed_is_capped(monkeypatch):
    fetched = []

    class FakeClient:
        def __init__(self, **kw): pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            fetched.append(url)
            return FakeResponse(200, url, PAGE)

    monkeypatch.setattr(check_engine.httpx, "Client", FakeClient)
    links = ["https://acme.in/p/%d" % i for i in range(50)]
    run_checks(campaign(links), network=True)
    assert len(fetched) == deeplinks.MAX_URLS
    # and every link rule shares those fetches rather than repeating them: a
    # customer's marketing site sees one request per url per run, not one per rule
    assert len(set(fetched)) == len(fetched)


# ------------------------------------------------ the gap this closes, end to end

def test_links_now_extract_from_a_real_shaped_moengage_capture():
    """the documented gap: the rule existed but moengage extracted no links
    field, so every real run reported 'missing input' correctly and uselessly."""
    draft = {"data": {"campaign_draft": {"draft": {
        "campaignName": "diwali sale",
        "campaignType": "SMS Campaign",
        "message": "hi, 40% off today. shop https://acme.in/sale/diwali "
                   "or open myapp://sale/diwali",
    }}}}
    body = json.dumps(draft)
    har = json.dumps({"log": {"version": "1.2", "creator": {"name": "t", "version": "1"},
                              "entries": [{
                                  "request": {"method": "GET", "headers": [],
                                              "url": "https://dashboard-01.moengage.com"
                                                     "/draft/campaigns/get/abc123"},
                                  "response": {"status": 200, "headers": [], "content": {
                                      "mimeType": "application/json", "text": body,
                                      "size": len(body)}}}]}}).encode()

    extracted = extract_campaign(parse_har(har), "moengage")
    assert extracted["fields"]["links"] == ["https://acme.in/sale/diwali",
                                            "myapp://sale/diwali"]

    # and offline, the rule now reaches its logic instead of reporting no input
    verdict = run_checks(extracted, network=False)
    reasons = {n["rule_id"]: n["reason"] for n in verdict["not_verified"]}
    assert "missing input" not in reasons.get("links_resolve", "")


def test_a_real_shaped_sms_with_a_comma_squeezed_deeplink_still_extracts_both():
    """sms is the channel most likely to hit this: senders drop the space
    before a second link to save billed characters. a real capture shaped
    exactly like this must still produce two links, not one garbled one."""
    draft = {"data": {"campaign_draft": {"draft": {
        "campaignName": "flash sale", "campaignType": "SMS Campaign",
        "message": "40% off ends today. shop https://acme.in/sale,https://acme.in/track "
                   "to see your order",
    }}}}
    body = json.dumps(draft)
    har = json.dumps({"log": {"version": "1.2", "creator": {"name": "t", "version": "1"},
                              "entries": [{
                                  "request": {"method": "GET", "headers": [],
                                              "url": "https://dashboard-01.moengage.com"
                                                     "/draft/campaigns/get/abc123"},
                                  "response": {"status": 200, "headers": [], "content": {
                                      "mimeType": "application/json", "text": body,
                                      "size": len(body)}}}]}}).encode()

    extracted = extract_campaign(parse_har(har), "moengage")
    assert extracted["fields"]["links"] == ["https://acme.in/sale",
                                            "https://acme.in/track"]


def test_a_campaign_with_no_links_at_all_stays_quiet():
    draft = {"data": {"campaign_draft": {"draft": {
        "campaignName": "no links here", "campaignType": "SMS Campaign",
        "message": "your otp is 4321."}}}}
    body = json.dumps(draft)
    har = json.dumps({"log": {"version": "1.2", "creator": {"name": "t", "version": "1"},
                              "entries": [{
                                  "request": {"method": "GET", "headers": [],
                                              "url": "https://dashboard-01.moengage.com"
                                                     "/draft/campaigns/get/abc123"},
                                  "response": {"status": 200, "headers": [], "content": {
                                      "mimeType": "application/json", "text": body,
                                      "size": len(body)}}}]}}).encode()
    extracted = extract_campaign(parse_har(har), "moengage")
    assert "links" not in extracted["fields"]

    verdict = run_checks(extracted, network=False)
    # no links means the link rules genuinely do not apply: missing input, not a pass
    for rule_id in ("links_resolve", "link_tokens_unresolved", "deeplink_lands_on_content"):
        assert outcome(verdict, rule_id)[0] == "not_verified"


# ------------------------------------------------- links that are really actions

@pytest.mark.parametrize("url", [
    "https://acme.in/unsubscribe?u=1",
    "https://acme.in/email/opt-out",
    "https://acme.in/one-click?id=9",
    "https://acme.in/logout",
    "https://acme.in/account/delete",
    "https://acme.in/p?action=delete",
])
def test_a_link_whose_visit_could_change_something_is_an_action(url):
    """plenty of unsubscribe links act on a plain GET. opening one from a server
    could unsubscribe a real person, which the read-only rule forbids."""
    assert deeplinks.classify_url(url)["kind"] == deeplinks.KIND_ACTION


@pytest.mark.parametrize("url", [
    "https://acme.in/order-confirmation",
    "https://acme.in/deleted-items-sale?x=1",
    "https://acme.in/sale/diwali",
])
def test_an_ordinary_page_is_not_mistaken_for_an_action(url):
    assert deeplinks.classify_url(url)["kind"] == deeplinks.KIND_WEB


def test_an_action_link_is_never_fetched_and_says_why(monkeypatch):
    fetched = []

    class _Client:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url):
            fetched.append(url)
            raise AssertionError("an action link must never be opened")

    monkeypatch.setattr("app.check_engine.httpx.Client", _Client)
    verdict = run_checks(campaign(["https://acme.in/unsubscribe?u=1"]), network=True)
    assert fetched == []
    reasons = " ".join(n["reason"] for n in verdict["not_verified"])
    assert "never opened" in reasons
