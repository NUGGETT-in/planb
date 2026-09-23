# 1. Overview

## The problem

A company running lifecycle messaging sends millions of push notifications,
emails, SMS and WhatsApp messages a month, built by marketers inside a vendor
dashboard. Nothing checks those campaigns before they go out. The failure modes
are boring, repetitive, and expensive:

- a personalisation token that never resolved, so 400,000 people get
  `hi {{first_name}}`
- a WhatsApp campaign attached to a template Meta paused last week, which now
  silently fails
- a link in a running flow that started returning 404 in June
- one emoji in an SMS, which drops the per-segment limit from 160 characters to
  70 and doubles the bill on every send
- a campaign configured to bypass the frequency cap, quietly messaging people
  past their own policy limit

None of this is hard to detect. It is just that nobody is looking, and the
platforms themselves have no incentive to look.

## What waffled does

Two things, sharing one engine.

**Pre-send checking.** A marketer opens their campaign draft with the waffled
browser extension installed; it captures the draft automatically and checks it
on a click. waffled parses the campaign out of it, runs a fixed rule suite, and
returns a verdict: do not send, send but read this, or clear. Every finding
names the rule, the severity, and the evidence.

**The paid audit.** waffled pulls historical send statistics from the vendor's
documented read-only APIs, computes what the observed failures actually cost in
rupees, and renders a self-contained HTML report. That report is the phase-1
deliverable, the thing a customer pays for.

## The name

The product is called **waffled**, a deliberate working name (pavan, 14 aug 2026)
used everywhere including the product surface and the audit report, until a final
name is chosen. Renaming is a template and parameter change only: the report's
`prepared_by` argument defaults to `"waffled"` and nothing else hardcodes it. A
test pins this, including the rule that the retired brand name never appears in
any output ([`test_naming_rules`](../tests/test_report.py)).

## The hard lines

These are not preferences. They are the reason the product is sellable at all,
and they are enforced in code, in tests, and in [`../CLAUDE.md`](../CLAUDE.md).

### Read-only, permanently

Nothing in this codebase creates, edits, pauses, or sends anything in a customer
system. Every outbound call is a GET, or a POST to a documented read-only stats
or search endpoint. If a change would write to a customer platform, it is out of
scope by definition.

### No scraping, no automation, no polling

There is no headless browser, no automated navigation, no background polling of
anyone's dashboard. Campaign capture is human-authorised only: a person exports
a HAR file, or arms the extension's observer. Arming is either a one-off click
or a standing opt-in that survives restarts, and in both cases it is off until a
human turns it on and revocable from the same control. The extension observes
responses the dashboard already fetched, and never issues a request of its own.
Posting a capture to the server is a separate click every time, so no campaign
is checked without somebody asking for it. See
[05-extension.md](05-extension.md).

**One movement is allowed on a customer's screen**, and it is worth naming
precisely because it sits so close to this line: with its own opt-in switched
on, running the checks reloads the campaign page first, so the dashboard fetches
its own draft again and the checks read what is on screen rather than what was
there when it opened. It is a reload, never a navigation — no url is changed, no
tab is opened, no link is followed, and nobody is moved between steps. It happens
on a click the person was already making, never on the extension's own
initiative: the service worker holds no ability to reload a tab at all. A reload
is the only refresh a read-only observer can have, because asking the dashboard
for the draft ourselves would be the extension issuing a request.

### Determinism

The same capture checked twice returns an identical verdict, minus the timing
field. Rules are fixed logic, chosen by name from a YAML file and dispatched to
Python functions. Nothing is `eval`'d. LLM calls are permitted in exactly two
future rules (segment intent, copy quality) and will be marked
`determinism: advisory` when they arrive. A test asserts byte-equality of two
runs over the same input ([`test_same_capture_twice_gives_identical_verdicts`](../tests/test_pipeline.py)).

### Never silently pass

A check that cannot run says so. If a rule's required input is missing, it lands
in `not_verified` with the reason, visible in the verdict, on the result page, in
the extension panel, and as its own section of the audit report. There is no
code path where an unrunnable check looks like a passing one.

### Raw before parse

Every uploaded HAR, every collected API response, and every downloaded report is
written to disk byte-for-byte before anything parses it. If the parser has a gap,
the archive can be reprocessed later. This applies from day one, and holds even
when the download later fails to unpack: the raw file is still kept, and the
error message says so.

### Checks are content, not code

Rules live in [`../rulepacks/*.yaml`](../rulepacks/). Extraction lives in
[`../rulesets/*.json`](../rulesets/). Adding a check, or teaching the system a
new vendor field, should not require touching engine code. See
[03-check-pipeline.md](03-check-pipeline.md) for how to do both.

## Vocabulary

Used consistently across the code, the UI, the API, and these docs.

### Verdicts

A check run resolves to exactly one of four verdicts:

| Verdict | Meaning |
|---|---|
| `blocked_findings` | At least one strict finding. Do not send until it is fixed. |
| `advisory_only` | Findings exist, but all of them are advisory. Sendable, worth reading. |
| `clean` | At least one check ran, and nothing was found. |
| `incomplete` | Nothing could be checked at all. Usually means the capture did not contain the campaign. |

### Severity

`high`, `medium`, `low` on findings. The audit report relabels these for the
customer as `critical`, `important`, `minor`.

### Determinism

`strict` (the default) or `advisory`. Only strict findings can block. An
advisory finding is evidence, not proof: the promotional-copy-on-transactional-
route rule flags word patterns, which are a signal of intent rather than
intent itself, so it never blocks a send.

### Other terms

| Term | Meaning |
|---|---|
| **capture** | One parsed HAR file plus the fields extracted from it |
| **campaign review list** | Every captured field, grouped by the dashboard step that owns it, shown next to the verdict |
| **check run** | One evaluation of a rulepack against one capture, stored forever |
| **ruleset** | A JSON file mapping one vendor's API responses to normalised fields |
| **rulepack** | A versioned YAML file of checks to run against those fields |
| **finding** | One rule that failed, with severity, message, and evidence |
| **not_verified** | One rule that could not run, with the reason |
| **acknowledgement** | A finding a marketer marked intentional. Sinks it in the list; never removes it, and never edits the stored verdict |
| **directory** | A map of campaign id to name, channel, and status, used to enrich collected stats |
| **window** | The date range a batch of historical stats covers |

## Who uses it

- **The marketer** uses the extension side panel, sees a verdict, and gets a
  "fix in: the content step" hint pointing at the dashboard
  screen to open. The findings are a checklist: anything deliberate can be
  unticked, which sinks it to the bottom and greys it out without removing it,
  and the judgement is remembered the next time that campaign is checked. Below
  the verdict is the campaign review list: everything that was captured, grouped
  by dashboard step, so the whole campaign can be eyeballed on one screen without
  clicking back through it.
- **The buyer** reads the audit report: findings ranked by rupee impact, each
  with its arithmetic shown, and a visible list of what could not be checked
  alongside the access that would unlock it.
- **The operator** (us) runs the collection endpoints, imports report exports,
  and hands over the rendered audit.

## Where the phases go

Phase 1, which is what this codebase is, ends at a report a customer pays for.
The extension is the phase-2 front door, already built and wired through the
same pipeline. The `not_verified` list is deliberately also a roadmap: each
entry names the access tier that would unlock the check, which is how the audit
becomes the sales argument for the monitoring pilot.

Next: [02-architecture.md](02-architecture.md).
