# 4. The audit pipeline

Where plane A asks "should this send", plane B asks "what did the last few weeks
actually cost you". It is the phase-1 revenue path: the rendered audit is the
document a customer pays for.

```
MoEngage stats api ──→ collector.py ──┐
campaigns/search ────→ enrich.py ─────┼──→ campaign_history ──→ audit.py ──→ report.py
report export ───────→ report_ingest ─┘         (sqlite)        (rates.yaml)   (html)
                                                                     ↑
                                                   stored check runs ┘
```

## Why three sources

MoEngage does not expose everything through one endpoint, and each gap is closed
by the next source.

| Source | Gives | Missing |
|---|---|---|
| `campaign-stats` | Send, failure, delivery, click counts per campaign | Names, channels |
| `campaigns/search` | Names, channels, statuses, delivery controls | WhatsApp and connected-apps campaigns, which it rejects outright |
| Report export (CSV) | Everything including WhatsApp and connected apps | Requires a human to generate the export first |

The third source needs a person to click through the dashboard, which is exactly
how the capture rules like it. Nothing is scraped, nothing is automated.

## Collection

[`collector.py`](../app/collector.py) calls
`POST /core-services/v1/campaign-stats` on `api-{dc}.moengage.com`. Auth is the
`MOE-APPKEY` header plus HTTP basic auth with the workspace id and API key.
Windows cap at 30 days, pages at 10 campaigns, rate limit 100 calls a minute.

### Defensive normalisation

The documented response nests metrics by platform, then locale, then variation,
and the nesting genuinely varies by campaign type. Rather than asserting a
schema, three recursive walkers handle any depth:

- `_sum_metrics` adds up known metric keys (`attempted`, `sent`, `failed`,
  `delivered`, `impression`, `click`, `opened`, `read`, `unsubscribe`,
  `conversions`) wherever they appear as numbers.
- `_collect_failure_reasons` merges every `failure_breakdown` dict found at any
  level.
- `_find_name_and_channel` looks for name and channel keys under several
  spellings, recursing until it finds them.

A campaign nested under both `ANDROID` and `IOS` therefore comes out with its
platform metrics summed, which is what
[`test_collects_and_normalises_across_nestings`](../tests/test_collector.py)
asserts.

### Pagination, as verified live

Two facts are recorded in comments because they were discovered against the real
API and are not obvious from the documentation:

- `offset` is a **record** offset, not a page number. Advancing by 1 slides the
  window by one campaign. The collector advances by the page size.
- The API returns **empty pages mid-range** for some campaign types while later
  offsets still hold data. An empty page is therefore not the end, and the
  collector walks the whole declared range using `total_campaigns` or
  `total_pages * limit` as the bound.

Both are pinned by tests, including one named for the behaviour it protects
([`test_empty_mid_page_does_not_end_collection`](../tests/test_collector.py)).

### Failure as data

Every error path returns rather than raises, with `ok`, whatever was already
collected, and a `detail` written for a human:

| Status | Message |
|---|---|
| 401, 403 | The keys were rejected, and some accounts issue separate report-api keys |
| 429 | The 100-per-minute limit was reached, already-collected pages are kept |
| Other 4xx/5xx | The status and the first 300 characters of the body |
| Network error | The exception type, truncated |

Every page's raw response is archived to `raw_collect/` before parsing.

## Enrichment

The stats API returns numbers but no names or channels, which makes findings
unreadable and blocks the correct per-channel rate. [`enrich.py`](../app/enrich.py)
fills the blanks from `POST /core-services/v1/campaigns/search`.

Verified live and recorded in the module docstring: the response is a **bare JSON
list**, not an envelope, and each entry carries `campaign_id`, `channel`,
`status`, `sent_time`, `basic_details.name`, and `delivery_controls`.

The endpoint's constraints shaped the code:

- `limit` is capped at 15 by the API.
- The unfiltered search returns only a push and SMS slice, so each channel gets
  its own filtered query. `SEARCHABLE_CHANNELS` is `("PUSH", "SMS", "EMAIL")`.
- WhatsApp and connected-apps are rejected with HTTP 400 under every spelling
  variant that was probed. They are simply not exposed here.
- The rate budget is small (an observed `x-ratelimit-remaining` of 9 on the first
  call), so pages are fetched sparingly and a 429 stops cleanly, keeping the
  partial directory.

`enrich_records(records, directory)` fills empty names and channels in place and
returns how many records changed. It **never overwrites** a value the stats API
did provide, which is asserted directly by
[`test_enrich_fills_blanks_but_never_overwrites`](../tests/test_collector.py).

## Report ingestion

[`report_ingest.py`](../app/report_ingest.py) closes the WhatsApp gap. It is the
only documented route to WhatsApp and connected-app campaign metadata.

The flow is human-initiated by construction: someone creates the export in the
dashboard (Reports, Campaigns, New report, delivery "rest api"), and plan B
fetches the file that person chose to generate. The step-by-step is in
[`../docs/report-export-howto.md`](../docs/report-export-howto.md).

`GET /campaign_reports/rest_api/{app_id}/{filename}` with a `Signature` header of
`sha256("app_id|filename|secret_key")`. Reports expire 7 days after generation
and ranges cap at 90 days.

Parsing is deliberately tolerant, because the exporter picks the columns:

- `_decompress` sniffs magic bytes: `PK\x03\x04` for zip, `\x1f\x8b` for gzip,
  and otherwise treats the payload as a plain CSV. The API answers
  `application/gzip` while the dashboard names files `.zip`, so both must work.
- `_parse_rows` normalises headers (lowercase, stripped, BOM removed) and maps
  them through `_HEADER_ALIASES`, so `Campaign ID`, `campaign_id`, and `id` all
  land on the same field. Unknown columns are kept under their normalised name
  rather than dropped.
- `directory_from_rows` emits the same directory shape `campaigns/search`
  produces, so `enrich_records` works unchanged on either source.

Two functions with the same contract:

- `download_campaign_report(...)` fetches by signature. Nothing is archived on an
  auth failure, since there is nothing to keep.
- `ingest_report_bytes(filename, payload)` parses a file the team already has.
  MoEngage serves a report only through the channel it was created with, so an
  email-delivered export cannot be fetched through the REST API. This function is
  built and tested but has no HTTP route yet.

Both archive the payload byte-for-byte before parsing, and both keep the archive
even when unpacking fails, saying so in the `detail`.

## Audit assembly

[`audit.py`](../app/audit.py) turns everything stored into the audit data
contract. Two sources of findings.

### Waste findings, from collected history

Records are grouped by channel. For each channel with a non-zero failure count:

```
window_waste = failed_sends x channel_rate_in_paise
annual       = window_waste x 365 / observed_window_days
```

Two details in the arithmetic:

- The denominator for "out of N sent" uses `max(sent, attempted)`, because some
  campaign types report one and some the other. That prevents a false zero.
- The observed window is derived from the earliest `window_start` and latest
  `window_end` across records, defaulting to 14 days if the dates are unusable.

Severity is `high` at or above ₹50,000 of annual waste, `medium` below it. Each finding carries a
`cost_math` string that spells out its own arithmetic:

> 5,000 failed sends x ₹0.86 per whatsapp = ₹4,300 in 14 days, about ₹1.1 lakh a
> year at this rate.

That string is not decoration. The business rule is that every rupee figure shown
to a customer is computed from a visible formula, never hardcoded, and a test
asserts the arithmetic appears next to the number.

Channels that never resolved are reported as "sends that never arrived (channel
not yet resolved)", priced at the conservative default rate, and the text says
in-line that a conservative default was used. That is the honest handling of the
WhatsApp gap before a report export is imported.

### Rates

[`../rates.yaml`](../rates.yaml), in paise per message:

| Channel | Rate | Basis |
|---|---|---|
| whatsapp | 86 | Meta's published India marketing rate |
| sms | 25 | A typical A2P rate |
| email | 4 | Near-zero infrastructure cost |
| push | 1 | Near-zero infrastructure cost |
| *default* | 10 | Deliberately conservative, used when the channel is unknown |

These are editable estimates, not gospel, and every audit states the rate it used
next to the figure. Importing a report export moves resolved WhatsApp campaigns
from the ₹0.10 default to the real ₹0.86 rate, which is usually the largest
single change to an audit's totals.

### Check-run findings

`check_run_findings` folds stored pre-send checks into the same report. Every run
with a `blocked_findings` verdict becomes a message-integrity finding naming the
campaign and the run id. This is the one place the two planes meet.

Findings the customer's own team marked intentional are set aside first. A run
whose findings were all marked drops out entirely, and a run with some marked
reports the rest and says how many were set aside. Selling a customer a decision
they already made as a defect would be wrong; deleting it silently would be
worse. See [07-acknowledgements.md](07-acknowledgements.md).

These findings carry no rupee figure. The pre-send engine sets
`estimated_saving_paise` to 0 on every finding today, so only collected history
contributes to the money total (see [06-operations.md](06-operations.md)).

### The `not_verified` section

`assemble_audit` attaches a fixed list of checks that could not run, each naming
the access tier that would unlock it: vendor suppression lists, continuous
monitoring, warehouse or SDK access. This is the never-silently-pass rule applied
to the sales document, and it doubles as the honest upsell into the monitoring
pilot.

## Rendering

[`report.py`](../app/report.py) turns the audit contract into one self-contained
HTML file. No template engine, no external assets, `@page A4`, print-to-PDF
friendly, so it can be emailed as-is and forwarded to the recipient's boss.
On screen, `/audit-report` adds a small back-to-the-app / download-pdf toolbar,
marked `.noprint` so it never appears in the printed or exported document -
the file that actually gets forwarded stays exactly the audit, nothing else.

Structure, in order:

1. Header with customer, period, and the `prepared_by` line
2. Three cards: annual waste, critical finding count, campaigns and flows examined
3. A headline paragraph naming the single largest finding
4. Every finding ranked by rupee impact, as a table
5. The same findings in detail, each with what we found, the evidence, what it
   costs, and what to do
6. What we checked and could not check, with the unlocking access tier
7. Method, stating read-only access and the rulepack version
8. What happens next, which is the monitoring pitch

Rules encoded in the renderer:

- **Ranking is by cost**, not severity. A finding worth ₹1.1 lakh a year appears
  above one worth ₹93,500 regardless of label.
- **Every interpolated value is escaped** with `html.escape`. Tested with script
  tag and image payloads in the customer name and finding titles.
- **Rupee formatting** switches to lakh notation above ₹1,00,000.
- **The product name is a parameter.** `prepared_by` defaults to `"plan B"`;
  passing a different value changes every occurrence. A test asserts the retired
  brand name appears nowhere in the output.

`sample_audit()` returns a fully worked example with representative findings,
clearly labelled illustrative in the customer name. It drives the template
preview and most of the report tests. Running
`python -m app.report` writes `sample_report.html` (gitignored).

## The operator endpoints

Three routes drive this plane. All three take credentials from the form or, if
blank, from the environment, so keys need not transit the browser.

### `POST /api/collect`

```bash
curl -X POST http://localhost:8321/api/collect \
  -F "start_date=2026-08-01" -F "end_date=2026-08-14"
```

Collects stats for the window, then best-effort enriches names and channels from
`campaigns/search`, then stores. An enrichment failure never loses collected
stats. Returns campaigns collected, rows stored, pages fetched, records enriched,
and the enrichment detail message.

### `POST /api/report-import`

```bash
curl -X POST http://localhost:8321/api/report-import \
  -F "filename=planb_aug_20260814.zip"
```

Downloads the named export, builds a directory from its rows, backfills every
stored history record, and saves. Returns row count, directory size, and how many
records were enriched.

### `GET /audit-report`

```
http://localhost:8321/audit-report?customer=acme&period=1%20to%2014%20august
```

Assembles and renders live from whatever is stored. No caching, no build step:
collect more, import a report, reload, and the numbers move.

### `GET /audit-report.pdf`

The same assembly, rendered to an actual pdf file by
[`report_pdf.py`](../app/report_pdf.py): headless chromium (via Playwright)
opens the same self-contained HTML `render_report` produces and prints it,
so the result is pixel-for-pixel what the browser's own print-to-pdf would
give you, flexbox card row included, one click instead of the print dialog.
Requires the browser binary once: `playwright install chromium`.

Next: [05-extension.md](05-extension.md).
