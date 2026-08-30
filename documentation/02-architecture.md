# 2. Architecture

## The shape of the system

plan B is a Python 3.12 FastAPI application with a SQLite store, plus a Chrome
MV3 extension that acts as an alternative input device. There is no queue, no
worker, no cache, no external service. Everything runs in one process.

Two data planes share the store and the surface but never touch each other's
code:

```
PLANE A: pre-send check                    PLANE B: historical audit
(a draft, before it sends)                 (what already sent)

  HAR upload ─┐                              MoEngage stats api ─┐
  extension  ─┴─→ har_parser.py              campaigns/search ───┼→ collector.py
                       ↓                     report export ──────┘  enrich.py
                  extraction.py                     ↓              report_ingest.py
                  (rulesets/*.json)            campaign_history
                  + deeplinks.py
                       ↓                            ↓
                  check_engine.py                audit.py
                  (rulepacks/*.yaml)          (rates.yaml, waste math)
                       ↓                            ↓
              capture + check_run ─────────────→ report.py
              + acknowledgement                     ↓
                       ↓                            ↓
              /runs/{id}, /history              /audit-report
              + summary.py (review list)
```

Plane A answers "should this send". Plane B answers "what did the last two weeks
cost you". They meet in exactly one place: [`audit.py`](../app/audit.py) folds
stored check runs into the audit as message-integrity findings, so a blocked
pre-send check shows up in the customer's report.

## The central bet: data, not code

The two middle stages of plane A are driven entirely by content files.

- **What to read from a vendor** is a JSON ruleset in [`../rulesets/`](../rulesets/).
  It maps URL patterns to dotted paths inside response bodies.
- **What to check** is a YAML rulepack in [`../rulepacks/`](../rulepacks/). Each
  rule names a logic type the engine already implements.

Neither file is executed. The ruleset interpreter is about 40 lines of
`fnmatch` and dictionary walking; the rulepack interpreter is a chain of
`if kind == ...` branches. Adding a MoEngage field, or a new check built from
existing logic types, is a content edit with no Python change and no deploy of
new behaviour. Adding a genuinely new *kind* of check (a new logic type) is the
only case that touches engine code.

This is why the same engine handled push, WhatsApp, SMS and email as each real
capture arrived, without the engine changing.

## Module reference

### Plane A: the check pipeline

| Module | Lines | Responsibility |
|---|---|---|
| [`har_parser.py`](../app/har_parser.py) | 89 | HAR bytes to a list of captured responses. Format-generic, vendor-blind. |
| [`extraction.py`](../app/extraction.py) | 147 | Captured responses to one flat field dict, driven by a vendor ruleset. |
| [`check_engine.py`](../app/check_engine.py) | 413 | Field dict plus rulepack to a verdict. Ten logic types, all fixed functions. |
| [`brief.py`](../app/brief.py) | 447 | A sheet saying what a campaign was asked to be: workbook parsing, snapshotting, normalised comparison. |
| [`brief_match.py`](../app/brief_match.py) | 133 | Which sheet row is the campaign on screen. Pin, then channel and name, then candidates for a human. |
| [`deeplinks.py`](../app/deeplinks.py) | 235 | Harvest urls out of campaign copy, classify them, and follow the web ones to whatever finally answers. |
| [`summary.py`](../app/summary.py) | 90 | The same field dict rendered as the campaign review list, grouped by dashboard step. Render-time only: it stores nothing and no rule reads it. |

Detail: [03-check-pipeline.md](03-check-pipeline.md).

### Plane B: the audit pipeline

| Module | Lines | Responsibility |
|---|---|---|
| [`collector.py`](../app/collector.py) | 176 | Pages MoEngage's campaign-stats API, normalises metrics across variable nesting. |
| [`enrich.py`](../app/enrich.py) | 114 | Fills missing campaign names and channels from the campaigns/search API. |
| [`report_ingest.py`](../app/report_ingest.py) | 159 | Downloads and parses a dashboard CSV export, the only route to WhatsApp metadata. |
| [`audit.py`](../app/audit.py) | 162 | Assembles stored history and check runs into the audit data contract. |
| [`report.py`](../app/report.py) | 233 | Renders that contract as one self-contained HTML document. |

Detail: [04-audit-pipeline.md](04-audit-pipeline.md).

### Shared

| Module | Lines | Responsibility |
|---|---|---|
| [`server.py`](../app/server.py) | 609 | FastAPI app, seventeen routes, Jinja templates, CORS for the extension. |
| [`store.py`](../app/store.py) | 322 | SQLite, six tables, stdlib only. The seam where Postgres swaps in. |
| [`workspace.py`](../app/workspace.py) | 70 | Where this instance keeps its state. `PLANB_STORE` gives an engagement its own database and archives. |
| [`acknowledge.py`](../app/acknowledge.py) | 76 | A marketer marking a finding intentional, applied when a run is read and never written into it. |
| [`identity.py`](../app/identity.py) | 39 | The key a campaign keeps across re-checks. Depends on nothing, so anything may use it. |

## Request flow: a HAR upload

`POST /check` and `POST /api/check` both funnel through one function,
[`_process`](../app/server.py), so the browser form and the API cannot drift:

1. **Size guard.** Over 100 MB is refused with a plain message.
2. **Archive.** The bytes are written to `raw_uploads/{timestamp}_{uuid}.har`
   before anything reads them.
3. **Parse.** `parse_har(data)` yields a `HarCapture`. A non-HAR file raises
   `ValueError` here with an explanation aimed at a human.
4. **Extract.** `extract_campaign(capture, vendor)` applies the ruleset.
5. **Check.** `run_checks(extracted, network=...)` produces the verdict.
6. **Persist.** `save_capture` then `save_check_run`, returning a run id.

The two entry points differ only in how they present the result and the failure.
The form redirects (303) to `/runs/{id}` and renders errors as an HTML page; the
API returns JSON and raises `HTTPException(422)`. That split is deliberate and
tested: a human on a form should never see raw JSON, and a script should never
have to scrape HTML.

## Routes

| Method | Path | Purpose |
|---|---|---|
| GET | `/healthz` | Liveness. Returns `{"status": "ok", "phase": 1}`. |
| GET | `/` | Upload form plus the five most recent runs. |
| POST | `/check` | Form upload. Redirects to the verdict page. |
| GET | `/runs/{run_id}` | One verdict, rendered for a human. |
| GET | `/briefs` | The brief sheet in force, what each row asks for, and earlier snapshots. |
| POST | `/briefs` | Browser form: load a sheet, answered as the page rather than json. |
| GET | `/history` | Every check run ever made on this store. |
| POST | `/api/check` | JSON in, JSON out. Used by the extension and by scripts. |
| POST | `/api/acknowledge` | Mark one finding intentional, or tick it back on. |
| POST | `/api/brief-upload` | Upload the sheet saying what campaigns were asked to be. |
| GET | `/api/briefs` | The brief snapshots on file. |
| POST | `/api/brief-pin` | Confirm which sheet row a campaign is, or clear it. |
| POST | `/api/collect` | Pull historical stats for a date window, then enrich and store. |
| GET | `/report-import` | The report-import page: what is collected, what is still unnamed, and the two ways in. |
| POST | `/report-import` | Browser form: the mailed report file, or a fetch by name. |
| POST | `/api/report-import` | Ingest a dashboard report export and backfill names and channels. |
| GET | `/audit-report` | Render the audit live from everything stored. |

The three collection and report routes are operator tools, not customer surface.
They take credentials from the form or, preferably, from the environment, so keys
need not transit the browser.

## Storage

SQLite at `data/app.db`, created on demand, six tables. No ORM, no migrations
framework: `CREATE TABLE IF NOT EXISTS` on startup and on first history write.

### `capture`

One row per parsed upload.

| Column | Notes |
|---|---|
| `id` | 12 hex chars |
| `filename` | As uploaded. `extension-capture.har` marks an extension run. |
| `vendor` | Which ruleset was applied |
| `raw_ref` | Filename inside `raw_uploads/` |
| `matched` | 0 or 1: did any response match the ruleset |
| `fields_json` | The extracted field dict |
| `created_at` | Unix float |

### `check_run`

One row per evaluation, joined to its capture on every read.

| Column | Notes |
|---|---|
| `id` | 12 hex chars, the public run id |
| `capture_id` | FK to `capture` |
| `verdict` | One of the four verdict strings |
| `rulepack_version` | The pack version that produced it |
| `duration_ms`, `checks_run` | Run metadata |
| `findings_json`, `not_verified_json` | The full verdict payload |
| `created_at` | Unix float |

Storing the findings rather than recomputing them means a run stays readable
after the rulepack changes, and the stored `rulepack_version` says which pack
produced it.

### `campaign_history`

Collected historical stats. The primary key is
`(vendor, campaign_id, window_start, window_end)`, and writes are
`INSERT OR REPLACE`, so re-collecting a window overwrites it rather than
double-counting. That property is tested directly
([`test_recollecting_a_window_overwrites`](../tests/test_collector.py)).

### `brief`

One row per uploaded snapshot. Snapshots are never updated in place: an edited
sheet is a new brief, so a verdict can always name the exact intent it used.

| Column | Notes |
|---|---|
| `id` | 12 hex chars |
| `vendor`, `filename` | Where it came from |
| `raw_ref` | The archived bytes in `raw_briefs/` |
| `content_hash` | First 16 of sha256, shown on the run page |
| `campaigns_json` | Campaign key to expectations |
| `created_at` | Unix float. Newest snapshot mentioning a campaign wins. |

See [08-briefs.md](08-briefs.md).

### `brief_pin`

One row per campaign whose sheet row a human has confirmed, keyed on
`campaign_key`. The sheet carries no MoEngage id, so channel and name are all
there is to match on and a small share of real campaigns share both. A pin is
stored against the campaign's own id, so it survives a rename on either side.

### `acknowledgement`

One row per finding a marketer marked intentional, keyed
`(campaign_key, rule_id)`, written `INSERT OR REPLACE`.

| Column | Notes |
|---|---|
| `campaign_key` | `vendor:id:…`, falling back to name, then to one run |
| `rule_id` | The finding being marked |
| `acknowledged` | 0 or 1 |
| `updated_at` | Unix float |

The only table holding a human judgement rather than a machine result, kept apart
from `check_run` so a stored verdict is never edited by one. See
[07-acknowledgements.md](07-acknowledgements.md).

### Raw archives

Two directories outside the database, both gitignored:

- `raw_uploads/` for uploaded HAR files
- `raw_collect/` for collected API responses and downloaded report exports

## Contracts

Five shapes hold the system together. Each one is pinned by a test, so drift
breaks CI rather than a customer.

### The verdict contract

Produced by `run_checks`, stored, returned by `/api/check`, rendered by the
result page and the extension panel:

```python
{
  "rulepack_version": 4,
  "verdict": "blocked_findings",
  "duration_ms": 3,
  "checks_run": 7,
  "findings": [
    {
      "rule_id": "unresolved_tokens_subject",
      "severity": "high",
      "determinism": "strict",
      "message": "2 personalisation tokens are unresolved ...",
      "evidence": {"field": "subject", "matches": ["{{first_name}}"]},
      "estimated_saving_paise": 0
    }
  ],
  "not_verified": [
    {"rule_id": "links_resolve", "reason": "link resolution needs a network run; ..."}
  ]
}
```

Findings sort by severity then rule id, and `not_verified` sorts by rule id, so
two runs over the same input are byte-identical apart from `duration_ms`.

That is the shape `run_checks` returns and the shape that is **stored**. Reading a
run back adds one key per finding, `acknowledged`, and moves the acknowledged
ones to the end of the list; `/api/check` and `/runs/{id}` also carry an
`outstanding` summary alongside the stored verdict. None of that is written down,
so the stored contract above is unaffected. See
[07-acknowledgements.md](07-acknowledgements.md).

### The extraction contract

```python
{"vendor": "moengage", "matched": True, "fields": {...}, "sources": [urls]}
```

Plus `unmatched_note` when `matched` is false, explaining in plain language that
either the capture was from the wrong screen or the ruleset has no matcher yet.

### The synthetic HAR contract

The extension builds a HAR by hand and posts it to the same `/api/check` as a
manual upload. [`test_extension_contract.py`](../tests/test_extension_contract.py)
reconstructs `panel.js`'s `toHar()` output in Python and runs it through the real
pipeline. If either side drifts, that test fails before a user notices. See
[05-extension.md](05-extension.md).

### The summary contract

[`build_summary`](../app/summary.py) turns the same extracted field dict into the
campaign review list: ordered groups of labelled rows, each group naming the
dashboard step it lives in.

```python
[{"title": "delivery & compliance",
  "where": "last step · delivery controls",
  "rows": [{"label": "bypass do-not-disturb", "value": "off", "warn": False}]}]
```

It is returned by `/api/check` alongside the verdict and rendered by both
[`result.html`](../templates/result.html) and the extension panel. Three rules
hold it together, all pinned by
[`test_summary.py`](../tests/test_summary.py):

- **Nothing is invented.** A field that was not captured produces no row, so an
  empty group disappears rather than showing blanks.
- **Compliance switches are quiet when off and loud when on.** `bypass_dnd:
  false` renders as a plain `off`; `true` renders as
  `ON - will message people during dnd hours` with `warn` set, which the
  templates colour amber.
- **Values are clipped at 160 characters**, so a full email body cannot push the
  rest of the list off the screen.

### The directory contract

Both enrichment sources, the campaigns/search API and the CSV report export,
produce the same shape:

```python
{campaign_id: {"name", "channel", "status", "delivery_type", "sent_time", "delivery_controls"}}
```

so `enrich_records` consumes either without knowing which it got.

## Design decisions worth knowing

**One pipeline, several front doors.** Manual upload, API, and extension all
reach the same `_process`. The server cannot tell an extension capture from a
browser export. That is what keeps the determinism promise true across input
methods.

**Failure is data, not an exception.** The collector, enricher, and report
ingester all return `{"ok": bool, "detail": str, ...}` rather than raising. A
rate limit keeps what was already fetched and says so. An unparseable download
keeps the raw archive and says so. The only exceptions that propagate are
`ValueError` from the parser for genuinely unusable input.

**Defensive normalisation over exact schemas.** MoEngage's stats response nests
metrics by platform, then locale, then variation, and the nesting varies by
campaign type. `_sum_metrics` walks any depth and adds up known metric keys
wherever they appear rather than asserting a shape. The comments record what was
verified live, including the discovery that empty pages appear mid-range and are
not the end of pagination.

**No template engine in the audit report.** [`report.py`](../app/report.py) is
f-strings with explicit `html.escape` on every interpolated value. The output is
a single file with no external assets, print-to-PDF friendly, so it can be
emailed as-is and forwarded. Escaping is tested with script and image payloads.

**The review list is the read-only answer to "just fix it for me".** The
campaign review list shows every captured setting next to the dashboard step
that owns it, and stops there. There is no "apply this change" button and there
will not be one: the list says what is set and where to change it, the human
changes it in the vendor's own UI, and a re-capture confirms the fix took. That
loop delivers most of the value of a write integration while keeping the
read-only line intact, which is the whole reason the product is sellable. The
module docstring states this outright so the next person to read it does not
mistake the gap for an unfinished feature.

**SQLite as a named seam.** The store's docstring says the production plan is
Postgres for the control plane and that this module is where the swap happens.
Every query is plain SQL against six tables, so that swap is contained.

Next: [03-check-pipeline.md](03-check-pipeline.md).
