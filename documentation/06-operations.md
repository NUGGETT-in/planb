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
uvicorn, pydantic, python-multipart, httpx, pyyaml, jinja2, pytest, psycopg
(the postgres driver, no ORM) and python-dotenv. Versions match what the team
already runs elsewhere.

Also needs the local Supabase stack for the database, auth and the test
suite: `npx supabase start` (Docker required - the CLI itself needs no global
install), then copy [`../.env.example`](../.env.example) to `.env` and fill
in the four values `supabase start` prints.

`python-multipart` is not optional. Every route that accepts a form or an upload
fails at request time without it, with `RuntimeError: Form data requires
"python-multipart" to be installed`. If most of the suite passes but everything
touching an upload errors, that is the cause, and it usually means the tests ran
against a different interpreter than the project venv.

## Running

```powershell
.venv-win\Scripts\python.exe -m uvicorn app.server:app --port 8321
```

Or double-click [`../start-waffled.bat`](../start-waffled.bat), which does the same
on port 8321 from the script's own directory. Ctrl+C stops it.

Add `--reload` while developing. Bind to `127.0.0.1` explicitly if you do not
want the server reachable from the local network, which matters because the
store holds customer captures.

The first line it prints says where the database is
(`waffled database: aws-0-ap-south-1.pooler.supabase.com (ap-south-1)`).
[`../app/residency.py`](../app/residency.py) refuses to open a pool against a
remote host outside ap-south-1, or one whose region cannot be read at all -
the hosting decision in `06-technical-annex.md` is checked rather than
remembered. `docs/move-to-mumbai.md` is the runbook if it ever needs moving.

### Seeding a demo

A fresh database is empty, and a demo should not depend on MoEngage's api
being up, on its rate limit, or on the 30-day window that answers http 500.
Every stats response we ever collected was archived before it was parsed, so
[`../scripts/seed_demo.py`](../scripts/seed_demo.py) replays that archive into
a signed-up user's organisation:

```powershell
.venv-win\Scripts\python.exe scripts/seed_demo.py you@example.com --dry-run
.venv-win\Scripts\python.exe scripts/seed_demo.py you@example.com
```

It invents nothing. The records go through `records_from_stats_payload`, the
same normalisation a live collection uses, and the archived campaign-search
responses and report zip supply the names - so the audit report shows the same
real traffic, from the same real account, that a live collection would. With
an empty `raw_collect/` it says so and stops rather than making numbers up.

## Testing

```powershell
.venv-win\Scripts\python.exe -m pytest -q
```

524 tests across 30 files. Database tests use the configured Supabase project, and `.env` points at the shared one: to skip them locally, point `SUPABASE_URL` at a dead address, give dummy keys and blank `DATABASE_URL` on the command line (the exact command is in AGENTS.md). Every MoEngage HTTP client is still
monkeypatched, so the suite never contacts MoEngage. Database cases need the
configured Supabase database (hosted or local); hosted tests require internet.
Isolation comes from row level security rather than a fresh sqlite file per test.

| File | Tests | Covers |
|---|---|---|
| [`test_pipeline.py`](../tests/test_pipeline.py) | 38 | HAR parsing, both rulesets, the engine contract, the site end to end, the SMS and email rules |
| [`test_collector.py`](../tests/test_collector.py) | 16 | Pagination, nesting normalisation, enrichment, waste arithmetic, audit assembly |
| [`test_report.py`](../tests/test_report.py) | 10 | Totals, cost ranking, required sections, escaping, the naming rule, the screen-only back toolbar, no pdf link |
| [`test_report_ingest.py`](../tests/test_report_ingest.py) | 7 | Signature auth, zip and gzip unpacking, tolerant CSV headers, the directory bridge |
| [`test_server.py`](../tests/test_server.py) | 17 | Every route answers, human errors get pages, API errors stay JSON, the channel is named, the team page survives an invite, the audit report's back link and the retired pdf route |
| [`test_extension_contract.py`](../tests/test_extension_contract.py) | 6 | The synthetic HAR shape, across classic push, rich push, SMS, email, and in-app |
| [`test_summary.py`](../tests/test_summary.py) | 5 | The campaign review list: grouping, compliance switches, clipping, invented rows |
| [`test_docs.py`](../tests/test_docs.py) | 12 | The drift guard: docs quote the real versions, the rule table row by row, test counts, module line counts, routes, tables, takes, and every module |
| [`test_brief.py`](../tests/test_brief.py) | 44 | Briefs: parsing a sheet, normalised comparison, all three comparisons, snapshotting, never guessing a brief onto a campaign, and loading a snapshot from a pasted google sheets link |
| [`test_brief_drive.py`](../tests/test_brief_drive.py) | 13 | A pasted google sheets link to xlsx bytes: id extraction never fetches the pasted url itself, sharing failures read as a fixable message, an access-denied html page is never mistaken for a spreadsheet |
| [`test_acknowledge.py`](../tests/test_acknowledge.py) | 20 | The findings checklist: sinking without hiding, judgements following a campaign, and the stored verdict staying untouched |
| [`test_deeplinks.py`](../tests/test_deeplinks.py) | 39 | Link harvesting, url classification, the token rule, dead links, homepage fallbacks, and what a link check cannot tell you |
| [`test_autocapture.py`](../tests/test_autocapture.py) | 20 | Automatic capture: the one-campaign buffer rule, the consent defaults including the automatic-check gate, the badge's one-line answers, and that no part of the extension ever reloads a tab |
| [`test_panel_render.py`](../tests/test_panel_render.py) | 7 | What the panel draws: the sheet checks counted rather than repeated, the couldn't-check list open and complete, an empty answer still saying how much ran, and no finding ever filtered out |
| [`test_presentation.py`](../tests/test_presentation.py) | 12 | The sorted answer: problems, passed, didn't apply and couldn't check kept apart, every rule with plain words, and no check dropped while sorting |
| [`test_check_catalog.py`](../tests/test_check_catalog.py) | 28 | The check catalog: each new check fires on the mistake it exists for and stays quiet on the healthy version, a setting the capture never carried is unknown rather than empty, and a company's edits change numbers and strictness but can never reach a check's logic |
| [`test_invites.py`](../tests/test_invites.py) | 30 | Invite links: the token is unguessable and expires, an expired invite joins nobody, a bad link reveals nothing, the wrong signed-in person is refused, re-inviting replaces rather than stacks, signing up as an invited address without the link joins nothing (the 7 Oct takeover), opening the link before or after signing up joins, a forwarded link does not, anonymous callers cannot try tokens, inviting an existing member is refused, only an admin can invite or change a role, the last admin cannot demote themselves, and mail failures are reported rather than swallowed |
| [`test_google_auth.py`](../tests/test_google_auth.py) | 11 | Google sign-in, callback safety and replacement of dead idle database connections before a request starts |
| [`test_personalisation.py`](../tests/test_personalisation.py) | 15 | Placeholders read with MoEngage's own grammar: the real email that v1 wrongly blocked stays unblocked, comments, loops, auxiliary data and fallbacks are valid, broken syntax still blocks, unknown names and missing fallbacks warn |
| [`test_brand.py`](../tests/test_brand.py) | 10 | The orange identity's non-negotiables: small orange text and the button label area pass WCAG AA contrast, the bright orange is never used for small text, the stylesheet is safe to include through Jinja, every page takes its logo from one place, and the sign-in page stays labelled and free of innerHTML |
| [`test_pricing.py`](../tests/test_pricing.py) | 15 | What a catch was worth: sized on the account's own history, the median so one giant campaign cannot distort it, no figure at all without a basis, compliance rules left uncosted, and an acknowledged finding stops counting |
| [`test_hosting.py`](../tests/test_hosting.py) | 13 | Hosting: the production proxy forwards each extra domain with its www and never a name the registries did not know, the guide checks exactly those domains, `scripts/check_hosted.py` passes a healthy site and names what is wrong with a broken one, and the helper that runs setup against another env file tells projects apart without a password and refuses the development database |
| [`test_hardening.py`](../tests/test_hardening.py) | 28 | Found by attacking the app before hosting: a null byte or an unusual character in a search, rule or sign-in token is refused instead of crashing the server, a sign-in outage is a 503 rather than a logout or a 500, every file the Dockerfile copies survives the `.dockerignore` (a stylesheet every page includes did not), health probes answer HEAD, the interactive API docs are off unless asked for, pages cannot be framed, HSTS only on https, every form control has an accessible name, and a request larger than a route legitimately takes is refused before it is read |
| [`test_residency.py`](../tests/test_residency.py) | 9 | The ap-south-1 lock: mumbai accepted, singapore refused by name, a region we cannot read refused rather than assumed, and the override that must be a reason and announces itself |
| [`test_badge.py`](../tests/test_badge.py) | 14 | The on-page badge: visible regardless of arming, dims and lights up live, never reads the host page, detection rides the existing capture signal, a click never arms capture itself |
| [`test_extension_v1.py`](../tests/test_extension_v1.py) | 1 | extension runtime lifecycle and website session |
| [`test_rule_drafting.py`](../tests/test_rule_drafting.py) | 23 | Model schema, provider boundaries, failures, one bounded retry on a malformed reply, admin/CSRF, review-before-save, and that a confirmed rule is announced by name and shown even when the page was left on a folder that would hide it |
| [`test_v1.py`](../tests/test_v1.py) | 33 | Five-channel acceptance, custom rules and campaign scoping, immutability, Google protocol errors, tenant isolation and browser session security |
| [`test_welcome.py`](../tests/test_welcome.py) | 9 | The first-run checklist: steps tick from real workspace data, the extension step waits for a real capture, optional steps never block ready, a member is not asked to invite |

The database tests need the local supabase stack (`npx supabase start` -
Docker) and the four `SUPABASE_*`/`DATABASE_URL` env vars from `.env.example`
sourced first. Without them those tests **skip** with a plain message and the
rest of the suite still runs: about 232 of these tests never touch postgres -
link classification, brief parsing and normalisation, the rulepack, the panel
and badge, the docs drift guard - and losing them on a machine without Docker
would mean nobody could check their own work locally. The skip lives on the
`org` fixture in `tests/conftest.py`, which every database test reaches through
directly or via `client`. Isolation no longer comes
from a fresh sqlite file per test - it comes from every test getting its own
freshly created user and organisation (the `org`/`client` fixtures in
`conftest.py`), and row level security means one test's organisation cannot
see another's rows even if a query forgot a filter. A test that writes still
monkeypatches `server.RAW_DIR` to `tmp_path`, the same as before.

The suite is not only regression cover. Several tests assert product promises
rather than code behaviour, and they are the ones to keep green above all others:

- `test_same_capture_twice_gives_identical_verdicts`, determinism
- `test_missing_inputs_never_silently_pass`, the honesty rule
- `test_missing_route_reports_not_verified_never_guesses`, the guard never guesses
- `test_untrusted_text_is_escaped`, no injection into the deliverable
- `test_naming_rules`, the retired brand name never appears
- `test_missing_fields_never_invent_rows`, the review list shows only what was
  actually captured
- `test_the_verdict_describes_the_campaign_on_screen_not_the_previous_one`, an
  unattended capture never checks a campaign the marketer already left
- `test_v1_capture_defaults_on_and_can_be_paused`, automatic V1 capture with a saved pause
- `test_no_polling_anywhere_in_the_extension`, no background polling, ever
- `test_an_app_only_campaign_is_not_reported_clean`, a deeplink nobody could
  follow is never a pass
- `test_a_javascript_shell_is_not_called_rendered`, the honest limit of a link
  check, reported rather than hidden
- `test_the_stored_verdict_is_never_edited_by_a_judgement`, a marketer's opinion
  is a layer, never an edit
- `test_acknowledged_findings_sink_but_stay`, a checklist that hid things would
  be a silent pass by another route

### CI

[`../.github/workflows/tests.yml`](../.github/workflows/tests.yml) runs
`python -m pytest -q` on Python 3.12 on every push to main and every pull
request, with pip caching keyed on `requirements.txt`. It also starts the
local Supabase stack the suite needs (`supabase/setup-cli` then
`supabase start` - Docker is preinstalled on GitHub-hosted runners) and
exports the four connection env vars from `supabase status -o json` before
the suite runs.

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

### Signing in with Google

Optional, and off until it is configured in Supabase - the button is on the
login page either way, and without the provider enabled Supabase answers the
authorize call with a plain error the callback page shows as-is.

Two steps, neither of them in this codebase:

1. **Google Cloud Console** - create an OAuth 2.0 Client ID (type: Web
   application) with one authorised redirect URI:
   `https://<project-ref>.supabase.co/auth/v1/callback`. That is *Supabase's*
   callback, not ours: Google talks to Supabase, Supabase returns to us.
2. **Supabase dashboard** - Authentication -> Providers -> Google, paste the
   client id and secret. Then Authentication -> URL Configuration, add every
   origin the app runs on (`http://localhost:8321` for development) to the
   redirect allow-list, or Supabase refuses the return.

How it fits what was already here: the tokens come back in the URL **fragment**,
which a browser never sends to a server, so `/auth/callback` cannot see them
even in principle - no access log, proxy or referer header on the way there can
hold a session. The page reads them client-side and posts them to
`/auth/session`, the same door password sign-in uses, so there is still exactly
one place tokens become a cookie session and this backend still never sees a
credential.

Password sign-in stays enabled alongside Google. Extension v0.2 reuses either
website session through the named waffled cookies; there is no separate extension
login. The website and extension must be in the same Chrome profile. See
[extension architecture](05-extension.md) for the refresh and origin boundaries.

Invites are accepted by opening the invite link while signed in as the invited
address (see `accept_invite`), whichever way the person signs in. An address alone,
Google-verified or not, never joins anyone to an organisation.

Sending an invite email is optional, and off until these are set. With none of
them the invite still works: the team page shows a link to copy and says
plainly that nothing was emailed. See [`../app/mailer.py`](../app/mailer.py).

| Variable | Meaning | Default |
|---|---|---|
| `SMTP_HOST` | Mail server, for example `smtp.gmail.com`. Nothing is sent without it. | none |
| `SMTP_PORT` | `587` for starttls, `465` for implicit tls | `587` |
| `SMTP_USER` | Login. Omit for a server that does not authenticate. | none |
| `SMTP_PASSWORD` | An app password, never an account password | none |
| `MAIL_FROM` | The From header, for example `waffled <no-reply@example.in>` | none |
| `PLANB_BASE_URL` | Overrides the URL invite links are built from. Only needed behind a proxy that terminates TLS, where the app itself sees plain http. | the request's own base url |

A send that fails is reported on the team page with the reason, and the link
is shown anyway. That is deliberate: a notification layer that quietly does
nothing is worse than none, because the admin believes the person was told.

### Content files

Editing these changes behaviour with no code change and no deploy of new logic.
See [03-check-pipeline.md](03-check-pipeline.md) for the formats.

| File | Controls |
|---|---|
| [`../rulepacks/pack_v1.yaml`](../rulepacks/pack_v1.yaml) | Which checks run (currently version 10, 50 rules) |
| [`../rulesets/moengage.json`](../rulesets/moengage.json) | What is read from MoEngage (currently version 13) |
| [`../rulesets/demo.json`](../rulesets/demo.json) | The synthetic test vendor |
| [`../rates.yaml`](../rates.yaml) | Per-channel rupee rates for the waste arithmetic |

## Data on disk

| Path | Contents | In git |
|---|---|---|
| Postgres (Supabase) | Organisations, members, captures, check runs, briefs, brief pins, acknowledgements, collected history | No (schema migrations under `supabase/migrations/` are) |
| `raw_briefs/{org_id}/` | Uploaded brief sheets, byte-for-byte | No |
| `raw_uploads/{org_id}/` | Uploaded HAR files, byte-for-byte | No |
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

The production path is the Mumbai Docker host in [10-launch.md](10-launch.md); the click-by-click
version for `app.waffled.in` is [`docs/hosting-production.md`](../docs/hosting-production.md), and
`scripts/check_hosted.py` checks a deployment from outside afterwards. (A free Render demo on the
development database ran from 30 Sep to 19 Oct 2026 and has been removed.)

**Public-address hardening.** The interactive API docs (`/docs`, `/redoc`, `/openapi.json`) are off unless
`PLANB_API_DOCS=1`; every response carries `X-Frame-Options: DENY` and `frame-ancestors 'none'`, and HSTS is added
on https only. `/healthz` and `/readyz` answer HEAD as well as GET, so an uptime monitor probing with HEAD does not
read the service as down. The sign-in service being unreachable returns a 503 with a plain message; it is never
treated as being signed out. Request bodies are capped by declared length (2 MB for ordinary routes, 12 MB for brief
sheets, 110 MB for captured sessions and reports) and refused with a 413 before anything is read into memory.

What a first deploy has to account for:

- **The store.** Postgres now, via Supabase - local Docker in development
  (`npx supabase start`), a hosted Supabase project in production. Nine
  tables, still plain SQL, no ORM. See [02-architecture.md](02-architecture.md#storage).
- **The raw archives.** `raw_uploads/` and `raw_briefs/` are on local disk,
  laid out as `{org_id}/{file}`, and must survive restarts, or the
  raw-before-parse rule is decorative. Object storage (Supabase Storage,
  behind the same access model) is the planned replacement and has not
  landed yet - this is still a real gap for anything beyond one box.
- **Credentials.** The environment variables above, never the form fields, in
  anything shared. `SUPABASE_SERVICE_ROLE_KEY` doubly so: it bypasses row
  level security, so it belongs on the backend's host only, never in the
  extension or the browser.
- **Access control.** Every route now resolves to a signed-in user and one
  organisation before it touches the store (`app/auth.py`), and row level
  security enforces the organisation boundary in postgres itself, not only in
  application code. What has not shipped yet: the extension does not carry a
  session (see [05-extension.md](05-extension.md)), there is no invite email
  (an admin's invite link is shared by hand), and there is no hosted
  deployment - this still runs as one process on one box, now pointed at a
  multi-tenant database instead of a single-tenant file.
- **The extension's server URL.** Already configurable in the panel and persisted
  in `chrome.storage.local`, so pointing it at a hosted instance needs no rebuild.
  Its *auth*, unlike its URL, is not wired up yet.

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

**The extension's check fails with "Failed to fetch".** The waffled server is not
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

### `links_resolve` cannot fire on real captures — fixed

Closed by ruleset v6 (20 aug 2026). The ruleset's `harvest` block now pulls URLs
out of the copy fields, so the link rules run on real captures. Two silent
passes were found and fixed on the way: a campaign whose only link was an
app-scheme deeplink used to report clean, and so did a link that answered `200`
from the wrong page. See [03-check-pipeline.md](03-check-pipeline.md).

### A link check cannot see a javascript-rendered page

Real and unfixable at this layer, so it is reported rather than hidden. When a
URL answers with an HTML shell that JavaScript fills in, `deeplinks_land`
reports `could_not_verify` naming the reason instead of calling the page good.
Closing it needs a headless browser, which is a dependency and a hard-line
decision, not a code change. The contract in
[`deeplinks.py`](../app/deeplinks.py) is shaped so a browser-backed renderer
slots in behind `follow_url` without touching the rules.

### Findings carry no rupee figure — fixed

Closed by [`pricing.py`](../app/pricing.py) and rulepack v7 (8 sep 2026). Five
rules now carry a `cost` block naming the arithmetic — `wasted_sends` for a
send that was paid for and could not do its job, `extra_segments` for one that
arrives but is overcharged — and the engine prices each finding from it.

The interesting problem was the audience. A draft carries a segment
*definition*, never a headcount, so there is no number to multiply by, and
inventing one would make every figure in the product worthless the first time
a customer checked it. The audience therefore comes from the account's own
collected history: the **median** real send size on that channel, median
rather than mean because the real account holds an 11.8-million-send campaign
that would drag a mean an order of magnitude away from typical.

Three refusals hold the figures defensible:

- **No history, no figure.** The finding still fires; it carries
  `cost_unknown` naming why it could not be sized. A zero meaning "we don't
  know" and a zero meaning "this is free" must never look the same.
- **No cost block, no cost.** The compliance rules are legal exposure, not a
  per-message charge, and dressing one as rupees would make every number in
  the product arguable.
- **An acknowledged finding stops counting.** A marketer who marked something
  intentional has decided to send it; claiming credit for a saving they
  declined would be a lie in our favour.

Every figure travels with the arithmetic that produced it and the sentence
saying what it was sized on.

### Version drift in the docs — fixed, and now guarded

This has been fixed twice, which is the interesting part.

**First pass (18 aug 2026)**, when this documentation was folded into the repo:
the README moved to ruleset v4 and port 8321, the `extraction.py` docstring
started describing how rulesets actually grow, the report-export how-to moved to
port 8321, and [`audit.py`](../app/audit.py) began reading `rulepack_version`
from the loaded pack instead of hardcoding it, with a test pinning that the
audit always reports the pack actually in force.

**Second pass (19 aug 2026).** It drifted again within a day, because the
content files are the fastest-moving part of the codebase and updating a YAML
version number does not remind anyone to update prose. The docs had gone stale
on: ruleset v4 (actually v5, with the merlin-era rich-push paths undocumented),
pack v2 with 16 rules (actually v3 with 18, the two email rules undocumented),
474 tests across 28 files (actually 67 across seven), and
[`summary.py`](../app/summary.py) plus the entire campaign review list, which
was documented nowhere at all.

**Third pass (20 aug 2026).** Caught by reading rather than by the guard, which
is the point of the paragraph below. Stale after three features landed in a day:
`server.py` described as nine routes and 246 lines (ten and 292), the store's
table count left at its pre-acknowledgement value, four module line counts, and
the sample verdict in [02-architecture.md](02-architecture.md) quoting a rulepack
version two releases old. The prose about what the audit does with a blocked run
had also gone quietly wrong, which is the kind of drift that matters more than a
number.

**Fourth pass (26 aug 2026).** A read-through of every document against the
code, after the extension's refresh landed. Four things were wrong, and the shape
of them is the useful part:

- `body_present` was listed as applying to `email, push, sms, inapp`. The in-app
  channel was removed from that rule six days earlier, and the rule *table* was
  guarded — but only for which rule ids appear, so a row could say anything it
  liked in its other columns and pass.
- The `identity` block was documented as a single object with
  `last_path_segment` called "the only [take] implemented". Ruleset v8 had made
  it a list of two and added `segment_after:`.
- Matcher-level `set`, the thing that tells the engine an in-app draft url means
  an in-app campaign, was documented nowhere.
- [08-briefs.md](08-briefs.md) was missing from the index in
  [README.md](README.md) — written, linked from three other documents, and
  absent from the front door.

**The guard.** [`test_docs.py`](../tests/test_docs.py) reads the real rulepack,
the real rulesets, the real server, the real store and the real test files, and
asserts the docs quote them correctly. Bumping a pack version without touching
the prose fails CI. Twelve tests now cover:

| Checked | Against |
|---|---|
| Rulepack version and rule count | `pack_v1.yaml` |
| Every rule id has a row, and no row outlives its rule | `pack_v1.yaml` |
| Each row's severity, determinism and channels | `pack_v1.yaml` |
| Every `take` the extraction implements is named | `extraction.py` |
| Ruleset versions | `rulesets/*.json` |
| Per-file and total test counts | `tests/` |
| Every numbered doc appears in the index | `documentation/` |
| Every module in `app/` is named somewhere | `app/` |
| Every module has a row, with a real line count | `app/` |
| The route table and route count | `server.py` |
| The table count | `store.py` |

Two of those grew out of the fourth pass, and both were checked against the
exact drift they were written for: putting `inapp` back in the row fails, and
adding a `take` without documenting it fails.

The guard covers counts and coverage, not meaning. It cannot tell whether a
rule's description is *accurate*, only that a count, a version, a severity and a
channel list match. Reviewing the prose is still a human job — three of the four
findings above were prose, and only one of them is now mechanically caught.

### Deprecated FastAPI startup hook — fixed

Closed 8 sep 2026 by the lifespan handler that prints the database's region on
boot. There is no `on_event` left in the codebase.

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

Next: [07-acknowledgements.md](07-acknowledgements.md).

| [`test_launch.py`](../tests/test_launch.py) | 19 | Hosted origin permissions, production config, persistence, recovery runtime and direct-RPC pilot gate. |

See [the pilot launch runbook](10-launch.md) for durable storage, readiness, invitation-only configuration and production acceptance.

### Workspace rule rollout

Run `python scripts/setup_supabase.py` after pulling this release, before starting
the app. The additive `20260922010000_workspace_check_controls.sql` migration adds
workspace built-in overrides and reversible custom-rule removal. Existing checks
stay enabled by default; no stored verdict or customer campaign is changed.
Members can inspect the catalog; admins manage it. Test a custom rule with both
passing and failing sample values, a missing field, and a nonmatching channel.
Removing/disabling an applicable built-in must appear as not verified on the next
campaign run; the old saved result must remain unchanged.


## Plain-language rule drafting

Admins open **checks**, describe one requirement in the top text box, and select
**show me the rule**. The assistant returns an unsaved interpretation. Review its
field, condition, channel/campaign scope and failure effect, then **confirm and
add rule**. Optional manual details and sample testing remain available. Existing
rules are edited manually; drafting always proposes a new rule.

The selected default is a hosted OpenAI-compatible chat endpoint. Configure these
private `.env` entries, then restart waffled:

```dotenv
WAFFLED_RULE_LLM_PROVIDER=openai-compatible
WAFFLED_RULE_LLM_URL=https://your-provider.example/v1
WAFFLED_RULE_LLM_MODEL=your-chosen-model
WAFFLED_RULE_LLM_KEY=your-private-api-key
```

Use the provider's documented API base, excluding `/chat/completions`.
The provider must support chat completions with JSON output, `temperature` and
`max_tokens`. Never commit the key. Hosted provider pricing and data policies
apply. A teammate running their own server needs a privately supplied key and
configuration; Git deliberately does not carry credentials. Until configured,
the assistant explains the missing setup and manual creation still works.

An optional local alternative is Ollama: install from
https://ollama.com/download/windows (or the matching platform), run
`ollama pull qwen3:4b` once, and keep Ollama running on the app server computer.
Set provider to `ollama`, URL to `http://127.0.0.1:11434` and model to `qwen3:4b`.
The first request may take longer while loading. There is no per-request API fee;
the computer supplies memory and compute. See `.env.example` for both options.

Only the typed description is sent to the provider, with a fixed schema. Sheets,
captures, stored rule collections and account credentials are excluded. Avoid
pasting sensitive data into descriptions. There is no model access to tools, code
execution, database writes or MoEngage. The normal versioned save endpoint is
used only after confirmation. Campaign evaluation remains deterministic.

Supported requests use presence, literal text inclusion/exclusion/equality,
character limits or sheet matching on existing campaign fields. One requirement
per draft; semantic judgments, compound conditions and new calculation logic
are not supported. The model is instructed to ask for clarification or explain
unsupported requests; review remains essential because schema validity cannot
prove that the model understood the sentence correctly. Invalid responses,
connection failures and busy service conditions save nothing and leave manual
setup available. Requests are bounded to 2,000 characters, two simultaneous
model calls, a 60-second read timeout per attempt and a 64 KiB response. A 502/503/504 response is retried once after one second; quota, authentication and timeout failures are not automatically retried.

After setting a provider/key, run
`python scripts/check_rule_assistant.py --live` to check six synthetic requirements
against the real model. It reports interpretations against expected fields and
operators, makes no database writes, and may incur provider charges. Without
`--live`, it checks configuration only. Unit tests mock the provider and cannot
establish a particular model's interpretation quality.

The initial selected hosted model is `gemini-3.1-flash-lite`, using
`https://generativelanguage.googleapis.com/v1beta/openai` as the API base.
Its request uses minimal reasoning effort. Create the key in Google AI Studio
and store it only in `.env` as `WAFFLED_RULE_LLM_KEY`. On Google's free tier,
use synthetic requirements: free-tier content can be used for product improvement.
Check current pricing, quotas and data terms before customer use.

## Hosting hardening (19 October 2026)

`app/request_limits.py` counts actual incoming bytes, including chunked requests and
under-declared Content-Length. Supabase 429/5xx and malformed responses produce a
503 without discarding browser sessions. The production image upgrades pip before
installing dependencies, and CI audits the installed image packages.

Production campaign checks do not fetch campaign-supplied URLs: direct private
addresses and redirects must not be able to reach server-local or cloud metadata
services. Live-link rules report not verified, and production extension packages
disable the live-link checkbox. Development network checks remain available.
Enable hosted live links only after an isolated public-only fetcher is implemented
and tested against private destinations, redirects and DNS rebinding.

The production app explicitly receives an empty SUPABASE_SERVICE_ROLE_KEY, even
if an admin accidentally includes one in the env file. Schema setup uses only
DATABASE_URL and needs no Auth API administrator key.
