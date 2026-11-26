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

Then, in order: `identity` takes the campaign id out of a matched source URL,
`derive` computes fields from substring maps over already extracted values, and
`harvest` pulls urls out of the copy those matchers produced. Harvest runs last
for a reason - it reads extracted fields, so everything it reads must already be
there.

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

**Matcher constants.** A matcher may carry a `set` block of fields the URL proves
but the body never states:

```json
{"url_pattern": "*/campaigns/inapp/draft/*", "set": {"campaign_type": "in-app campaign"}}
```

An in-app draft URL *is* an in-app campaign, and the in-app body carries no
`campaignType` for `derive` to read, so without this the channel could not be
determined at all. It obeys first-write-wins like any other field, and it keeps
the fact in the ruleset rather than in engine code.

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
| `derive` | Compute a field by substring-matching another field, lowercased (`contains_map`), or from which fields were captured at all (`present_map`); `only_if_missing` makes an entry a fallback |
| `harvest` | Pull every URL out of the named fields into a list field |
| `identity` | Take the vendor's campaign id out of the source URL |
| `note` | Provenance. Every ruleset says what real capture verified it |

### Harvested fields

`matchers` and `derive` both assume a value sits at a path. URLs do not: they
live inside the message copy, and in email inside HTML `href` attributes. The
`harvest` block names the fields to read them out of.

```json
"harvest": [
  {"out": "links", "from": ["body", "android_body", "subject", "template_body"]}
]
```

Which fields to read is data; how to recognise a URL is code, in
[`deeplinks.py`](../app/deeplinks.py). The harvester walks strings, lists and
nested dicts (rich push buries copy several levels down), de-duplicates while
keeping order, and trims sentence punctuation so `visit https://acme.in/sale.`
yields no trailing full stop.

One deliberate exception to that trimming: braces are kept when they close a
token the URL opened, so `https://acme.in/p/{{product_id}}` survives intact.
That URL is precisely the one worth reporting, and truncating it at the brace
would hide it. The field is only set when at least one URL is found, so a
campaign with no links reports `not_verified` on the link rules rather than
passing them over an empty list.

### The shipped rulesets

**[`moengage.json`](../rulesets/moengage.json)**, version 13. Three matchers. The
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

Some labels name no channel. Event-triggered campaigns from the v4 editor are
`"Autotrigger Campaign"`. A second derive entry, marked `only_if_missing`,
then reads the channel from what was captured: an Android push title or body
means push, a template id WhatsApp, a from address email, an SMS sender SMS
(`present_map`, first hit wins). The label always wins when it names one.
Those v4 drafts also keep push copy at `ANDROID.msgtitle` and `ANDROID.msg`,
which the subject and body lists now read.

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
pretending to know any real platform's shapes. It is the only ruleset that reads
`links` from a path of their own; MoEngage harvests them out of the copy instead,
because that is where they live.

### The identity block

```json
"identity": [
  {"out": "campaign_id", "url_pattern": "*/draft/campaigns/get/*",
   "take": "last_path_segment"},
  {"out": "campaign_id", "url_pattern": "*/campaigns/inapp/draft/*",
   "take": "segment_after:draft"}
]
```

MoEngage puts the campaign id in the URL that carried the draft, not in the body,
so no matcher can reach it. `identity` reads it from the matched source URL.
`take` names a fixed operation the way a rule's `logic.type` does. Two are
implemented:

| Take | Reads | For |
|---|---|---|
| `last_path_segment` | the final segment of the path | `/draft/campaigns/get/{id}` |
| `segment_after:{marker}` | the segment following a named one | `/campaigns/inapp/draft/{id}/partial` |

It is a **list**, tried in order, first hit wins. It became one in ruleset v8:
the in-app v4 editor buries the id mid-path rather than ending on it, so one
shape could not cover both editors. A single object is still accepted.

No rule reads `campaign_id`. It exists so a marketer's acknowledgements stay
attached to the right campaign across re-checks, which is why they survive the
campaign being renamed. See [07-acknowledgements.md](07-acknowledgements.md).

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

Ten, each a fixed Python function selected by name. Nothing is `eval`'d.

| Type | Config | Fails when |
|---|---|---|
| `field_present` | `path` | The field is `None`, `""`, or `[]` |
| `regex_absent` | `path`, `pattern` | The pattern matches anywhere in the field |
| `length_max` | `path`, `max` | The field is longer than `max` characters. Templated text is measured as seen: template logic and suppress markers count as nothing, placeholders are counted separately (see below) |
| `boolean_false` | `path` | The field is exactly `True` |
| `value_in` | `path`, `allowed` | The value is not in the allowed list |
| `sms_unicode_segments` | `path` | Non-GSM characters increase the billed segment count |
| `links_resolve` | `path` | Any URL returns 4xx/5xx or is unreachable |
| `urls_without_tokens` | `path` | A URL still carries an unresolved personalisation token |
| `deeplinks_land` | `path` | A URL answers, but not from the page it pointed at |
| `matches_brief` | `path`, `compare` | The field differs from what the campaign's brief asked for |

**Length limits on templated text.** A title like `hi {{UserAttribute['First Name']}} {% if ... %}...{% endif %}`
is mostly logic that prints nothing. `visible_length` in `personalisation.py` measures only the fixed text a
recipient sees. Over the limit on that alone: a finding ("at least N characters"). Inside it with room for
every placeholder at an assumed 15 characters each (`TYPICAL_DETAIL_CHARS`): a pass. In between: could not
verify, asking for a preview with a real name. Both branches of an if/else are counted, so branching copy is
estimated slightly high. Text with no template syntax is measured exactly as before.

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

**The three link types.** `links_resolve`, `urls_without_tokens` and
`deeplinks_land` share one implementation in
[`deeplinks.py`](../app/deeplinks.py), because they are three questions about
the same set of URLs. Every URL is classified first:

| Kind | Example | What can be checked |
|---|---|---|
| `web` | `https://acme.in/p/9182` | Everything below |
| `app` | `myapp://orders/1`, `intent://…` | Nothing over HTTP: it opens an app |
| `contact` | `mailto:`, `tel:` | Nothing, and nothing is wrong |
| `malformed` | `notaurl`, `https://` | Nothing: it cannot be opened at all |

`urls_without_tokens` is **offline and deterministic**. A URL that still carries
`{{product_id}}` is broken for every recipient who taps it, and no network call
is needed to see that. It is strict and high severity for that reason: an
unresolved token in copy looks careless, but one in a link is a guaranteed 404.

`links_resolve` asks whether the web URLs answer at all. Online it follows
redirects, caps at 20 URLs, and reports bad statuses and unreachable hosts.
Offline it returns `could_not_verify`. Where a campaign also carries `app` or
`malformed` links, it says so: those cannot be followed by an HTTP client, and
naming them is the difference between a check and a shrug. **This is where a
silent pass used to live.** The old implementation filtered non-HTTP URLs away
and then passed over the empty list, so a push campaign whose only link was a
deeplink reported clean without anything having been checked. That case is now
`could_not_verify` naming the scheme and the access that would settle it, and a
test asserts it.

`deeplinks_land` asks the question that survives a `200`. A deeplink to a
product that no longer exists usually redirects to the site homepage and answers
cheerfully, so `links_resolve` is satisfied while the campaign is broken. This
rule reports two landings:

- **soft 404** — the page answered `200` but its `<title>` says otherwise
- **homepage fallback** — the link named a specific path and the final URL is
  the site root

It is **advisory**, because a redirect to a homepage can be a deliberate landing
choice. A redirect that keeps the path (`http` to `https`, or a locale prefix)
is not a fallback and is tested as such.

### What a link check cannot tell you

`deeplinks_land` also carries the honest limit. When a URL answers with an HTML
shell that JavaScript fills in, whether a recipient sees a product page or an
error is decided by code the checker does not run. Rather than call that page
good, the rule reports `could_not_verify` with the reason and says a browser run
would settle it. That is the never-silently-pass rule applied to rendering, and
it follows the same pattern as the audit's `not_verified` list: the thing that
could not be checked names the access that would unlock it.

`follow_url` in [`deeplinks.py`](../app/deeplinks.py) returns `renders` as
`"yes"`, `"no"` or `"unknown"`, so a browser-backed renderer can be added behind
that contract later without any rule changing.

### Link fetching, in the open

The client identifies itself as `waffled-linkcheck/1 (pre-send campaign qa;
read-only)`. A marketing site's operator should be able to see what this is in
their logs. Every URL is fetched **once per run** and shared by all three rules
through a cache on `run_checks`: without it each rule would pull the whole
campaign's links, doubling the traffic sent at a customer's site and leaving the
rules free to disagree about what came back.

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

[`pack_v1.yaml`](../rulepacks/pack_v1.yaml) is at `version: 10` and holds 50
rules. The filename is the pack's identity; the `version` field inside is what
gets stored with every run. Version 10 added the check catalog: 22 checks a
senior lifecycle lead would run, per channel, limited to what a real MoEngage
draft carries. [11-check-catalog.md](11-check-catalog.md) lists every one, and
the ones not built yet with the field each is waiting on.

A rule may declare `tunable` numbers with bounds. A workspace can change those,
choose block or warn, and turn the rule off (`check_engine.validate_override`
and `apply_overrides`); it can never change the logic. A setting a capture
never carried is unknown rather than empty: `field_present` with
`absent_is_unknown`, or a `requires` on the parent setting, keeps "no sender is
picked" from being said about a screen MoEngage never sent.

### Placeholders, read the way the platform reads them

A draft is supposed to contain placeholders. `{{UserAttribute['First Name']}}`
in a MoEngage draft is personalisation working as designed: MoEngage fills it
in at send time. Rulepack v8 and earlier flagged every `{{...}}` as unresolved,
which on real captures meant every personalised campaign came back blocked,
with a rupee figure attached. Found on 30 September 2026 on a real email whose
placeholders all had `|default('')` fallbacks.

Since rulepack v9, [`personalisation.py`](../app/personalisation.py) reads
placeholders with the vendor's own template grammar, which lives in its ruleset
(`rulesets/moengage.json` -> `personalisation`, taken from MoEngage's Jinja
documentation). Every placeholder falls into one of four buckets:

| Bucket | Example | Rule | Effect |
|---|---|---|---|
| broken | `{{UserAttribute['x']` unclosed, `{{ }}`, `{% if %}` with no `{% endif %}`, `%%name%%`, `${name}` | `unresolved_tokens`, `unresolved_tokens_subject`, `link_tokens_unresolved` | blocks |
| unrecognised | `{{user_name}}` | `unrecognised_tokens` | warns, high |
| no fallback | `{{UserAttribute['First Name']}}` | `personalisation_fallback` | warns, medium |
| fine | the same with `\|default('there')`, comments, loop and `{% set %}` names, `MOE_NOT_SEND`, Meta's `{{1}}` | none | none |

"No fallback" is worth saying because MoEngage documents that a message
containing a null value is not sent: everyone missing that attribute silently
gets nothing. It advises rather than blocks because sometimes that is the
intent. It carries no rupee figure, since nothing says how many people lack
the attribute.

A lone `}}` is deliberately not broken: the template engine prints it as text, and
email CSS is full of them (`@media(...){.a{b:c}}`).

A vendor whose ruleset describes no grammar keeps the old reading: every
placeholder is reported as broken, and the two advisory rules say they could
not judge, rather than guessing.

### What a catch was worth

Five rules carry a `cost` block. It names the arithmetic, not the number:

```yaml
cost: { model: extra_segments, why: "the message still arrives; the waste is
        the extra billed segments, on every send" }
```

Two models exist. `wasted_sends` is for a send that was paid for and could not
do its job — an unresolved token, a dead link, a link whose personalisation
never resolved — and its quantity is the whole audience. `extra_segments` is
for a send that arrives but is overcharged, currently only the SMS unicode
rule, and its quantity is the difference in billed segments.

The audience is the hard part, and the reason this took a module of its own
([`pricing.py`](../app/pricing.py)). A draft carries a segment *definition*,
never a headcount, so there is nothing in the capture to multiply by. The
number therefore comes from the account's own collected history: the **median**
real send size on that channel. Median rather than mean, because the real
account holds an 11.8-million-send campaign that would drag a mean an order of
magnitude away from typical, and an estimate a customer can dismiss in one
question is worse than no estimate.

Three refusals keep the figures defensible:

- No history for that channel, no figure. The finding still fires and carries
  `cost_unknown` naming why. A zero meaning "we don't know" and a zero meaning
  "this is free" must never look the same.
- No `cost` block, no cost. The compliance rules are legal exposure rather than
  a per-message charge, and pricing one would make every figure arguable.
- An acknowledged finding stops counting toward the run's total. A marketer who
  marked something intentional has decided to send it.

Every figure travels with the arithmetic that produced it and the sentence
saying what it was sized on, because a number a customer cannot interrogate is
a number they will not repeat to their boss.

| # | Rule | Sev | Det | Channels | Requires | Logic |
|---|---|---|---|---|---|---|
| 1 | `campaign_named` | low | strict | all | | `field_present` campaign_name |
| 2 | `subject_present` | high | strict | email | | `field_present` subject |
| 3 | `body_present` | high | strict | email, push, sms | | `field_present` body |
| 4 | `wa_template_chosen` | high | strict | whatsapp | | `field_present` wa_template_id |
| 5 | `wa_template_active` | high | strict | whatsapp | template_status | `value_in` [ACTIVE, active] |
| 6 | `opt_in_not_bypassed` | high | strict | whatsapp | bypass_opt_in | `boolean_false` |
| 7 | `dnd_not_bypassed` | medium | strict | all | bypass_dnd | `boolean_false` |
| 8 | `fc_not_ignored` | medium | strict | all | ignore_fc | `boolean_false` |
| 9 | `unresolved_tokens` | high | strict | all | body | `template_tokens` broken |
| 10 | `unresolved_tokens_subject` | high | strict | email, push | subject | `template_tokens` broken |
| 11 | `unrecognised_tokens` | high | advisory | all | | `template_tokens` unrecognised: subject, body, links |
| 12 | `personalisation_fallback` | medium | advisory | all | | `template_tokens` no_fallback: subject, body, links |
| 13 | `sms_length` | medium | strict | sms | body | `length_max` 160 |
| 14 | `push_title_length` | medium | strict | push | subject | `length_max` 65 |
| 15 | `whatsapp_length` | medium | strict | whatsapp | template_body | `length_max` 1024 |
| 16 | `links_resolve` | high | strict | all | links | `links_resolve` |
| 17 | `link_tokens_unresolved` | high | strict | all | links | `urls_without_tokens` |
| 18 | `deeplink_lands_on_content` | medium | **advisory** | all | links | `deeplinks_land` |
| 19 | `sms_promo_on_trans_route` | medium | **advisory** | sms | body | `regex_absent` when message_type = TRANS |
| 20 | `email_preview_text_present` | low | **advisory** | email | | `field_present` email_preview_text |
| 21 | `email_subject_length` | low | **advisory** | email | subject | `length_max` 60 |
| 22 | `sms_unicode_cost` | medium | **advisory** | sms | body | `sms_unicode_segments` |
| 23 | `brief_channel_matches` | high | strict | all | | `matches_brief` channel |
| 24 | `brief_segment_matches` | high | strict | all | | `matches_brief` target_audience |
| 25 | `brief_offer_matches` | high | strict | all | | `matches_brief` body, numbers |
| 26 | `brief_subject_matches` | medium | **advisory** | all | | `matches_brief` subject |
| 27 | `brief_copy_matches` | medium | **advisory** | all | | `matches_brief` body |
| 28 | `brief_send_time_matches` | medium | **advisory** | all | | `matches_brief` send_time |
| 29 | `leftover_draft_text` | high | strict | all |  | `regex_count` subject, subtitle, body, email_preview_text, template_body |
| 30 | `repeated_word` | low | **advisory** | all |  | `regex_count` subject, subtitle, body, email_preview_text, template_body |
| 31 | `links_https` | medium | **advisory** | all | links | `urls_matching` links |
| 32 | `link_shortener` | medium | **advisory** | all | links | `urls_matching` links |
| 33 | `utm_tracking_on` | low | **advisory** | push, whatsapp | links, utm_enabled | `boolean_true` utm_enabled |
| 34 | `scheduled_timezone` | medium | **advisory** | push | timezone_offset | `value_in` timezone_offset |
| 35 | `quiet_hours` | medium | **advisory** | push | send_clock | `clock_window` send_clock |
| 36 | `push_body_length` | medium | **advisory** | push | body | `length_max` body |
| 37 | `push_title_repeats_body` | low | **advisory** | push |  | `fields_differ` subject, body |
| 38 | `push_tap_destination_valid` | high | strict | push |  | `regex_required` push_click_url |
| 39 | `push_conversion_goal_set` | low | **advisory** | push | conversion_settings | `field_present` conversion_goal |
| 40 | `push_expiry_reasonable` | low | **advisory** | push | ttl | `number_max` ttl |
| 41 | `shouting_subject` | low | **advisory** | email, push | subject | `caps_ratio_max` subject |
| 42 | `emoji_overload` | low | **advisory** | push | subject | `regex_count` subject |
| 43 | `email_from_free_domain` | high | strict | email | email_from | `regex_count` email_from |
| 44 | `email_from_noreply` | low | **advisory** | email | email_from | `regex_count` email_from |
| 45 | `email_sender_name_set` | medium | **advisory** | email | email_from | `field_present` email_sender |
| 46 | `email_preview_repeats_subject` | low | **advisory** | email |  | `fields_differ` subject, email_preview_text |
| 47 | `email_subscription_category_set` | medium | **advisory** | email |  | `field_present` email_subscription_category |
| 48 | `spammy_subject` | medium | **advisory** | email | subject | `regex_count` subject |
| 49 | `sms_sender_set` | high | strict | sms |  | `field_present` sms_sender |
| 50 | `wa_sender_set` | high | strict | whatsapp |  | `field_present` wa_sender |

Rules 21 to 26 compare the campaign against the sheet describing what it was
asked to be, and report `could_not_verify` when no brief is attached rather than
passing. They carry no `requires`: the logic type reports every missing-input
case itself, with a reason naming which side is missing. See
[08-briefs.md](08-briefs.md).

Body-and-subject rules 3 and 10 exclude WhatsApp on purpose: WhatsApp content
lives in the approved template, not in the campaign draft, so requiring a draft
body there would be a false finding. That exclusion is asserted directly in
[`test_whatsapp_verdict_catches_paused_template_and_bypassed_opt_in`](../tests/test_pipeline.py).

Rule 13 (`whatsapp_length`, pack version 8) used to require the same draft
`body` field rule 3 deliberately excludes, which meant it was never
`not_verified` for the right, deliberate reason like rule 3 — it just always
failed to find `body` on a real whatsapp capture and reported `not_verified`
on every single run, silently checking nothing. It now reads `template_body`,
the field the link harvester already trusts for whatsapp content, so the
length check actually runs. That field still carries Meta's own unfilled
`{{1}}`-style placeholders, so it can measure a little shorter than the
message Meta actually sends once a recipient's variable values are
substituted in — a known limit, not a silent one. This is also why no
equivalent fix was made for `unresolved_tokens` on WhatsApp: pointing that
rule at `template_body` would flag Meta's own placeholder syntax as an
unresolved personalisation token on every single template, which is exactly
the false-positive class [08-briefs.md](08-briefs.md) describes for the
199-row WhatsApp case. `not_verified` on `body` remains the honest answer
there.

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

`applies_to` also accepts `inputs`, naming which subject a rule is about. The
pack runs over two things now: a captured campaign, and a brief describing one.
Omitted means both; `inputs: [campaign]` means the rule has nothing to say about
a brief. Nine rules use it, and the reasoning is in [08-briefs.md](08-briefs.md).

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


### Selected metadata in ruleset v9

A matcher may declare `requires: {"field": "wa_template_id", "equals_path": "id"}`.
Extraction reads primary matchers first, then linked matchers. The latter may
contribute fields only when the previously extracted field is present and equals
the value at that path under the candidate response root. Thus a WhatsApp draft
is joined only to its selected template, even when metadata arrived before the
draft or several templates were previewed. An uncaptured selected template stays
unverified rather than borrowing another template's approval status or body.
