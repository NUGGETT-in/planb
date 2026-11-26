# 2. Architecture

## The shape of the system

waffled is a Python 3.12 FastAPI application with a Postgres store (Supabase:
auth, database and row level security), plus a Chrome MV3 extension that acts
as an alternative input device. There is no queue, no worker, no cache. The
application itself still runs as one process; Supabase is the one external
service, and it is the multi-tenant control plane, not a cache or a queue.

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
| [`extraction.py`](../app/extraction.py) | 166 | Captured responses to one flat field dict, driven by a vendor ruleset. |
| [`check_engine.py`](../app/check_engine.py) | 787 | Field dict plus rulepack to a verdict. Nineteen logic types, all fixed functions, plus the workspace overrides (numbers, block or warn) a rule's `tunable` allows. Prices each finding via `pricing.py`. |
| [`personalisation.py`](../app/personalisation.py) | 176 | Sorts every placeholder in a draft into broken, unrecognised, no-fallback or fine, using the vendor's own template grammar from its ruleset. |
| [`brief.py`](../app/brief.py) | 454 | A sheet saying what a campaign was asked to be: workbook parsing, snapshotting, normalised comparison. |
| [`brief_match.py`](../app/brief_match.py) | 133 | Which sheet row is the campaign on screen. Pin, then channel and name, then candidates for a human. |
| [`brief_drive.py`](../app/brief_drive.py) | 88 | A pasted Google Sheets link to xlsx bytes. No OAuth: the sheet's own "anyone with the link - viewer" setting is the access control. |
| [`deeplinks.py`](../app/deeplinks.py) | 267 | Harvest urls out of campaign copy, classify them, and follow the web ones to whatever finally answers. |
| [`summary.py`](../app/summary.py) | 90 | The same field dict rendered as the campaign review list, grouped by dashboard step. Render-time only: it stores nothing and no rule reads it. |
| [`presentation.py`](../app/presentation.py) | 251 | One run sorted for a person: problems (what, why, where to fix), passed, didn't apply, couldn't check, and whether the campaign was read at all. Additive: the verdict and findings it reads are never changed. |

Detail: [03-check-pipeline.md](03-check-pipeline.md).

### Plane B: the audit pipeline

| Module | Lines | Responsibility |
|---|---|---|
| [`collector.py`](../app/collector.py) | 191 | Pages MoEngage's campaign-stats API, normalises metrics across variable nesting. `records_from_stats_payload` is that normalisation on its own, so an archived response replays through the same arithmetic as a live one. |
| [`enrich.py`](../app/enrich.py) | 114 | Fills missing campaign names and channels from the campaigns/search API. |
| [`report_ingest.py`](../app/report_ingest.py) | 159 | Downloads and parses a dashboard CSV export, the only route to WhatsApp metadata. |
| [`audit.py`](../app/audit.py) | 199 | Assembles stored history and check runs into the audit data contract. |
| [`report.py`](../app/report.py) | 251 | Renders that contract as one self-contained HTML document. |

Detail: [04-audit-pipeline.md](04-audit-pipeline.md).

### Shared

| Module | Lines | Responsibility |
|---|---|---|
| [`server.py`](../app/server.py) | 1264 | FastAPI app, 61 routes, Jinja templates, CORS for the extension. |
| [`store.py`](../app/store.py) | 274 | Postgres queries, no ORM. Every function takes `conn` and `org_id` explicitly. |
| [`db.py`](../app/db.py) | 84 | The connection pool. Validates idle connections before checkout. Opens every query inside a transaction impersonating the calling user, so row level security is enforced the same way PostgREST enforces it. Passes the connection string through `residency.py` before opening. |
| [`residency.py`](../app/residency.py) | 158 | Where the database physically is. Refuses to open a pool against a remote host that is not in ap-south-1, or one whose region cannot be read at all. |
| [`auth.py`](../app/auth.py) | 212 | Verifies a supabase session (bearer token for the api/extension, cookies with silent refresh for the browser pages) and resolves which organisation(s) a request acts within. |
| [`acknowledge.py`](../app/acknowledge.py) | 94 | A marketer marking a finding intentional, applied when a run is read and never written into it. Also totals a run's saving, counting only findings still outstanding. |
| [`pricing.py`](../app/pricing.py) | 158 | What catching a finding was worth, in rupees, sized on the account's own collected history - or an explicit reason it cannot be sized. |
| [`mailer.py`](../app/mailer.py) | 113 | The one email this product sends: an invite. Returns why it did or did not send, so a silent failure cannot look like a delivery. |
| [`identity.py`](../app/identity.py) | 39 | The key a campaign keeps across re-checks. Depends on nothing, so anything may use it. |


### V1 workflow modules

| Module | Lines | Responsibility |
|---|---|---|
| [`custom_checks.py`](../app/custom_checks.py) | 239 | Validated, versioned client rules, organisation storage and deterministic evaluation, plus each workspace's edits to built-in checks. |
| [`google_sheets.py`](../app/google_sheets.py) | 149 | Encrypted personal Google grants; official read-only spreadsheet listing and export. |
| [`demo.py`](../app/demo.py) | 38 | Synthetic approved brief and wrong/corrected captures for five channels. |
| [`welcome.py`](../app/welcome.py) | 83 | The first-run checklist on `/welcome`: each step's state is read from what the organisation has, never from a click. |
| [`rule_drafting.py`](../app/rule_drafting.py) | 170 | Local or hosted LLM drafting with bounded schema validation, one more attempt on a malformed reply (a markdown-fenced reply is read, not rejected); no persistence or verdict evaluation. |
| [`v1.py`](../app/v1.py) | 477 | V1 routes, browser session propagation, same-origin protection, connections and demo flow. |

## Request flow: a capture reaches the pipeline

`POST /api/check` funnels through one function,
[`_process`](../app/server.py):

1. **Size guard.** Over 100 MB is refused with a plain message.
2. **Archive.** The bytes are written to `raw_uploads/{timestamp}_{uuid}.har`
   before anything reads them.
3. **Parse.** `parse_har(data)` yields a `HarCapture`. A non-HAR file raises
   `ValueError` here with an explanation aimed at a human.
4. **Extract.** `extract_campaign(capture, vendor)` applies the ruleset.
5. **Check.** `run_checks(extracted, network=...)` produces the verdict.
6. **Persist.** `save_capture` then `save_check_run`, returning a run id.

`/api/check` returns JSON and raises `HTTPException(422)` on bad input, which is
what the extension's automatic capture posts to, and what a script can post to
directly. The manual "upload a HAR file" browser form (`POST /check`) that used
to share this function was retired (pavan, 23 sep 2026): once automatic capture
existed, a second, weaker door into the same pipeline - a human hand-exporting a
HAR from devtools and choosing a file - was worth cutting rather than
maintaining. `_process` is unchanged and still shared: the demo flow and
`/runs/{run_id}/recheck` call it too, both from [`v1.py`](../app/v1.py).

## Routes

| Method | Path | Purpose |
|---|---|---|
| GET | `/healthz` | Liveness. Returns `{"status": "ok", "phase": 1}`. |
| GET | `/login` | The sign-in/sign-up page. Talks to supabase auth directly with the anon key. |
| POST | `/auth/session` | Turns the tokens the login page got back into an httpOnly cookie session. |
| POST | `/auth/logout` | Clears the cookie session. |
| GET | `/onboarding` | Name an organisation, for a signed-in user who does not belong to one yet. |
| POST | `/onboarding` | Creates that organisation and makes the caller its admin, then lands them on `/welcome`. |
| GET | `/welcome` | The getting-started checklist for a new workspace: brief, extension, first check, then optional custom checks and teammates. Each step ticks from real data. |
| POST | `/switch-org` | The nav's org switcher: re-checks membership, then remembers the choice in a cookie. |
| GET | `/team` | The org's name, the caller's role, who else is in it, and - for an admin - the invite form and every invite sent. |
| POST | `/team/invite` | The page version of `/api/org/invite`: same function, answered as the page just submitted rather than json. Returns the invite link, and whether the email went. |
| GET | `/auth/callback` | **Public.** Where Google returns, by way of Supabase. Renders a page and nothing else: the tokens arrive in the URL fragment, which a browser never transmits, so this route cannot see them even in principle. |
| POST | `/team/role` | Promoting or demoting a teammate. Separate from inviting on purpose: letting someone in and changing what they can do are different intentions, and used to ride one button. The database refuses to leave an org with no admin. |
| GET | `/invite/{token}` | **Public.** What an invited person opens before they have an account. Names the organisation, the invited address and the role, via the `invite_by_token` security-definer function - never the org's id or any of its data. |
| GET | `/` | The five most recent runs, how to set up the extension, and a link back to `/welcome` until setup is done. |
| GET | `/runs/{run_id}` | One verdict, rendered for a human. |
| GET | `/briefs` | The brief sheet in force, what each row asks for, and earlier snapshots. |
| POST | `/briefs` | Browser form: load a sheet, answered as the page rather than json. |
| POST | `/briefs/link` | Browser form: load a sheet from a pasted Google Sheets link instead of a file. |
| GET | `/history` | Every check run this organisation has made. |
| POST | `/api/check` | JSON in, JSON out. Used by the extension and by scripts. |
| POST | `/api/acknowledge` | Mark one finding intentional, or tick it back on. |
| POST | `/api/brief-upload` | Upload the sheet saying what campaigns were asked to be. |
| POST | `/api/brief-link` | Load that same sheet from a pasted Google Sheets link. No OAuth: the sheet must be shared "anyone with the link - viewer". |
| GET | `/api/briefs` | The brief snapshots on file. |
| GET | `/api/google/sheets` | Personal Google sheet listing and current workspace snapshot for the extension. |
| POST | `/api/google/sheets/import` | Import a private Google sheet using the caller's grant into the selected workspace. |
| POST | `/api/brief-pin` | Confirm which sheet row a campaign is, or clear it. |
| POST | `/api/collect` | Pull historical stats for a date window, then enrich and store. |
| GET | `/report-import` | The report-import page: what is collected, what is still unnamed, and the two ways in. |
| POST | `/report-import` | Browser form: the mailed report file, or a fetch by name. |
| POST | `/api/report-import` | Ingest a dashboard report export and backfill names and channels. |
| POST | `/api/org/invite` | An admin invites a teammate by email; it is matched to their account on first sign-in. |
| GET | `/audit-report` | Render the audit live from everything stored. |
| GET | `/api/auth-config` | Public Supabase configuration used by website sign-in and the extension worker when refreshing the shared website session. |
| GET | `/api/me` | Who a bearer token belongs to and which organisations it can act within - the extension verifies the shared website session through this endpoint. |

| GET | `/extension/download` | public | packaged extension runtime and icons |
| GET | `/connections` | Personal Google connection, spreadsheet picker and MoEngage setup. |
| POST | `/connections/google/start` | Start explicit Google read-only consent, with a ten-minute connection nonce. |
| POST | `/connections/google/complete` | Validate identities and nonce, encrypt the Google grant. |
| POST | `/connections/google/disconnect` | Remove this person's saved Google grant. |
| POST | `/connections/google/import` | Export a private sheet and save a checked immutable brief. |
| GET | `/checks` | View rules or edit an organisation-owned custom check. |
| POST | `/checks/draft` | Admin-only plain-language interpretation. Returns an unsaved validated draft or clarification. |
| POST | `/checks/save` | Admin create or edit a versioned custom rule. |
| GET | `/api/custom-checks` | Read custom rules; admins may create or edit a rule. |
| POST | `/api/custom-checks` | Read custom rules; admins may create or edit a rule. |
| GET | `/demo` | Five-channel synthetic rehearsal with wrong and corrected offers. |
| GET | `/demo/brief.csv` | Download the generated five-channel sample brief. |
| POST | `/demo/brief` | Load the synthetic brief under the demo vendor. |
| POST | `/demo/check` | Run a selected synthetic capture through the real pipeline. |
| GET | `/api/runs/{run_id}` | Read a saved verdict and its immutable provenance. |
| POST | `/runs/{run_id}/acknowledge` | Cookie-authenticated browser finding acknowledgement. |
| POST | `/runs/{run_id}/brief-pin` | Cookie-authenticated browser sheet row confirmation. |
| POST | `/runs/{run_id}/recheck` | Re-evaluate archived campaign bytes with current rules and brief, creating a new run. |

`/api/collect` and the report-import routes take credentials from the form or,
preferably, from the environment, so keys need not transit the browser.

Every route above `/healthz`, the three auth routes (`/login`, `/auth/session`,
`/auth/logout`), and the handful of account routes that resolve identity
before an organisation is known (`/onboarding`, `/switch-org`,
`/api/auth-config`, `/api/me`) now resolves to a signed-in user and one
organisation before it touches the store: the extension and scripts carry a
bearer token (`require_user`/`require_org` in [`auth.py`](../app/auth.py)), a
browser tab carries the same session as cookies instead (`web_user`/`web_org`),
because a clicked link or a redirect never attaches an `Authorization` header.
A user in more than one organisation picks which one on both paths: the
extension sends `X-Org-Id` (from its own org picker, after `/api/me` lists the
choices), a browser tab carries a `sb-active-org` cookie instead, set by
`/switch-org`. Either resolves to the one org a single-org caller belongs to
with nothing to choose. See [05-extension.md](05-extension.md)
for the extension side of that, and the Storage section below for how the
organisation boundary is enforced once a request reaches the database.

## Storage

Postgres, via Supabase: local Docker in development
([`supabase/migrations/`](../supabase/migrations/) is the schema's source of
truth), a hosted Supabase project in production. No ORM: every query in
[`store.py`](../app/store.py) is plain SQL, the same as the sqlite-era version
of this module, plus one thing sqlite never needed - `org_id` on every table
and row level security enforcing it.

**Every request runs as the calling user, not as an application superuser.**
[`db.py`](../app/db.py)'s `scoped_connection` opens each request's queries
inside a transaction that has first run `SET LOCAL role authenticated` and set
`request.jwt.claims` to that user's id - the same two things PostgREST does
before running a query on a user's behalf. That is what makes Postgres's own
row level security policies the actual isolation boundary between two
organisations' data, rather than a `WHERE org_id = ...` clause application
code has to remember everywhere. The application still passes `org_id`
explicitly on every call (a user in two organisations must still get the one
they asked for, not a mix of both they belong to) - that is defense in depth
on top of RLS, not a substitute for it.

Nine tables. Three are the tenancy layer:

- **`organization`** - one row per customer. `id`, `name`, `created_at`.
- **`org_member`** - who belongs to which organisation, and their role
  (`admin` or `member`). Primary key `(org_id, user_id)`.
- **`org_invite`** - an admin inviting someone by email before they have an
  account. Accepted only through its link: `accept_invite(token)` joins the
  caller when they hold the token and are signed in as the invited, confirmed
  address. Opening the link before signing in leaves the token in a short-lived
  httponly cookie that `POST /auth/session` spends. Until 19 Oct 2026 any sign-in
  as an invited address joined (`accept_pending_invites`, which now accepts
  nothing and stays only so older deployments keep signing in).

Six carry the product's own data, each now with an `org_id` foreign key and an
RLS policy restricting it to that organisation's members:

### `capture`

One row per parsed upload.

| Column | Notes |
|---|---|
| `id` | uuid |
| `org_id`, `created_by` | Which organisation, and which of its members |
| `filename` | As uploaded. `extension-capture.har` marks an extension run. |
| `vendor` | Which ruleset was applied |
| `raw_ref` | Path inside `raw_uploads/`, prefixed with `org_id/` |
| `matched` | Did any response match the ruleset |
| `fields` | The extracted field dict, jsonb |
| `created_at` | timestamptz |

### `check_run`

One row per evaluation, joined to its capture on every read.

| Column | Notes |
|---|---|
| `id` | uuid, the public run id |
| `org_id` | Same organisation as its capture |
| `capture_id` | FK to `capture` |
| `verdict` | One of the four verdict strings |
| `rulepack_version` | The pack version that produced it |
| `duration_ms`, `checks_run` | Run metadata |
| `findings`, `not_verified` | The full verdict payload, jsonb |
| `created_at` | timestamptz |

Storing the findings rather than recomputing them means a run stays readable
after the rulepack changes, and the stored `rulepack_version` says which pack
produced it.

### `campaign_history`

Collected historical stats. The primary key is
`(org_id, vendor, campaign_id, window_start, window_end)`, and writes are
`INSERT ... ON CONFLICT DO UPDATE`, so re-collecting a window overwrites it
rather than double-counting. That property is tested directly
([`test_recollecting_a_window_overwrites`](../tests/test_collector.py)).

### `brief`

One row per snapshot, uploaded or loaded from a link. Snapshots are never
updated in place: an edited sheet is a new brief, so a verdict can always name
the exact intent it used.

| Column | Notes |
|---|---|
| `id` | uuid |
| `org_id`, `created_by` | Which organisation, and which of its members |
| `vendor`, `filename` | Where it came from |
| `raw_ref` | The archived bytes in `raw_briefs/`, prefixed with `org_id/` |
| `content_hash` | First 16 of sha256, shown on the run page |
| `campaigns` | Campaign key to expectations, jsonb |
| `source`, `source_url` | `upload` or `drive_link`, plus the pasted url if any. Display only - matching and comparison read `campaigns`, not this. |
| `created_at` | timestamptz. Newest snapshot mentioning a campaign wins. |

See [08-briefs.md](08-briefs.md).

### `brief_pin`

One row per campaign whose sheet row a human has confirmed, keyed on
`(org_id, campaign_key)`. The sheet carries no MoEngage id, so channel and
name are all there is to match on and a small share of real campaigns share
both. A pin is stored against the campaign's own id, so it survives a rename
on either side.

### `acknowledgement`

One row per finding a marketer marked intentional, keyed
`(org_id, campaign_key, rule_id)`, written `INSERT ... ON CONFLICT DO UPDATE`.

| Column | Notes |
|---|---|
| `org_id`, `campaign_key` | `vendor:id:…`, falling back to name, then to one run |
| `rule_id` | The finding being marked |
| `acknowledged` | boolean |
| `updated_by`, `updated_at` | Who last touched it, and when |

The only table holding a human judgement rather than a machine result, kept apart
from `check_run` so a stored verdict is never edited by one. See
[07-acknowledgements.md](07-acknowledgements.md).

### Raw archives

Three directories outside the database, all gitignored, each now laid out as
`{org_id}/{file}` so one organisation's raw archive is never in the same
folder as another's even before Supabase Storage takes this over:

- `raw_uploads/` for uploaded HAR files
- `raw_briefs/` for uploaded brief sheets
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

The extension builds a HAR by hand and posts it to `/api/check`, the same
endpoint a script would use. [`test_extension_contract.py`](../tests/test_extension_contract.py)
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

**One pipeline, several front doors.** The extension, scripts, the demo flow
and a recheck all reach the same `_process`, so the server cannot tell one
caller's capture from another's. That is what kept the determinism promise
true across input methods even back when a manual upload form was one of the
doors, and it still holds with that door gone.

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

**The seam got used.** The store's docstring used to name Postgres as the
production plan and itself as where that swap would happen; it now says
Postgres, via `app/db.py`'s `scoped_connection`, and every query is still
plain SQL - fourteen tables now, three of them the tenancy layer, still no ORM.

Next: [03-check-pipeline.md](03-check-pipeline.md).

| [`deployment.py`](../app/deployment.py) | 138 | Production validation, durable storage paths, readiness and origin-specific extension packages. |

| GET | `/about` | Public product homepage and pilot contact. |
| GET | `/privacy` | Public privacy policy and deletion contact. |
| GET | `/readyz` | Database, migration and durable-storage readiness; generic 503 on failure. |
| GET | `/auth/recovery` | Request a recovery email and set a new password after token validation. |

`pilot_access` holds the server-managed pilot switch and approved workspace-creator emails. Clients cannot write it; the creation RPC enforces it too.

The administrator-only `applied_migration` ledger records Python bootstrap migrations. It has RLS enabled and no public, anon or authenticated table privileges. Supabase CLI installs create the same protected ledger; the CLI keeps its own migration history separately.

### Workspace check controls

`custom_checks.py` stores per-workspace built-in overrides in `builtin_check_setting`,
with member read access and admin writes enforced by RLS. The shared rulepack is
unchanged. `custom_check.archived` is reversible removal. Restores start disabled;
edits and state changes increment custom rule versions. Campaign runs snapshot
built-in override states and versions, and report applicable exclusions in
`not_verified`. Brief-quality diagnostics intentionally retain the standard pack.

Since 26 November 2026 a workspace can also change a built-in check's numbers,
block-or-warn and importance (`builtin_check_setting.overrides`, migration
`20261126010000_builtin_check_overrides.sql`). Only what the rule declares
`tunable`, within its bounds; never the logic. Until that migration runs,
checks run on their defaults and saving an edit says the database update is
missing, rather than failing every check.

| POST | `/checks/state` | Admin-only enable, disable, remove or restore in the current workspace. |
| POST | `/checks/builtin` | Admin-only: a built-in check's numbers, block or warn, and importance for this workspace, within the bounds the rule declares. `reset` puts it back to defaults. |
| POST | `/checks/test` | Admin-only, unsaved evaluation of a validated draft against sample input. |

| [`request_limits.py`](../app/request_limits.py) | 39 | Enforces per-route byte limits for declared and streamed request bodies before parsers can consume oversized input. |
