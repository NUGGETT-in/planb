"""report ingestion: signature auth, zip/gzip unpacking, tolerant csv headers,
and the directory bridge into the same enrichment path campaigns/search feeds."""

import gzip
import hashlib
import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import report_ingest  # noqa: E402
from app.enrich import enrich_records  # noqa: E402

# the dashboard export's shape: one row per campaign, columns picked by the
# exporter. header spellings vary, so use the "pretty" variants here.
_CSV = (
    "Campaign ID,Campaign Name,Channel,Status\n"
    "69b4256057805c87962158fa,mega blast,WHATSAPP,Sent\n"
    "aaaabbbbccccddddeeeeffff,winback,CONNECTED APPS,Sent\n"
    "\n"
)


def _zip_bytes(text: str) -> bytes:
    """the same bytes every time it is called.

    a zip entry carries a modification time at two-second resolution, so a
    plain writestr() returns different bytes either side of a boundary. two
    tests build this fixture twice - once as the payload the fake server
    answers with, once to assert the archived file matches byte for byte - and
    would fail whenever those two calls straddled one. pinning the timestamp
    makes the fixture a constant, which is what those assertions assume.
    """
    buffer = io.BytesIO()
    entry = zipfile.ZipInfo("Report_-_aug_20260814.csv", date_time=(1980, 1, 1, 0, 0, 0))
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(entry, text)
    return buffer.getvalue()


class _Resp:
    def __init__(self, content, status_code=200):
        self.content = content
        self.status_code = status_code
        self.text = "x"


def _client_returning(response):
    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def get(self, url, headers=None):
            _client_returning.url = url
            _client_returning.headers = headers
            return response

    return _Client


def test_signature_is_the_documented_sha256():
    expected = hashlib.sha256(b"APP|Report_-_aug_20260814.zip|SECRET").hexdigest()
    assert report_ingest.signature("APP", "Report_-_aug_20260814.zip", "SECRET") == expected


def test_downloads_unzips_and_parses(tmp_path, monkeypatch):
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr(report_ingest.httpx, "Client",
                        _client_returning(_Resp(_zip_bytes(_CSV))))

    result = report_ingest.download_campaign_report(
        "APP", "SECRET", "api-01", "Report_-_aug_20260814.zip")
    assert result["ok"] is True
    assert len(result["rows"]) == 2
    assert result["rows"][0] == {"campaign_id": "69b4256057805c87962158fa",
                                 "name": "mega blast", "channel": "WHATSAPP",
                                 "status": "Sent"}
    # signature header sent, raw archive kept byte-for-byte
    assert _client_returning.headers["Signature"] == report_ingest.signature(
        "APP", "Report_-_aug_20260814.zip", "SECRET")
    archived = list(tmp_path.iterdir())
    assert len(archived) == 1 and archived[0].read_bytes() == _zip_bytes(_CSV)


def test_gzip_payload_also_parses(tmp_path, monkeypatch):
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr(report_ingest.httpx, "Client",
                        _client_returning(_Resp(gzip.compress(_CSV.encode()))))
    result = report_ingest.download_campaign_report("APP", "SECRET", "api-01", "r.csv.gz")
    assert result["ok"] is True and len(result["rows"]) == 2


def test_report_directory_feeds_the_same_enrichment(tmp_path, monkeypatch):
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr(report_ingest.httpx, "Client",
                        _client_returning(_Resp(_zip_bytes(_CSV))))
    rows = report_ingest.download_campaign_report(
        "APP", "SECRET", "api-01", "Report_-_aug_20260814.zip")["rows"]
    directory = report_ingest.directory_from_rows(rows)

    records = [{"campaign_id": "69b4256057805c87962158fa", "name": "", "channel": ""}]
    assert enrich_records(records, directory) == 1
    # the whatsapp channel finally resolves - this unlocks the real ₹0.86 rate
    assert records[0]["channel"] == "whatsapp"
    assert records[0]["name"] == "mega blast"


def test_local_file_ingest_matches_the_download_contract(tmp_path, monkeypatch):
    """email-delivered exports can't be fetched through the rest api (moengage
    serves a report only through its chosen channel); a file the team downloaded
    from the mail parses through the same path."""
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    result = report_ingest.ingest_report_bytes("planbaug_20260816.zip", _zip_bytes(_CSV))
    assert result["ok"] is True and len(result["rows"]) == 2
    archived = list(tmp_path.iterdir())
    assert len(archived) == 1 and archived[0].read_bytes() == _zip_bytes(_CSV)


def test_wrong_filename_is_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr(report_ingest.httpx, "Client", _client_returning(_Resp(b"", 401)))
    result = report_ingest.download_campaign_report("APP", "SECRET", "api-01", "nope.zip")
    assert result["ok"] is False
    assert "filename must match" in result["detail"]
    assert list(tmp_path.iterdir()) == []  # nothing archived on auth failure


def test_unparseable_payload_keeps_the_raw_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(report_ingest, "RAW_DIR", tmp_path)
    broken = b"PK\x03\x04 this is not really a zip"
    monkeypatch.setattr(report_ingest.httpx, "Client", _client_returning(_Resp(broken)))
    result = report_ingest.download_campaign_report("APP", "SECRET", "api-01", "r.zip")
    assert result["ok"] is False
    assert "raw archive is kept" in result["detail"]
    archived = list(tmp_path.iterdir())
    assert len(archived) == 1 and archived[0].read_bytes() == broken
