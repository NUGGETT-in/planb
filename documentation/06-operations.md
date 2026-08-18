# 6. Operations

Running it, testing it, configuring it, and the things that are currently
wrong with it.

## Setup

Python 3.12, one language, no other runtime. The extension needs Chrome 123 or
newer but nothing to build.

```powershell
python -m venv .venv-win
.venv-win\Scripts\python.exe -m pip install -r requirements.txt
```

[`../requirements.txt`](../requirements.txt) pins exact versions: FastAPI,
uvicorn, pydantic, python-multipart, httpx, pyyaml, jinja2, and pytest. Versions
match what the team already runs elsewhere.

`python-multipart` is not optional. Every route that accepts a form or an upload
fails at request time without it, with `RuntimeError: Form data requires
"python-multipart" to be installed`. If most of the suite passes but everything
touching an upload errors, that is the cause, and it usually means the tests ran
against a different interpreter than the project venv.

## Running

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --port 8321
```

Or double-click [`../start-planb.bat`](../start-planb.bat), which does the same
on port 8321 from the script's own directory. Ctrl+C stops it.

Add `--reload` while developing. Bind to `127.0.0.1` explicitly if you do not
want the server reachable from the local network, which matters because the
store holds customer captures.

## Testing

```powershell
.venv-win\Scripts\python.exe -m pytest -q
```

58 tests across six files, all offline. Every HTTP client is monkeypatched, so
the suite never touches MoEngage or the network.

| File | Tests | Covers |
|---|---|---|
| [`test_pipeline.py`](../tests/test_pipeline.py) | 23 | HAR parsing, both rulesets, the engine contract, the site end to end, the SMS rules |
| [`test_collector.py`](../tests/test_collector.py) | 11 | Pagination, nesting normalisation, enrichment, waste arithmetic, audit assembly |
| [`test_report.py`](../tests/test_report.py) | 7 | Totals, cost ranking, required sections, escaping, the naming rule |
| [`test_report_ingest.py`](../tests/test_report_ingest.py) | 7 | Signature auth, zip and gzip unpacking, tolerant CSV headers, the directory bridge |
| [`test_server.py`](../tests/test_server.py) | 6 | Every route answers, human errors get pages, API errors stay JSON |
| [`test_extension_contract.py`](../tests/test_extension_contract.py) | 4 | The synthetic HAR shape, across push, SMS, and email |

Tests that isolate state monkeypatch `store.DB_PATH` and `server.RAW_DIR` to
`tmp_path`. Do the same in any new test that writes, or it will pollute the real
`data/app.db`.

The suite is not only regression cover. Several tests assert product promises
rather than code behaviour, and they are the ones to keep green above all others:

- `test_same_capture_twice_gives_identical_verdicts`, determinism
- `test_missing_inputs_never_silently_pass`, the honesty rule
- `test_missing_route_reports_not_verified_never_guesses`, the guard never guesses
- `test_untrusted_text_is_escaped`, no injection into the deliverable
- `test_naming_rules`, the retired brand name never appears

### CI

[`../.github/workflows/tests.yml`](../.github/workflows/tests.yml) runs
`python -m pytest -q` on Python 3.12 on every push to main and every pull
request, with pip caching keyed on `requirements.txt`.

## Configuration

### Environment variables

Read by the two collection routes when the corresponding form field is blank.
Prefer these over form fields so keys never transit the browser.

| Variable | Meaning | Default |
|---|---|---|
| `MOENGAGE_WORKSPACE_ID` | Workspace id, sent as `MOE-APPKEY` and as basic-auth username | none |
| `MOENGAGE_API_KEY` | API key, the basic-auth password and the report signature secret | none |
| `MOENGAGE_DC` | Data centre, for example `api-01`. A full URL is also accepted. | `api-01` |

Missing credentials produce a 422 naming both variables rather than a stack
trace.

### Content files

Editing these changes behaviour with no code change and no deploy of new logic.
See [03-check-pipeline.md](03-check-pipeline.md) for the formats.

| File | Controls |
|---|---|
| [`../rulepacks/pack_v1.yaml`](../rulepacks/pack_v1.yaml) | Which checks run |
| [`../rulesets/moengage.json`](../rulesets/moengage.json) | What is read from MoEngage |
| [`../rulesets/demo.json`](../rulesets/demo.json) | The synthetic test vendor |
| [`../rates.yaml`](../rates.yaml) | Per-channel rupee rates for the waste arithmetic |

## Data on disk

| Path | Contents | In git |
|---|---|---|
| `data/app.db` | SQLite: captures, check runs, collected history | No |
| `raw_uploads/` | Uploaded HAR files, byte-for-byte | No |
| `raw_collect/` | Collected API responses and downloaded report exports | No |
| `sample_report.html` | Output of `python -m app.report` | No |
| `tests/fixtures/*.har` | Synthetic HARs with made-up values | **Yes** |

All of these are customer data except the fixtures.
[`../.gitignore`](../.gitignore) ignores `*.har` globally and re-includes only
`tests/fixtures/*.har`. A HAR file is a capture of somebody's authenticated
dashboard session: it never goes in git, even one recorded from our own account.

The store is append-only in practice. Nothing deletes captures or runs, which is
what lets `/history` show every check ever made and lets the audit fold old runs
in. There is no retention policy yet, which is a real gap once this holds more
than one customer's data.

## Deployment notes

There is no deployment configuration in the repo yet. What a first deploy has to
account for:

- **The store.** SQLite works for one process on one box. `store.py` is the named
  seam for the Postgres swap; every query is plain SQL against three tables.
- **The raw archives.** `raw_uploads/` and `raw_collect/` are on local disk and
  must survive restarts, or the raw-before-parse rule is decorative. Object
  storage is the obvious replacement, behind the same two helper functions.
- **Credentials.** The environment variables above, never the form fields, in
  anything shared.
- **Access control.** There is none. Every route is open, `/history` lists every
  customer's campaign names, and `/audit-report` renders whatever is stored. This
  is fine on localhost and unacceptable anywhere else.
- **The extension's server URL.** Already configurable in the panel and persisted
  in `chrome.storage.local`, so pointing it at a hosted instance needs no rebuild.

## Troubleshooting

**Every upload route fails with a `RuntimeError` about form data.** Install
`python-multipart`, or run against the project venv rather than a system Python.

**A HAR uploads but the verdict is `incomplete`.** Nothing in the file matched
the ruleset. Either the capture came from a different screen (the draft JSON
loads on the campaign edit screen, while the page boots), or the ruleset has no
matcher for that screen yet. The result page lists what was read from the
capture, and an empty list confirms it.

**The extension says it sees calls but captures none.** The tap is working and
the URL filter is not matching. Open the campaign's edit screen and reload, since
the draft fetch happens during page boot.

**The extension's check fails with "Failed to fetch".** The plan B server is not
running at the URL in the panel's settings, or CORS is not applying. The panel
appends the server URL to its error message for this reason.

**`links_resolve` always reports "missing input" on real captures.** Expected
today. See the gaps below.

**Collection returns 401.** Some MoEngage accounts issue separate report-API
keys from the general API keys. The error message says so.

**A report import returns 401 with "filename must match".** The filename must
match the generated report exactly, report name plus `_YYYYMMDD` plus extension,
using the generation date. Reports also expire 7 days after generation.

## Known gaps

Real and worth fixing, in rough priority order. None of these break a test today.

### `links_resolve` cannot fire on real captures

The rule requires a `links` field, but
[`moengage.json`](../rulesets/moengage.json) extracts no such field. Only the
synthetic `demo` ruleset does. Every real MoEngage run therefore reports
`links_resolve` as "missing input", correctly but uselessly. The rule itself is
implemented and tested; it needs a ruleset field that harvests URLs out of the
message body.

### Findings carry no rupee figure

[`check_engine.py`](../app/check_engine.py) sets `estimated_saving_paise` to 0 on
every finding, while its own docstring promises "a paise saving where waste is
quantifiable". Pre-send findings therefore contribute nothing to the audit's
money total, and only collected history produces figures. The SMS unicode rule is
the clearest candidate to fix first, since it already computes the extra segment
count that the cost follows.

### Version drift in the docs — fixed

Fixed when this documentation was folded into the repo (18 aug 2026): the README
now says ruleset v4 and port 8321, the `extraction.py` docstring describes how
rulesets actually grow, the report-export how-to uses port 8321, and
[`audit.py`](../app/audit.py) reads `rulepack_version` from the loaded pack
instead of hardcoding it — with a test pinning that the audit always reports the
pack actually in force.

### Deprecated FastAPI startup hook

`@app.on_event("startup")` emits a deprecation warning on every test run and is
scheduled for removal. Lifespan handlers are the replacement.

### The size guard buffers first

The 100 MB check in `_process` runs after `await file.read()`, so an oversized
upload is fully in memory before it is rejected. Streaming the upload, or
checking `content-length` first, closes it.

### `ingest_report_bytes` has no route

It is built and tested but unreachable over HTTP. It is the fallback for
email-delivered exports that the REST API will not serve, so it needs an upload
endpoint to be usable by anyone who is not writing Python.

### No access control, no retention policy

Covered under deployment above. Both are blockers for anything beyond localhost.

## Build loop

From [`../CLAUDE.md`](../CLAUDE.md), and it holds:

1. `pytest -q` green before any commit.
2. Commit specific files, lowercase messages.
3. No secrets in git. `.har` files are customer data: gitignored, never
   committed, even samples from our own accounts.
