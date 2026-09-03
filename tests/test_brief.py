"""
briefs: checking a campaign against what it was asked to be.

three comparisons come out of one parser, and each is pinned here:

  campaign vs rulepack   is the campaign well formed        (already existed)
  campaign vs brief      does it match what was asked for
  brief vs rulepack      is what was asked for even sendable

the third is the one worth having. a campaign can match its brief exactly and
still be broken, because the brief specified something unsendable, and without
that pass plan B would say "matches the brief" and wave it through.

the two invariants under all of it: a brief is snapshotted rather than read
live, so an unchanged capture cannot change its verdict when somebody edits a
sheet; and a brief is never guessed onto a campaign, because comparing against
somebody else's intent produces confident wrong findings.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import brief as brief_mod
from app import server, store
from app.brief import brief_as_campaign, compare, normalise_text, numbers_in, parse_brief
from app.check_engine import run_checks
from app.identity import campaign_key

DASHBOARD = "https://dashboard-01.moengage.com"

SHEET = (
    "Campaign ID,Campaign Name,Channel,Subject,Approved Copy,Segment,Send Date\n"
    "cid999,Diwali Sale,sms,Diwali offer,\"Hi {{first_name}}, 40% off today.\","
    "lapsed users,2026-08-14\n"
)


@pytest.fixture
def client(org, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path / "briefs")
    with TestClient(server.app) as c:
        c.cookies.set("sb-access-token", org["access_token"])
        c.cookies.set("sb-refresh-token", org["refresh_token"])
        c.headers.update({"Authorization": f"Bearer {org['access_token']}",
                          "X-Org-Id": org["org_id"]})
        yield c


def har_for(campaign_id, name="Diwali Sale", message="Hi {{first_name}}, 40% off today.",
            campaign_type="SMS Campaign", **extra):
    draft = {"campaignName": name, "campaignType": campaign_type, "message": message}
    draft.update(extra)
    body = json.dumps({"data": {"campaign_draft": {"draft": draft}}})
    return json.dumps({"log": {
        "version": "1.2", "creator": {"name": "t", "version": "1"},
        "entries": [{
            "request": {"method": "GET", "headers": [],
                        "url": DASHBOARD + "/draft/campaigns/get/" + campaign_id},
            "response": {"status": 200, "headers": [], "content": {
                "mimeType": "application/json", "text": body, "size": len(body)}},
        }]}}).encode()


def upload_brief(client, sheet=SHEET, filename="brief.csv"):
    response = client.post("/api/brief-upload",
                           files={"file": (filename, sheet.encode(), "text/csv")},
                           data={"vendor": "moengage"})
    return response


def check(client, campaign_id="cid999", **kw):
    response = client.post(
        "/api/check", files={"file": ("x.har", har_for(campaign_id, **kw), "application/json")},
        data={"vendor": "moengage"})
    assert response.status_code == 200, response.text
    return response.json()


def outcome(payload, rule_id):
    for finding in payload["findings"]:
        if finding["rule_id"] == rule_id:
            return "finding", finding
    for item in payload["not_verified"]:
        if item["rule_id"] == rule_id:
            return "not_verified", item
    return "passed", None


# ------------------------------------------------------------------- parsing

def test_a_sheet_becomes_expectations_keyed_by_campaign(tmp_path, monkeypatch):
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path)
    parsed = parse_brief("brief.csv", SHEET.encode())
    assert parsed["ok"], parsed["detail"]
    entry = parsed["campaigns"]["moengage:sms:diwali sale"]
    assert entry["expectations"]["target_audience"] == "lapsed users"
    assert entry["expectations"]["channel"] == "sms"
    assert "campaign_id" not in entry["expectations"], (
        "the id identifies the row; it is not a field to compare"
    )


def test_a_sheet_with_no_campaign_column_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path)
    parsed = parse_brief("brief.csv", b"Subject,Copy\nhello,world\n")
    assert not parsed["ok"]
    assert "campaign id or campaign name" in parsed["detail"]


def test_two_rows_claiming_one_campaign_are_ambiguous_not_arbitrary(tmp_path, monkeypatch):
    """picking one would mean comparing against an intent nobody chose."""
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path)
    sheet = SHEET + "cid999,Diwali Sale,sms,other,other copy,everyone,2026-08-15\n"
    parsed = parse_brief("brief.csv", sheet.encode())
    assert parsed["campaigns"]["moengage:sms:diwali sale"]["ambiguous"] is True
    assert parsed["campaigns"]["moengage:sms:diwali sale"]["expectations"] == {}


def test_the_raw_sheet_is_archived_before_it_is_parsed(tmp_path, monkeypatch):
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path)
    parsed = parse_brief("brief.csv", SHEET.encode())
    archived = list(tmp_path.iterdir())
    assert len(archived) == 1
    assert archived[0].read_bytes() == SHEET.encode()
    assert parsed["raw_ref"] == archived[0].name


def test_an_unparseable_sheet_still_keeps_the_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(brief_mod, "RAW_DIR", tmp_path)
    parsed = parse_brief("brief.csv", b"Subject,Copy\nhello,world\n")
    assert not parsed["ok"]
    assert len(list(tmp_path.iterdir())) == 1, "raw before parse holds on failure too"


# --------------------------------------------------------------- normalisation

def test_token_spelling_is_not_a_copy_change():
    """a brief writes {{first_name}} and a dashboard stores %first_name%. firing
    on that would mean a false finding on every campaign, and the check would be
    ignored inside a week."""
    assert normalise_text("Hi {{first_name}}, 40% off") == \
        normalise_text("Hi %first_name%, 40% off")


def test_typography_is_not_a_copy_change():
    assert normalise_text("It's 40% off - today") == normalise_text("It’s 40% off – today")
    assert normalise_text("Diwali  offer") == normalise_text("Diwali offer")


def test_a_real_wording_change_is_still_a_change():
    assert normalise_text("Diwali offer") != normalise_text("Deepavali offer")


@pytest.mark.parametrize("text,expected", [
    ("40% off", ["40%"]),
    ("Flat Rs 500 off", ["₹500"]),
    ("₹1,250 off", ["₹1250"]),
    ("no numbers here", []),
])
def test_numbers_are_extracted_for_comparison(text, expected):
    assert numbers_in(text) == expected


def test_the_offer_comparison_catches_the_number_that_matters():
    assert compare("40% off", "30% off", "numbers_match")["match"] is False
    assert compare("40% off", "40% off today only", "numbers_match")["match"] is True


# ---------------------------------------------- campaign vs brief, end to end

def test_without_a_brief_the_checks_report_that_rather_than_passing(client):
    payload = check(client)
    state, item = outcome(payload, "brief_offer_matches")
    assert state == "not_verified"
    assert "no brief is attached" in item["reason"]


def test_a_matching_campaign_raises_no_brief_findings(client):
    upload_brief(client)
    payload = check(client, selectedTargetaudience="lapsed users")
    for rule_id in ("brief_channel_matches", "brief_segment_matches",
                    "brief_offer_matches", "brief_subject_matches"):
        state, item = outcome(payload, rule_id)
        assert state != "finding", f"{rule_id} fired on a matching campaign: {item}"


def test_a_wrong_discount_is_caught(client):
    """the killer catch: signed off at 40%, built at 30%, ships to everyone."""
    upload_brief(client)
    payload = check(client, message="Hi {{first_name}}, 30% off today.")
    state, finding = outcome(payload, "brief_offer_matches")
    assert state == "finding"
    assert finding["severity"] == "high"
    assert finding["determinism"] == "strict"
    assert finding["evidence"]["brief_says"] == "40%"
    assert finding["evidence"]["campaign_says"] == "30%"


def test_the_wrong_audience_is_caught(client):
    upload_brief(client)
    payload = check(client, selectedTargetaudience="all users")
    state, finding = outcome(payload, "brief_segment_matches")
    assert state == "finding"
    assert finding["severity"] == "high"


def test_wording_differences_are_not_a_finding_at_all(client):
    """a subject reworded after the brief was written is normal editing.

    v2 of the copy rules: this used to raise an advisory finding, which meant
    nearly every campaign carried one, and a finding that is always there is one
    people learn to scroll past. 'today' becoming 'now' is not drift.
    """
    upload_brief(client)
    payload = check(client, name="Diwali Sale", message="Hi {{first_name}}, 40% off now.")
    state, _ = outcome(payload, "brief_copy_matches")
    assert state == "passed"


def test_a_replaced_message_is_advisory_not_blocking(client):
    """when the copy really is a different message, say so - but never block:
    the brief is a plan, and plans legitimately change after they are written.
    the money case stays strict in brief_offer_matches."""
    upload_brief(client)
    payload = check(client, name="Diwali Sale",
                    message="Your KYC verification is pending. Complete it to keep "
                            "your account active.")
    state, finding = outcome(payload, "brief_copy_matches")
    assert state == "finding"
    assert finding["determinism"] == "advisory"


def test_a_field_the_brief_is_silent_about_is_not_a_pass(client):
    sheet = "Campaign ID,Campaign Name,Channel\ncid999,Diwali Sale,sms\n"
    upload_brief(client, sheet)
    payload = check(client)
    state, item = outcome(payload, "brief_segment_matches")
    assert state == "not_verified"
    assert "says nothing about target_audience" in item["reason"]


def test_a_campaign_the_brief_does_not_mention_is_not_a_pass(client):
    """and the reason names the campaign, so it is actionable rather than a
    generic shrug: a sheet exists, this campaign is simply not in it."""
    upload_brief(client)
    payload = check(client, campaign_id="cid_other", name="Unbriefed Campaign")
    state, item = outcome(payload, "brief_offer_matches")
    assert state == "not_verified"
    assert "no row in the sheet is a sms campaign called 'Unbriefed Campaign'"         in item["reason"]


def test_an_ambiguous_brief_row_refuses_to_choose(client):
    upload_brief(client, SHEET + "cid999,Diwali Sale,sms,x,y,z,2026-08-15\n")
    payload = check(client)
    state, item = outcome(payload, "brief_offer_matches")
    assert state == "not_verified"
    assert "ambiguous" in item["reason"]


# ------------------------------------------- brief vs rulepack, the third pass

def test_a_brief_that_asks_for_something_unsendable_is_reported(client):
    """the point of the third comparison. this campaign matches its brief
    exactly, and the brief itself is broken."""
    sheet = ("Campaign ID,Campaign Name,Channel,Approved Copy\n"
             "cid999,Long One,sms,\"" + "x" * 200 + "\"\n")
    response = upload_brief(client, sheet)
    assert response.status_code == 200
    problems = response.json()["problems_with_the_brief_itself"]
    assert "moengage:sms:long one" in problems
    assert any(f["rule_id"] == "sms_length"
               for f in problems["moengage:sms:long one"]["findings"])


def test_a_sound_brief_reports_no_problems_of_its_own(client):
    problems = upload_brief(client).json()["problems_with_the_brief_itself"]
    assert problems == {}


def test_checking_a_brief_does_not_ask_it_to_match_itself():
    """the matches_brief rules declare inputs: [campaign], so a brief is not
    asked to match itself and does not carry six unverifiable entries about
    comparing with nothing."""
    verdict = run_checks(brief_as_campaign({"campaign_name": "x",
                                            "expectations": {"channel": "sms",
                                                             "body": "40% off"}}),
                         input_kind="brief")
    assert not any(n["rule_id"].startswith("brief_") for n in verdict["not_verified"])


def test_a_token_in_a_brief_is_the_template_not_a_defect():
    """approved copy contains {{first_name}} by definition. firing the
    unresolved-token rule on a brief would flag essentially every brief."""
    brief = {"campaign_name": "x",
             "expectations": {"channel": "sms", "body": "Hi {{first_name}}, 40% off"}}
    as_brief = run_checks(brief_as_campaign(brief), input_kind="brief")
    assert not any(f["rule_id"] == "unresolved_tokens" for f in as_brief["findings"])

    # and the same copy in a real campaign still is a finding
    as_campaign = run_checks({"vendor": "m", "matched": True,
                              "fields": {"campaign_name": "x", "channel": "sms",
                                         "body": "Hi {{first_name}}, 40% off"}})
    assert any(f["rule_id"] == "unresolved_tokens" for f in as_campaign["findings"])


# -------------------------------------------------------------- the invariants

def test_the_brief_is_snapshotted_so_an_edited_sheet_cannot_rewrite_a_verdict(client, org):
    """determinism. editing the sheet must not change what an existing run said."""
    upload_brief(client)
    payload = check(client, message="Hi {{first_name}}, 30% off today.")
    run_id = payload["run_id"]
    assert outcome(payload, "brief_offer_matches")[0] == "finding"

    # the team edits the sheet to say 30%, which is now what the campaign has
    upload_brief(client, SHEET.replace("40% off", "30% off"))

    from app.db import scoped_connection
    with scoped_connection(org["user_id"]) as conn:
        stored = store.get_run(conn, org["org_id"], run_id)
    still = [f for f in stored["findings"] if f["rule_id"] == "brief_offer_matches"]
    assert still, "the stored verdict must not change when the sheet does"
    assert still[0]["evidence"]["brief_says"] == "40%"

    # and the page says so rather than quietly showing the new sheet as the old one
    page = client.get("/runs/" + run_id).text
    assert "has changed since" in page


def test_a_re_check_uses_the_new_snapshot(client):
    upload_brief(client)
    first = check(client, message="Hi {{first_name}}, 30% off today.")
    assert outcome(first, "brief_offer_matches")[0] == "finding"

    upload_brief(client, SHEET.replace("40% off", "30% off"))
    second = check(client, message="Hi {{first_name}}, 30% off today.")
    assert outcome(second, "brief_offer_matches")[0] == "passed"


def test_the_same_capture_and_brief_twice_gives_identical_verdicts(client):
    upload_brief(client)
    first = check(client, message="Hi {{first_name}}, 30% off today.")
    second = check(client, message="Hi {{first_name}}, 30% off today.")
    assert first["findings"] == second["findings"]
    assert first["verdict"] == second["verdict"]


def test_a_brief_finding_can_be_marked_intentional_like_any_other(client):
    """brief mismatches are ordinary findings, so the checklist works on them
    with no extra code. 'yes, we changed the offer on purpose' is expressible."""
    upload_brief(client)
    payload = check(client, message="Hi {{first_name}}, 30% off today.")
    response = client.post("/api/acknowledge", data={
        "run_id": payload["run_id"], "rule_id": "brief_offer_matches",
        "acknowledged": "1"})
    assert response.status_code == 200
    assert response.json()["order"][-1] == "brief_offer_matches"


def test_a_renamed_campaign_stops_matching_rather_than_matching_wrongly(client):
    """the honest consequence of a sheet with no campaign id in it.

    a brief is written before the campaign exists, so the sheet cannot carry a
    moengage id, and the join is channel plus name. rename the campaign in the
    dashboard and the join breaks - which has to surface as "no row for this",
    with candidates, and never as a quiet match against something else.
    """
    upload_brief(client)
    renamed = check(client, campaign_id="cid999", name="Diwali Sale FINAL v3")
    state, item = outcome(renamed, "brief_offer_matches")
    assert state == "not_verified"
    assert "no row in the sheet is a sms campaign called 'Diwali Sale FINAL v3'"         in item["reason"]

    context = renamed["brief"]
    assert context["matched"] is False
    assert [c["campaign_name"] for c in context["candidates"]] == ["Diwali Sale"], (
        "the near miss must be offered to a human, not adopted"
    )


def test_pinning_survives_a_rename(client):
    """the only mechanism here that cannot be wrong: a human said once that this
    campaign is that row, stored against the campaign id, which does not move."""
    upload_brief(client)
    first = check(client, campaign_id="cid999")
    response = client.post("/api/brief-pin", data={
        "run_id": first["run_id"], "brief_row_key": "moengage:sms:diwali sale"})
    assert response.status_code == 200, response.text

    renamed = check(client, campaign_id="cid999", name="Diwali Sale FINAL v3",
                    message="Hi {{first_name}}, 30% off today.")
    assert renamed["brief"]["matched"] is True
    assert renamed["brief"]["matched_how"] == "pinned by a human"
    assert outcome(renamed, "brief_offer_matches")[0] == "finding"


def test_a_pin_to_a_row_that_no_longer_exists_is_refused(client):
    upload_brief(client)
    first = check(client)
    response = client.post("/api/brief-pin", data={
        "run_id": first["run_id"], "brief_row_key": "moengage:sms:not a real row"})
    assert response.status_code == 422
    assert "not a row in the current brief" in response.json()["detail"]


def test_the_same_name_on_two_channels_is_two_different_briefs(client):
    """the collision name-only matching gets wrong. in a real sheet a quarter of
    names are shared, mostly because one campaign runs on several channels - and
    each channel has its own row and its own intent."""
    sheet = ("Campaign Name,Channel,Approved Copy\n"
             "Insurance Upsell,sms,40% off cover\n"
             "Insurance Upsell,email,25% off cover\n")
    upload_brief(client, sheet)
    payload = check(client, name="Insurance Upsell", message="40% off cover")
    assert payload["brief"]["matched"] is True
    assert payload["brief"]["matched_key"] == "moengage:sms:insurance upsell"
    assert outcome(payload, "brief_offer_matches")[0] == "passed", (
        "the sms row is the right one; the email row's 25% must not be used"
    )


def test_the_upload_refuses_a_file_that_is_not_a_brief(client):
    response = client.post("/api/brief-upload",
                           files={"file": ("x.csv", b"Subject,Copy\na,b\n", "text/csv")},
                           data={"vendor": "moengage"})
    assert response.status_code == 422
    assert "campaign id or campaign name" in response.json()["detail"]


# ------------------------------------------------------- loading from a link

_SHEET_URL = ("https://docs.google.com/spreadsheets/d/"
              "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AB/edit#gid=0")


def _xlsx_bytes(rows_by_tab: dict) -> bytes:
    """a minimal real xlsx: the same channel-tabbed shape a client workbook is,
    which is what google sheets' own xlsx export produces too."""
    import io

    import openpyxl

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for tab, rows in rows_by_tab.items():
        sheet = workbook.create_sheet(tab)
        headers = list(rows[0].keys())
        sheet.append(headers)
        for row in rows:
            sheet.append([row.get(h, "") for h in headers])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _serve_sheet(monkeypatch, status_code=200, content=b"", content_type=""):
    """stands in for google sheets' export endpoint, the way test_report_ingest
    stands in for the report api: a fake httpx.Client under brief_drive."""
    from app import brief_drive

    class _Resp:
        def __init__(self):
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": content_type}

    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url):
            _serve_sheet.requested_url = url
            return _Resp()

    monkeypatch.setattr(brief_drive.httpx, "Client", _Client)


_XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_brief_link_loads_a_sheet_the_same_way_an_upload_does(client, monkeypatch):
    xlsx = _xlsx_bytes({"SMS": [{"Campaign Name": "Diwali Sale",
                                 "Approved Copy": "Hi {{first_name}}, 40% off today.",
                                 "Segment": "lapsed users"}]})
    _serve_sheet(monkeypatch, content=xlsx, content_type=_XLSX_CT)

    response = client.post("/api/brief-link", data={"sheet_url": _SHEET_URL, "vendor": "moengage"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["campaigns"] == 1 and body["rows"] == 1
    # google's export url is what got fetched, not the pasted url verbatim
    assert _serve_sheet.requested_url == (
        "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AB"
        "/export?format=xlsx")

    # and it feeds the same comparison an uploaded copy of the same sheet would
    payload = check(client, message="Hi {{first_name}}, 30% off today.")
    assert outcome(payload, "brief_offer_matches")[0] == "finding"


def test_brief_link_records_where_the_snapshot_came_from(client, monkeypatch):
    xlsx = _xlsx_bytes({"SMS": [{"Campaign Name": "Diwali Sale", "Approved Copy": "hi"}]})
    _serve_sheet(monkeypatch, content=xlsx, content_type=_XLSX_CT)
    client.post("/api/brief-link", data={"sheet_url": _SHEET_URL})

    briefs = client.get("/api/briefs").json()["briefs"]
    assert briefs[0]["source"] == "drive_link"
    assert briefs[0]["source_url"] == _SHEET_URL


def test_brief_link_rejects_a_url_that_is_not_a_google_sheet(client):
    response = client.post("/api/brief-link", data={"sheet_url": "https://example.com/x"})
    assert response.status_code == 422
    assert "doesn't look like a google sheets link" in response.json()["detail"]


def test_brief_link_reports_a_sharing_problem_in_plain_language(client, monkeypatch):
    """a sheet not shared 'anyone with the link - viewer' must read as a fixable
    sharing problem, never as a raw http status or a traceback."""
    _serve_sheet(monkeypatch, status_code=403)
    response = client.post("/api/brief-link", data={"sheet_url": _SHEET_URL})
    assert response.status_code == 422
    assert "anyone with the link" in response.json()["detail"]


def test_brief_link_does_not_mistake_an_access_denied_page_for_a_sheet(client, monkeypatch):
    """google can answer a plain 200 with an html "you need access" page rather
    than a 403 - the content type has to be checked, not just the status."""
    _serve_sheet(monkeypatch, status_code=200,
                 content=b"<html>request access from the owner</html>",
                 content_type="text/html")
    response = client.post("/api/brief-link", data={"sheet_url": _SHEET_URL})
    assert response.status_code == 422
    assert "did not return a spreadsheet" in response.json()["detail"]


def test_brief_link_page_form_renders_the_briefs_page_on_success(client, monkeypatch):
    xlsx = _xlsx_bytes({"SMS": [{"Campaign Name": "Diwali Sale", "Approved Copy": "hi"}]})
    _serve_sheet(monkeypatch, content=xlsx, content_type=_XLSX_CT)
    response = client.post("/briefs/link", data={"sheet_url": _SHEET_URL, "vendor": "moengage"})
    assert response.status_code == 200
    assert "loaded from a pasted link" in response.text


def test_brief_link_page_form_shows_a_clean_error_not_json(client, monkeypatch):
    _serve_sheet(monkeypatch, status_code=403)
    response = client.post("/briefs/link", data={"sheet_url": _SHEET_URL})
    assert response.status_code == 422
    assert "anyone with the link" in response.text


def test_customer_data_directories_are_all_ignored():
    """every archive of customer data must be gitignored, briefs included.

    a brief sheet is a customer's unreleased offers, audiences and send plan:
    business-sensitive in its own right, and it lands in raw_briefs/ the moment
    someone uploads one. this pins the same protection hars have had since the
    first capture, so a new archive directory can never quietly arrive without
    one.
    """
    ignored = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("raw_uploads/", "raw_collect/", "raw_briefs/", "*.har",
                    "*.xlsx", "data/"):
        assert pattern in ignored, f".gitignore must cover {pattern}"


# --- copy drift: material rewrites only, so the rule stays worth reading ------

def _brief_for(body="", subject="", copy_status=""):
    expectations = {"channel": "sms"}
    if body:
        expectations["body"] = body
    if subject:
        expectations["subject"] = subject
    if copy_status:
        expectations["copy_status"] = copy_status
    return {"campaign_key": "k", "brief_id": "b", "content_hash": "h",
            "campaign_name": "t", "expectations": expectations}


def _check_copy(brief, fields):
    campaign = {"vendor": "moengage", "matched": True,
                "fields": dict({"campaign_name": "t", "channel": "sms"}, **fields)}
    verdict = run_checks(campaign, brief=brief)
    return [f["rule_id"] for f in verdict["findings"]]


def test_reworded_copy_is_not_a_finding():
    """the normal life of a campaign: the brief is written, then the copy is
    polished. this used to fire on nearly every campaign."""
    brief = _brief_for(body="Hey there! Summer Sale is here. Enjoy 40% OFF on your favourites.")
    fired = _check_copy(brief, {"body": "Hey there! 🌞 Summer Sale is here! Enjoy up to 40% OFF "
                                        "on your favorite products."})
    assert "brief_copy_matches" not in fired


def test_replaced_copy_is_still_a_finding():
    """a different message entirely is what the rule is for."""
    brief = _brief_for(body="Hey there! Summer Sale is here. Enjoy 40% OFF on your favourites.")
    fired = _check_copy(brief, {"body": "Your KYC verification is pending. Complete it today "
                                        "to keep your account active."})
    assert "brief_copy_matches" in fired


def test_signed_off_copy_goes_back_to_exact_matching():
    """a team that marks copy final in the sheet gets the strict comparison."""
    brief = _brief_for(body="Enjoy 40% off this weekend.", copy_status="Approved")
    fired = _check_copy(brief, {"body": "Enjoy 40% off this weekend!!"})
    assert "brief_copy_matches" in fired
    # and without the marker, the same pair is just editing
    loose = _brief_for(body="Enjoy 40% off this weekend.")
    assert "brief_copy_matches" not in _check_copy(loose, {"body": "Enjoy 40% off this weekend!!"})


def test_numbers_stay_strict_however_the_copy_reads():
    """tightening the wording rules must not soften the money rule."""
    brief = _brief_for(body="Enjoy 40% OFF everything this weekend, only at our store.")
    fired = _check_copy(brief, {"body": "Enjoy 50% OFF everything this weekend, only at our store."})
    assert "brief_offer_matches" in fired      # the number still blocks
    assert "brief_copy_matches" not in fired   # the wording alone does not
