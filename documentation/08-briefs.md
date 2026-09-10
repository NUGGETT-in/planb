# 8. Briefs

Checking a campaign against what it was *asked* to be.

## Why this is a different kind of check

Every rule in the rulepack encodes a universal truth: tokens must resolve, an SMS
bills per segment, a paused template will not send. None of them know what this
particular campaign was supposed to do.

A brief is that missing half — the sheet somebody filled in before the campaign
existed, saying which segment, what offer, which date, what the copy should read.
Comparing against it catches a class of failure no rulepack ever can: a perfectly
well-formed campaign that is simply *not the one that was approved*.

## Three comparisons out of one parser

The brief normalises into the same flat field vocabulary extraction already
produces (`subject`, `body`, `channel`, `target_audience`, `send_time`). That one
decision buys three checks instead of one:

| | Question | How |
|---|---|---|
| Campaign vs rulepack | Is the campaign well formed? | Already existed |
| Campaign vs brief | Does it match what was asked for? | `matches_brief` logic type |
| **Brief vs rulepack** | **Is what was asked for even sendable?** | `run_checks` on the brief |

The third one is the one worth having, and it costs nothing extra: the brief is
already a field dict, so the entire existing rulepack runs against it unchanged.
A campaign can match its brief *exactly* and still be broken, because the brief
specified a 200-character SMS. Without that pass waffled would report "matches the
brief" and wave it through. The fix for those lives upstream, with whoever wrote
the sheet, and `POST /api/brief-upload` says so at upload time under
`problems_with_the_brief_itself`.

## Brief mismatches are ordinary findings

`matches_brief` produces a normal finding with a normal `rule_id`. That is the
whole integration: brief findings inherit the checklist, acknowledgements,
severity ordering, the `could_not_verify` discipline and the audit fold-in with
no extra code. "Yes, we changed the offer on purpose" is already expressible —
untick it, and it sinks like any other finding.

## Strict on facts, advisory on wording

| Rule | Compares | Severity |
|---|---|---|
| `brief_offer_matches` | numbers in the copy | high, **strict** |
| `brief_segment_matches` | audience | high, **strict** |
| `brief_channel_matches` | channel | high, **strict** |
| `brief_subject_matches` | subject | medium, advisory |
| `brief_copy_matches` | full copy | medium, advisory |
| `brief_send_time_matches` | send time | medium, advisory |

A wrong discount or the wrong audience is a mistake with a number attached. A
subject reworded after the brief was written is normal editing, and blocking on
it would train people to stop reading findings — which would cost more than it
saves.

`brief_offer_matches` is the one that pays for the feature. *"40% off"* in the
brief and *"30% off"* in the campaign is the mistake nobody catches by reading,
and it ships to every recipient.

## Comparison is normalised, not literal

Raw string equality would fire on every campaign and be ignored within a week.
`normalise_text` flattens the differences that are not copy changes:

- smart quotes and dashes (`It’s` / `It's`, en dash / hyphen)
- casing and runs of whitespace
- **token spelling** — a brief writes `{{first_name}}`, a dashboard stores
  `%first_name%`. That difference is not an edit.

`numbers_in` pulls out percentages, rupee figures and plain numbers, normalising
`Rs 500`, `₹500` and `₹1,250` so only real differences register. When a
comparison does fail, the message names the first point of divergence rather than
dumping two long strings at the reader.

## The two invariants

### A brief is snapshotted, never read live

A sheet edited between two runs would otherwise change the verdict of an
unchanged capture, and the hard line is that the same capture checked twice
returns an identical verdict. So the bytes are archived, hashed, and parsed once;
the snapshot is fixed at check time and its hash is recorded in the evidence of
every brief finding.

The run page shows which snapshot a verdict used, and says plainly when the sheet
on file has moved on since: *"this verdict was checked against brief `d9133407`.
The sheet on file has changed since."* Re-running picks up the new one.

### A brief is never guessed onto a campaign

This is the part most likely to be wrong in a way nobody notices, so the rules
are stated rather than implied. They come from measuring a real 1013-row client
workbook rather than from taste.

**The sheet has no campaign id, and cannot.** A brief is written before the
campaign exists in MoEngage, so there is no id to write down. The only thing both
sides hold is the campaign name, typed into the dashboard by hand by the same
person who wrote the row.

**A name on its own is not a key.** Measured on that workbook, with the
bookkeeping serial (`... - Jul W3 #691`) removed, because a real sheet will not
carry one:

| Key | Rows that collide |
|---|---|
| name alone | **25.0%** |
| channel + name | 3.0% |
| channel + name + send date | 0.0% |

A quarter of names are shared, and mostly for a good reason: *"Insurance Upsell -
Jul W1"* runs on push, SMS and RCS. Three rows, one intent per channel. Channel
costs nothing on either side — the capture derives it, and the workbook puts it
in the tab name — and it removes seven eighths of the problem.

Send date is deliberately **not** in the key. It would close the remaining 3% on
paper, but a campaign rescheduled in the dashboard would then stop matching its
own brief, turning a rare ambiguity into a routine one.

### The resolution order

[`brief_match.py`](../app/brief_match.py) tries, in order:

1. **A pin.** A human confirmed once that this campaign is that row. Stored
   against the campaign's own id via `POST /api/brief-pin`, so it survives a
   rename on either side. It is the only mechanism here that cannot be wrong.
2. **Channel plus normalised name**, exactly one hit.
3. **Anything else is not a match.** No hit, or several, returns candidates for a
   human to pin, and the rules report `could_not_verify`.

There is no fuzzy fallback. The closest pairs in the real sheet differ by a
single word — *"Travel Offer Nudge - Jul W1"* against *"... Jul W2"* — so a
threshold loose enough to absorb a typo is also loose enough to pick the wrong
week's campaign. Candidates are offered to a person; they are never adopted.
Rows on the campaign's own channel are offered first, and one name containing
another counts as a strong suggestion, because *"Diwali Sale"* against *"Diwali
Sale FINAL v3"* scores only 0.71 on similarity alone while being exactly the
rename a human needs shown.

| Situation | Reported as |
|---|---|
| No row for this channel and name | Names both, plus candidates |
| Two rows, same channel and name | Ambiguous; pin one or fix the sheet |
| Pinned row no longer in the sheet | Says so, plus candidates |
| Channel could not be determined | Says a name alone is not specific enough |
| Brief silent on that field | "the brief says nothing about `target_audience`" |
| Campaign missing the field | "the brief asks for it, but none was captured" |

## `applies_to.inputs`

The pack now runs over two different things, so a rule may declare which it is
about:

```yaml
applies_to: { channels: [email, push], inputs: [campaign] }
```

Omitted means both. Eleven rules are `campaign` only, for three reasons: the six
`brief_*` rules, because a brief cannot be compared with itself; the two WhatsApp
template rules, because they read MoEngage's internal template id and approval
state, which a sheet names rather than holds; and the unresolved-token rules,
because **approved copy contains `{{first_name}}` by
definition** — a token in a brief is the template doing its job, not a token that
failed to resolve.

That distinction is not theoretical. Before the WhatsApp rules were marked, the
1013-row client workbook reported **199 of its own briefs as unsendable**, every
one of them a WhatsApp row missing a template id it could never have had. With
the marking, the same workbook reports zero — which is the correct answer, and
the difference between a check people read and one they learn to ignore.

## The sheet format

**XLSX, one tab per channel**, which is how a real client workbook arrives. Tabs
are matched by name (`Push`, `SMS`, `RCS`, `Email`, `WhatsApp`); a `README` tab
is skipped and an unrecognised tab is reported rather than silently ignored. The
channel lives in the tab, which is the reason these are read as workbooks and not
as a flattened CSV export: the export would drop the one field that makes a name
specific enough to match.

CSV still works for a single-channel sheet, with a `Channel` column.

Headers are tolerant, in the same spirit as the dashboard report import.
`Message / body`, `Email body`, `Approved Copy` and `Script` all mean the copy;
`Segment / filter` and `Audience` both mean the segment. An unrecognised column
is kept under its normalised name rather than dropped.

The one hard requirement is a **campaign name column**. Without it there is no
way to attach a row to a campaign, and the upload is refused rather than
guessing.

## What is deliberately not built yet

**Slack and MS Teams.** The brief contract is source-agnostic, so they plug in
behind it — but a thread is not a spec. *"Actually make it 40 not 30"* three
messages later, with a 👍 as the approval, requires inference to turn into
expectations, and inference means an LLM. CLAUDE.md permits exactly two LLM
rules, both advisory. The intended shape is to split it: extraction from a thread
proposes a brief, a human confirms it once, and comparison against the confirmed
snapshot stays deterministic. An unconfirmed brief must never block a send, or
waffled starts inventing requirements.

**A live Google Sheets connection is built, the narrow way.** `POST
/api/brief-link` and the "paste a link" form on `/briefs` take a Google Sheets
url instead of an uploaded file. There is deliberately no OAuth: the sheet
must be shared *anyone with the link — viewer*, and that sharing setting is
the human's access control, sitting in Google's own share dialog rather than
ours — turning it back off is the same "revocable from the same control"
property capture arming has, just living on Google's side. waffled never signs
in to Google and never asks for account access.

`app/brief_drive.py` extracts the sheet id from the pasted link and always
builds the fetch url itself (`docs.google.com/.../export?format=xlsx`) rather
than requesting whatever url was pasted — a pasted value can only ever select
*which* sheet, never *where* the request goes. The export endpoint returns a
real xlsx with every tab intact, so it lands on the same `_rows_from_workbook`
path an uploaded workbook does, unchanged.

Fetching is a click ("load from the link"), not a subscription: there is no
polling and no watcher on the sheet. Re-checking a campaign after the sheet
changes means clicking that button again, which makes a new immutable
snapshot exactly like a re-upload would — the two invariants below hold
identically either way. `brief.source` records which door a snapshot came in
by (`upload` or `drive_link`) for the briefs page to display; nothing about
matching or comparison reads it.

Upload remains the default and is unchanged — this is a second way to hand
over the same kind of file, not a replacement.

**Writing anything back.** Posting verdicts into the channel the brief came from
would break read-only, and it would make waffled's own output an input to the next
brief. One direction only.

**A brief generated from MoEngage.** If a team exports campaigns into a tracker
and uses that as the brief, the comparison is MoEngage against itself: it always
passes and proves nothing. Nothing in the code can detect this — it is worth
asking a customer where their sheet comes from.
