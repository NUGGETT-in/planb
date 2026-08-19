# 3. The check pipeline

The pre-send half: three stages, two of them configured by data files.

```
HAR bytes ──→ har_parser ──→ extraction ──→ check_engine ──→ verdict
              (format)       (ruleset)      (rulepack)
```

## Stage 1: HAR parsing

[`har_parser.py`](../app/har_parser.py) knows the HAR format and nothing else.
HAR is a W3C-adjacent standard that every browser can export from its network
tab, which is why this module is fully built while the vendor-specific parts are
still growing.

`parse_har(data: bytes) -> HarCapture` walks `log.entries` and produces:

```python
@dataclass
class CapturedResponse:
    url: str
    method: str
    status: int
    mime_type: str
    body_json: dict | list | None
    body_size: int
```

Behaviour worth knowing:

- Decodes with `utf-8-sig`, because browser exports often carry a BOM.
- Parses the body as JSON only when the MIME type says JSON. Everything else
  keeps `body_json = None`.
- Base64-decodes bodies when `content.encoding == "base64"`.
- Swallows malformed JSON into `None` rather than raising. One bad response
  should not lose the other 400.
- Raises `ValueError` with a human explanation for a non-HAR file, which the
  server turns into a 422 and an error page.

`HarCapture.json_responses(host_contains)` returns just the JSON responses,
optionally filtered by host substring. That filter is what keeps a ruleset from
having to consider third-party analytics traffic.

## Stage 2: extraction

[`extraction.py`](../app/extraction.py) turns responses into one flat field dict
using a vendor ruleset from [`../rulesets/`](../rulesets/).

### The algorithm

For every JSON response matching the ruleset's `host_contains`, for every matcher
in the ruleset:

1. `fnmatch` the response URL against `url_pattern`. Skip if no match.
2. Walk to `root` with `dotted_get`. Skip if that path is absent.
3. For each output field, resolve its input path or paths against the root.
4. Mark `matched = True` and record the URL in `sources`.

Then apply `derive` rules, which compute fields from substring maps over already
extracted values.

### `dotted_get`

The only path resolver in the codebase, shared with the check engine. It walks
dotted paths through dicts *and* list indices (`items.0.id`), returns `None` at
the first missing step, and never raises.

### Two behaviours that matter

**Fallback paths.** A field mapped to a list means "try these in order, first hit
wins". This is how one logical `body` field covers four channels:

```json
"body": ["IOS.body", "message", "email_content"]
```

Push bodies live under `IOS.body`, SMS under `message`, email under
`email_content`. The rulepack only ever refers to `body`, so channel-specific
storage never leaks into the checks.

**First write wins.** Once a field has a value, a later matcher cannot overwrite
it (`if value is not None and out_name not in result["fields"]`). Ordering in the
ruleset is therefore meaningful.

### Multi-response joins

A single campaign can span several responses. The WhatsApp case is the clearest:
the draft response carries `whatsapp_data.template_id`, but the template's
approval status arrives from a separate `/template_meta/{id}` call. Both matchers
write into the same flat dict, so `wa_template_active` can check a field that
came from a different HTTP response than the one that named the campaign. Pinned
by [`test_whatsapp_draft_extraction_joins_draft_and_template`](../tests/test_pipeline.py).

### Ruleset format

```json
{
  "vendor": "moengage",
  "version": 4,
  "host_contains": "moengage.com",
  "matchers": [
    {
      "url_pattern": "*/draft/campaigns/get/*",
      "root": "data.campaign_draft.draft",
      "fields": {
        "campaign_name": "campaignName",
        "body": ["IOS.body", "message", "email_content"]
      }
    }
  ],
  "derive": [
    {
      "out": "channel",
      "from": "campaign_type",
      "contains_map": {"push": "push", "email": "email"}
    }
  ],
  "note": "free text: what was verified, when, and against what capture"
}
```

| Key | Meaning |
|---|---|
| `host_contains` | Substring filter applied before any matcher runs |
| `url_pattern` | `fnmatch` glob against the full response URL |
| `root` | Dotted path to the object the field paths are relative to |
| `fields` | Output name to input path, or to a list of fallback paths |
| `derive` | Compute a field by substring-matching another field, lowercased |
| `note` | Provenance. Every ruleset says what real capture verified it |

### The shipped rulesets

**[`moengage.json`](../rulesets/moengage.json)**, version 5. Two matchers. The
draft matcher pulls 26 fields covering content, sender identity, segmentation,
and delivery controls. The template matcher reads `/template_meta/{id}` for
WhatsApp template name, status, body, category, language, and provider.

Its URL pattern uses 24 literal `?` wildcards to match a 24-character template
id, which deliberately excludes the `/template_meta/filter` endpoint. Without
that precision, the filter response would overwrite the real template's fields.
A test asserts the filter response does not pollute them.

The `derive` block maps campaign type labels to channels, so
`"General Push Campaign"` becomes `push` and `"Email Campaign"` becomes `email`.
Seven channels are mapped: push, email, sms, whatsapp, rcs, inapp, and card.

All four shipped channels are verified against real captures from August 2026:
push and WhatsApp from HAR exports, SMS and email from live extension captures.

**Two push editor generations (version 5).** MoEngage has shipped push content
in two different shapes, and a real capture of each proved both are still in
use:

- the **classic** editor puts content at `{PLATFORM}.title` and `{PLATFORM}.body`
- the **merlin-era rich push** editor nests the real content under
  `ANDROID.moeFeatures.richPush` as HTML, and keeps plain-text backups at
  `ANDROID.moeBackup.msgtitle` and `ANDROID.moeBackup.msg`

The ruleset reads the **backups**, not the rich-push HTML. That is a deliberate
choice: the backup fields carry clean text with sane lengths, so the length and
token rules measure what a person actually sees rather than counting markup. The
fallback chains encode both generations in priority order:

```json
"subject": ["IOS.title", "ANDROID.title", "ANDROID.moeBackup.msgtitle", "email_subject"],
"body":    ["IOS.body", "ANDROID.body", "ANDROID.moeBackup.msg", "message", "email_content"]
```

Because first hit wins, a classic capture never reaches the backup paths, and a
rich-push capture (where `ANDROID.title` is absent) falls through to them. One
`body` field still covers all four channels, and no rule learned anything about
push editors.

**[`demo.json`](../rulesets/demo.json)**, version 1. A synthetic vendor for the
test suite and the demo flow. It exercises the engine end to end without
pretending to know any real platform's shapes, and it is the only ruleset that
extracts a `links` field.

## Stage 3: the check engine

[`check_engine.py`](../app/check_engine.py) evaluates a rulepack against the
extracted fields.

### Per-rule evaluation order

For each rule, in this order, with the first gate that trips deciding the
outcome:

1. **Channel filter.** If `applies_to.channels` is set, and the campaign's
   channel is known, and it is not in the list, skip the rule silently. It does
   not apply.
2. **Required inputs.** Every path in `requires` must resolve to something other
   than `None`, `""`, or `[]`. A missing input produces a `not_verified` entry
   naming the missing fields. This is the never-silently-pass rule in code.
3. **Conditional guard.** If `when` is set, resolve `when.path`. If it is
   missing, that is `not_verified` with a reason saying the guard itself could
   not be evaluated. If it resolves but does not equal `when.equals`, skip the
   rule: it genuinely does not apply.
4. **Logic.** Dispatch on `logic.type`. `None` means pass, a dict means a
   finding, `{"could_not_verify": ...}` means it could not run.

Step 3 is subtle and deliberate. A promotional-copy check that only applies to
transactional SMS must not guess when it cannot tell which route the message
takes. Missing route means `not_verified`, never a pass and never a finding.
Pinned by [`test_missing_route_reports_not_verified_never_guesses`](../tests/test_pipeline.py).

### Logic types

Seven, each a fixed Python function selected by name. Nothing is `eval`'d.

| Type | Config | Fails when |
|---|---|---|
| `field_present` | `path` | The field is `None`, `""`, or `[]` |
| `regex_absent` | `path`, `pattern` | The pattern matches anywhere in the field |
| `length_max` | `path`, `max` | The field is longer than `max` characters |
| `boolean_false` | `path` | The field is exactly `True` |
| `value_in` | `path`, `allowed` | The value is not in the allowed list |
| `sms_unicode_segments` | `path` | Non-GSM characters increase the billed segment count |
| `links_resolve` | `path` | Any URL returns 4xx/5xx or is unreachable |

Findings carry placeholders the engine substitutes into the message: `{n}` for a
match count, `{len}` and `{max}` for lengths, `{value}` for the offending value,
and `{segs}`, `{gsm}`, `{chars}` for the SMS segment rule.

Two types deserve detail.

**`sms_unicode_segments`.** SMS bills by segment. GSM-7 encoding fits 160
characters per segment, or 153 when concatenated. A single non-GSM character (an
emoji, a smart quote, a curly apostrophe pasted from a document) switches the
entire message to UCS-2: 70 per segment, 67 concatenated. The rule holds the
GSM-7 charset explicitly, computes both segment counts, and only fires when the
Unicode count is actually higher. A short emoji SMS costs nothing extra and
produces no finding, which is what keeps the rule from being noise.

**`links_resolve`.** The only rule that touches the network, and only when the
caller passes `network=True`. Offline, it returns `could_not_verify` with the
reason rather than passing. Online, it tries HEAD, falls back to GET when HEAD
returns an error status, follows redirects, caps at 20 URLs, and reports both
bad statuses and unreachable hosts.

### Verdict rollup

```python
strict = [f for f in findings if f["determinism"] != "advisory"]
if strict:        verdict = "blocked_findings"
elif findings:    verdict = "advisory_only"
elif ran_clean:   verdict = "clean"
else:             verdict = "incomplete"
```

`checks_run` counts rules that reached their logic: clean passes plus findings.
Rules that ended in `not_verified` are not counted, because they did not run.

## The rulepack

[`pack_v1.yaml`](../rulepacks/pack_v1.yaml) is at `version: 3` and holds 18
rules. The filename is the pack's identity; the `version` field inside is what
gets stored with every run.

| # | Rule | Sev | Det | Channels | Requires | Logic |
|---|---|---|---|---|---|---|
| 1 | `campaign_named` | low | strict | all | | `field_present` campaign_name |
| 2 | `subject_present` | high | strict | email | | `field_present` subject |
| 3 | `body_present` | high | strict | email, push, sms, inapp | | `field_present` body |
| 4 | `wa_template_chosen` | high | strict | whatsapp | | `field_present` wa_template_id |
| 5 | `wa_template_active` | high | strict | whatsapp | template_status | `value_in` [ACTIVE, active] |
| 6 | `opt_in_not_bypassed` | high | strict | whatsapp | bypass_opt_in | `boolean_false` |
| 7 | `dnd_not_bypassed` | medium | strict | all | bypass_dnd | `boolean_false` |
| 8 | `fc_not_ignored` | medium | strict | all | ignore_fc | `boolean_false` |
| 9 | `unresolved_tokens` | high | strict | all | body | `regex_absent` |
| 10 | `unresolved_tokens_subject` | high | strict | email, push | subject | `regex_absent` |
| 11 | `sms_length` | medium | strict | sms | body | `length_max` 160 |
| 12 | `push_title_length` | medium | strict | push | subject | `length_max` 65 |
| 13 | `whatsapp_length` | medium | strict | whatsapp | body | `length_max` 1024 |
| 14 | `links_resolve` | high | strict | all | links | `links_resolve` |
| 15 | `sms_promo_on_trans_route` | medium | **advisory** | sms | body | `regex_absent` when message_type = TRANS |
| 16 | `email_preview_text_present` | low | **advisory** | email | | `field_present` email_preview_text |
| 17 | `email_subject_length` | low | **advisory** | email | subject | `length_max` 60 |
| 18 | `sms_unicode_cost` | medium | **advisory** | sms | body | `sms_unicode_segments` |

Body-and-subject rules 3 and 10 exclude WhatsApp on purpose: WhatsApp content
lives in the approved template, not in the campaign draft, so requiring a draft
body there would be a false finding. That exclusion is asserted directly in
[`test_whatsapp_verdict_catches_paused_template_and_bypassed_opt_in`](../tests/test_pipeline.py).

Rules 15 and 18 were born from a real field-test campaign in August 2026, and
their comments in the YAML say so. Rule 15 catches promotional copy riding the
transactional route, which TRAI treats as route abuse and carriers punish by
blocking sender ids. It is advisory because the words are evidence of intent,
not proof of it.

Rules 16 and 17 arrived with pack version 3, from the same era of real email
captures that put `email_preview_text` in the ruleset. Both are low severity and
advisory, because neither breaks a send:

- **`email_preview_text_present`** fires when the preview text is empty. The
  inbox then shows whatever text comes first in the body, usually raw markup or
  a "view in browser" line, on every single open. It is the one rule with no
  `requires` clause and a `field_present` logic on the same path, which is
  deliberate: an absent preview field and an empty one are the same defect here,
  so this rule is a finding rather than a `not_verified`.
- **`email_subject_length`** fires over 60 characters, where mobile inboxes
  truncate. It coexists with rule 2 (`subject_present`) and reads the same
  field.

Note that email now carries three advisory rules and no new blocking ones. That
is the intended shape: pack version 3 made email verdicts more useful without
making them more likely to say "do not send".

### Rulepack format

```yaml
version: 3
rules:
  - id: sms_length
    version: 1
    severity: medium          # high | medium | low
    determinism: strict       # strict | advisory
    applies_to:
      channels: [sms]         # omit to run on every channel
    requires: [body]          # dotted paths that must exist, else not_verified
    when:                     # optional guard
      path: message_type
      equals: TRANS
    logic: { type: length_max, path: body, max: 160 }
    finding: "the sms body is {len} characters; over 160 it bills as multiple segments."
```

Rules carry their own `version` alongside the pack version, so an individual
rule's history is traceable when the pack moves.

## How to change things

### Add a check using existing logic

Edit [`pack_v1.yaml`](../rulepacks/pack_v1.yaml). Give the rule an id, a
severity, a determinism, and a `finding` message in lowercase with no
exclamation marks and no em dashes. Add `requires` for every field the logic
reads, otherwise a missing field silently becomes a pass instead of a
`not_verified`. Bump the pack `version`. Add a test.

### Teach the system a new vendor field

Edit the vendor's ruleset in [`../rulesets/`](../rulesets/). Add the output name
and its dotted path, or a list of paths if the field moves between channels.
Bump the ruleset `version` and extend the `note` with what capture verified it.
No Python changes.

### Add a new vendor

Create `rulesets/{vendor}.json` with `host_contains`, matchers, and derive rules.
Add the vendor to the dropdown in
[`../templates/index.html`](../templates/index.html). The engine, the store, and
every rule that is not channel-specific work immediately.

### Add a new kind of check

This is the one case that touches engine code. Add a branch to `_evaluate` in
[`check_engine.py`](../app/check_engine.py), returning `None` to pass, a `make(...)`
dict to fail, or `{"could_not_verify": True, "reason": ...}` when it cannot run.
Document it in the module docstring's list, then use it from YAML.

The final `return` in `_evaluate` is the safety net: an unknown logic type
becomes `could_not_verify` naming the type, so a rulepack written for a newer
engine degrades honestly on an older one instead of appearing to pass.

Next: [04-audit-pipeline.md](04-audit-pipeline.md).
