"""the historical collector: defensive normalising, pagination, raw-before-parse,
waste arithmetic from real-shaped numbers, and audit assembly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import collector  # noqa: E402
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


def test_waste_math_shows_its_arithmetic():
    records = [
        {"vendor": "moengage", "campaign_id": "a", "name": "diwali blast", "channel": "whatsapp",
         "window_start": "2026-08-01", "window_end": "2026-08-14",
         "metrics": {"sent": 100000, "failed": 5000}},
        {"vendor": "moengage", "campaign_id": "b", "name": "clean one", "channel": "email",
         "window_start": "2026-08-01", "window_end": "2026-08-14",
         "metrics": {"sent": 50000, "failed": 0}},
    ]
    findings = waste_findings(records)
    assert len(findings) == 1  # zero-failure channels produce no finding
    f = findings[0]
    # 5000 x 86 paise = ₹4,300 over 14 days -> x 365/14 a year
    assert "5,000 failed sends x ₹0.86 per whatsapp" in f["cost_math"]
    assert f["annual_waste_paise"] == int(5000 * 86 * 365 / 14)
    assert "diwali blast" in f["evidence"]


def test_audit_assembles_from_stores(tmp_path, monkeypatch):
    from app import store
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "app.db")
    store.init_store()
    store.save_history([
        {"vendor": "moengage", "campaign_id": "a", "name": "diwali blast", "channel": "whatsapp",
         "window_start": "2026-08-01", "window_end": "2026-08-14",
         "metrics": {"sent": 100000, "failed": 5000}, "raw_ref": "x.json"},
    ])
    audit = assemble_audit("test co", "1 to 14 august")
    assert audit["scope"]["campaigns_checked"] == 1
    assert audit["scope"]["channels"] == ["whatsapp"]
    assert any("whatsapp sends that never arrived" == f["title"] for f in audit["findings"])
    # the report renders from it without error and carries the real figure
    from app.report import render_report
    html_out = render_report(audit)
    assert "5,000 failed sends" in html_out


def test_recollecting_a_window_overwrites(tmp_path, monkeypatch):
    from app import store
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "app.db")
    store.init_store()
    record = {"vendor": "moengage", "campaign_id": "a", "name": "v1", "channel": "sms",
              "window_start": "2026-08-01", "window_end": "2026-08-14",
              "metrics": {"sent": 1}, "raw_ref": "r1"}
    store.save_history([record])
    record2 = dict(record, name="v2", metrics={"sent": 2})
    store.save_history([record2])
    rows = store.list_history()
    assert len(rows) == 1
    assert rows[0]["name"] == "v2" and rows[0]["metrics"]["sent"] == 2
