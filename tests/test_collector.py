"""the historical collector: defensive normalising, pagination, raw-before-parse,
waste arithmetic from real-shaped numbers, and audit assembly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import collector, enrich  # noqa: E402
from app.audit import assemble_audit, load_rates, rate_for, waste_findings  # noqa: E402

# a stats response in the documented shape: data keyed by campaign id, metrics
# nested platform > variation (the exact nesting the docs warn varies).
PAGE_1 = {
    "response_id": "r1", "total_campaigns": 12, "current_page": 1, "total_pages": 2,
    "data": {
        "camp-aaa": {
            "campaign_name": "diwali blast", "channel": "WHATSAPP",
            "ANDROID": {"default": {"sent": 60000, "failed": 4000, "delivered": 55000, "click": 1200}},
            "IOS": {"default": {"sent": 40000, "failed": 1000, "delivered": 38500, "click": 800}},
        },
        "camp-bbb": {
            "campaign_name": "kyc reminder", "channel": "SMS",
            "stats": {"sent": 20000, "failed": 900, "delivered": 19000},
        },
    },
}
PAGE_2 = {
    "response_id": "r2", "total_campaigns": 12, "current_page": 2, "total_pages": 2,
    "data": {
        "camp-ccc": {"campaign_name": "winback push", "channel": "PUSH",
                     "stats": {"sent": 500000, "failed": 20000, "impression": 90000}},
    },
}


class _Resp:
    def __init__(self, body):
        self.status_code = 200
        self._body = body
        self.text = "x"

    def json(self):
        return self._body


def _fake_client(pages):
    calls = {"n": 0, "bodies": []}

    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def post(self, url, json=None, headers=None, auth=None):
            calls["bodies"].append(json)
            body = pages[min(calls["n"], len(pages) - 1)]
            calls["n"] += 1
            return _Resp(body)

    return _Client, calls


def test_collects_and_normalises_across_nestings(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    client_cls, calls = _fake_client([PAGE_1, PAGE_2])
    monkeypatch.setattr(collector.httpx, "Client", client_cls)

    result = collector.collect_moengage_stats("WS", "KEY", "api-01", "2026-08-01", "2026-08-14")
    assert result["ok"] is True
    assert calls["n"] == 2  # followed total_pages
    # offset is a record offset (verified live): page 2 starts at record 10, not "page 1"
    assert calls["bodies"][0]["offset"] == 0
    assert calls["bodies"][1]["offset"] == 10
    assert len(result["records"]) == 3

    blast = next(r for r in result["records"] if r["campaign_id"] == "camp-aaa")
    # platform nesting summed: 60000+40000 sent, 4000+1000 failed
    assert blast["metrics"]["sent"] == 100000
    assert blast["metrics"]["failed"] == 5000
    assert blast["name"] == "diwali blast"
    assert blast["channel"] == "whatsapp"

    # raw before parse: one archive file per page
    assert len(list(tmp_path.iterdir())) == 2


def test_empty_mid_page_does_not_end_collection(tmp_path, monkeypatch):
    """observed live: the stats api returns empty pages mid-range for some campaign
    types while later offsets still hold data. the collector must walk the whole
    declared range, not stop at the first empty page."""
    empty_page = {"response_id": "rE", "total_campaigns": 21, "current_page": 1,
                  "total_pages": 3, "data": {}}
    first = dict(PAGE_1, total_campaigns=21, total_pages=3)
    last = {"response_id": "r3", "total_campaigns": 21, "current_page": 1, "total_pages": 3,
            "data": {"camp-zzz": {"campaign_name": "tail", "channel": "EMAIL",
                                  "stats": {"sent": 100, "failed": 3}}}}
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    client_cls, calls = _fake_client([first, empty_page, last])
    monkeypatch.setattr(collector.httpx, "Client", client_cls)

    result = collector.collect_moengage_stats("WS", "KEY", "api-01", "2026-08-01", "2026-08-14")
    assert result["ok"] is True
    assert calls["n"] == 3  # kept going past the empty page
    assert {r["campaign_id"] for r in result["records"]} == {"camp-aaa", "camp-bbb", "camp-zzz"}


def test_auth_rejection_is_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)

    class _R401:
        status_code = 401
        text = ""
        def json(self): return {}

    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **kw): return _R401()

    monkeypatch.setattr(collector.httpx, "Client", _Client)
    result = collector.collect_moengage_stats("WS", "BAD", "api-01", "2026-08-01", "2026-08-14")
    assert result["ok"] is False
    assert "rejected these keys" in result["detail"]


def test_rates_load_and_default():
    rates = load_rates()
    assert rates["rates"]["whatsapp"] == 86
    assert rate_for("whatsapp", rates) == 86
    assert rate_for("carrier-pigeon", rates) == rates["default"]


def _record(campaign_id, channel, sent, failed, name=None):
    return {"vendor": "moengage", "campaign_id": campaign_id, "name": name or campaign_id,
            "channel": channel, "window_start": "2026-08-01", "window_end": "2026-08-14",
            "metrics": {"sent": sent, "failed": failed}}


def test_waste_math_shows_its_arithmetic():
    findings = waste_findings([_record("a", "sms", 100000, 5000, "diwali blast"),
                               _record("b", "email", 50000, 0, "clean one")])
    assert len(findings) == 1  # zero-failure channels produce no finding
    f = findings[0]
    # 5000 x 25 paise = ₹1,250 over 14 days -> x 365/14 a year
    assert "5,000 failed sends x ₹0.25 per sms" in f["cost_math"]
    assert "if this window is typical" in f["cost_math"]
    assert f["annual_waste_paise"] == int(5000 * 25 * 365 / 14)
    assert f["failed_sends"] == 5000
    assert "diwali blast" in f["evidence"]


def test_a_channel_that_does_not_bill_failures_reports_reach_not_money():
    """meta charges for delivered whatsapp messages only. the first audit
    priced whatsapp failures at 86 paise each anyway."""
    f = waste_findings([_record("a", "whatsapp", 100000, 5000)])[0]
    assert f["annual_waste_paise"] == 0
    assert f["failed_sends"] == 5000
    assert "no rupee figure" in f["cost_math"]
    assert "delivered" in f["cost_math"]


def test_a_channel_with_no_known_rate_gets_no_rupee_figure():
    """found in our own audit, 30 sep 2026: 11.8m failures on a connector
    channel, priced at a default 10 paise nobody had checked, were the whole
    of a 3.08 crore headline. no known rate, no figure."""
    for channel in ("connector", "unknown", "inapp"):
        f = waste_findings([_record("a", channel, 11809298, 11808645)])[0]
        assert f["annual_waste_paise"] == 0, channel
        assert f["failed_sends"] == 11808645
        assert "no per-message rate is known" in f["cost_math"]
        # still loud: nearly every send failed, which is a reach disaster.
        assert f["severity"] == "high"


def test_known_rate_never_falls_back_to_a_guess():
    from app.audit import known_rate
    rates = load_rates()
    assert known_rate("sms", rates) == 25
    assert known_rate("connector", rates) is None
    assert known_rate("", rates) is None


def test_audit_assembles_from_stores(org):
    from app import store
    from app.db import scoped_connection
    with scoped_connection(org["user_id"]) as conn:
        store.save_history(conn, org["org_id"], [
            {"vendor": "moengage", "campaign_id": "a", "name": "diwali blast", "channel": "whatsapp",
             "window_start": "2026-08-01", "window_end": "2026-08-14",
             "metrics": {"sent": 100000, "failed": 5000}, "raw_ref": "x.json"},
        ])
        audit = assemble_audit(conn, org["org_id"], "test co", "1 to 14 august")
    assert audit["scope"]["campaigns_checked"] == 1
    assert audit["scope"]["channels"] == ["whatsapp"]
    # the audit must report the rulepack version actually in force, never a
    # hardcoded claim (doc-drift bug found by the documentation pass)
    from app.check_engine import load_rulepack
    assert audit["rulepack_version"] == load_rulepack()["version"]
    assert any("whatsapp sends that never arrived" == f["title"] for f in audit["findings"])
    # the report renders from it without error and carries the real figure
    from app.report import render_report
    html_out = render_report(audit)
    assert "5,000 whatsapp sends failed to deliver" in html_out
    # whatsapp failures are reach, not money: the headline card counts people
    # not reached, and the money card counts only billed failures.
    assert "messages that never reached anyone" in html_out
    assert "cost reach, not money" in html_out


# campaigns/search answers with a BARE LIST (verified live), each entry carrying
# the metadata the stats api lacks: campaign_id, channel, basic_details.name.
SEARCH_PAGE = [
    {"campaign_id": "camp-aaa", "channel": "WHATSAPP", "status": "Sent",
     "campaign_delivery_type": "ONE_TIME", "sent_time": "2026-08-02 10:00:00",
     "basic_details": {"name": "diwali blast"},
     "delivery_controls": {"bypass_dnd": False, "ignore_frequency_capping": False}},
    {"campaign_id": "camp-bbb", "channel": "SMS", "status": "Sent",
     "basic_details": {"name": "kyc reminder"}},
]


def test_directory_fetch_parses_the_bare_list_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    client_cls, calls = _fake_client([SEARCH_PAGE])
    monkeypatch.setattr(enrich.httpx, "Client", client_cls)

    result = enrich.fetch_campaign_directory("WS", "KEY", "api-01", channels=("PUSH",))
    assert result["ok"] is True
    assert calls["n"] == 1  # short page ends this channel's pagination
    assert calls["bodies"][0]["campaign_fields"] == {"channels": ["PUSH"]}
    assert calls["bodies"][0]["limit"] == 15  # api rejects anything larger
    assert result["directory"]["camp-aaa"] == {
        "name": "diwali blast", "channel": "whatsapp", "status": "Sent",
        "delivery_type": "ONE_TIME", "sent_time": "2026-08-02 10:00:00",
        "delivery_controls": {"bypass_dnd": False, "ignore_frequency_capping": False}}
    assert len(list(tmp_path.iterdir())) == 1  # raw archived


def test_directory_queries_each_channel_separately(tmp_path, monkeypatch):
    """probed live: the unfiltered search returns only a push/sms slice, so every
    searchable channel gets its own filtered query."""
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    client_cls, calls = _fake_client([SEARCH_PAGE])
    monkeypatch.setattr(enrich.httpx, "Client", client_cls)

    result = enrich.fetch_campaign_directory("WS", "KEY", "api-01")
    assert result["ok"] is True
    assert calls["n"] == len(enrich.SEARCHABLE_CHANNELS)
    queried = [b["campaign_fields"]["channels"][0] for b in calls["bodies"]]
    assert queried == list(enrich.SEARCHABLE_CHANNELS)


def test_enrich_fills_blanks_but_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    client_cls, _ = _fake_client([SEARCH_PAGE])
    monkeypatch.setattr(enrich.httpx, "Client", client_cls)
    directory = enrich.fetch_campaign_directory("WS", "KEY", "api-01",
                                                channels=("PUSH",))["directory"]

    records = [
        {"campaign_id": "camp-aaa", "name": "", "channel": ""},          # blank -> filled
        {"campaign_id": "camp-bbb", "name": "already set", "channel": "email"},  # kept
        {"campaign_id": "camp-unknown", "name": "", "channel": ""},      # not in directory
    ]
    assert enrich.enrich_records(records, directory) == 1
    assert records[0]["name"] == "diwali blast" and records[0]["channel"] == "whatsapp"
    assert records[1]["name"] == "already set" and records[1]["channel"] == "email"
    assert records[2]["name"] == "" and records[2]["channel"] == ""


def test_directory_rate_limit_keeps_what_it_has(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, "RAW_DIR", tmp_path)
    full_page = [dict(SEARCH_PAGE[0], campaign_id=f"c{i}") for i in range(15)]

    class _Client:
        def __init__(self, **kw): self.n = 0
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def post(self, *a, **kw):
            self.n += 1
            if self.n == 1:
                return _Resp(full_page)
            r = _Resp([])
            r.status_code = 429
            return r

    monkeypatch.setattr(enrich.httpx, "Client", _Client)
    result = enrich.fetch_campaign_directory("WS", "KEY", "api-01")
    assert result["ok"] is True  # partial directory still usable
    assert len(result["directory"]) == 15
    assert "rate limit" in result["detail"]


def test_recollecting_a_window_overwrites(org):
    from app import store
    from app.db import scoped_connection
    record = {"vendor": "moengage", "campaign_id": "a", "name": "v1", "channel": "sms",
              "window_start": "2026-08-01", "window_end": "2026-08-14",
              "metrics": {"sent": 1}, "raw_ref": "r1"}
    with scoped_connection(org["user_id"]) as conn:
        store.save_history(conn, org["org_id"], [record])
        record2 = dict(record, name="v2", metrics={"sent": 2})
        store.save_history(conn, org["org_id"], [record2])
        rows = store.list_history(conn, org["org_id"])
    assert len(rows) == 1
    assert rows[0]["name"] == "v2" and rows[0]["metrics"]["sent"] == 2


def test_a_payload_read_off_disk_normalises_the_same_way_as_one_off_the_wire():
    """the replay seam. every stats response is archived before it is parsed, and
    the archive is only worth keeping if it can be replayed through the same
    arithmetic - a second copy in a script would drift silently."""
    from app.collector import records_from_stats_payload

    payload = {
        "total_campaigns": 1,
        "data": {
            "abc123": {
                "platforms": {"ALL_PLATFORMS": {"locales": {"all_locale": {"variations": {
                    "all_variations": {
                        "performance_stats": {"sent": 100, "failed": 40, "attempted": 100},
                        "failure_breakdown": {"bad__request": 40},
                    }}}}}},
            }
        },
    }
    records = records_from_stats_payload(payload, "2026-08-01", "2026-08-14", raw_ref="on-disk")
    assert len(records) == 1
    record = records[0]
    assert record["campaign_id"] == "abc123"
    assert record["vendor"] == "moengage"
    assert record["window_start"] == "2026-08-01" and record["window_end"] == "2026-08-14"
    assert record["metrics"]["failed"] == 40
    assert record["failure_reasons"]["bad__request"] == 40
    assert record["raw_ref"] == "on-disk"


def test_an_empty_payload_yields_no_records_rather_than_a_blank_one():
    from app.collector import records_from_stats_payload

    assert records_from_stats_payload({}, "2026-08-01", "2026-08-14") == []
    assert records_from_stats_payload({"data": {}}, "2026-08-01", "2026-08-14") == []
