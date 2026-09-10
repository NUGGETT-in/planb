# 7. Acknowledgements

The findings checklist: how a marketer says "yes, that one is deliberate", and
why that never becomes a way to make a problem disappear.

## The problem

Some findings are not mistakes. The 200-character SMS is a deliberate choice for
this campaign. The promotional word on the transactional route is the brand's own
name. The link that lands on the homepage is where the campaign is actually meant
to send people.

Before this, waffled had no answer to that. Every re-check of the campaign argued
the same point again, and a marketer with three deliberate findings learned to
skim the list, which is exactly how the fourth finding — a real one — gets
missed. A checklist is worth having because it keeps the list short enough to
read.

## The shape

Every finding renders as a checkbox, ticked, meaning still to fix. Unticking one
records the judgement. The finding then:

- **stays on screen**, in full, with its message and evidence
- **moves to the bottom** of the list
- **greys out** and is labelled *marked intentional*

Ticking it back on restores it to its place. Both surfaces behave identically:
the run page at `/runs/{id}` and the extension's side panel, and both post to the
same `POST /api/acknowledge`.

## The two rules that constrain it

### The stored verdict is never edited

[`run_checks`](../app/check_engine.py) knows nothing about acknowledgements. What
it returns is what gets stored, and a run's verdict says what the rules found for
as long as the run exists. A judgement is a layer applied when a run is **read**,
never an edit underneath.

This is not fussiness. Determinism is one of the product's hard lines: the same
capture checked twice returns an identical verdict. If a marketer's opinion could
rewrite a stored verdict, the audit trail would say whatever the last person to
click thought, and "reproducible verdict" in the audit report would be a lie.

Pinned by
[`test_the_stored_verdict_is_never_edited_by_a_judgement`](../tests/test_acknowledge.py),
which acknowledges every finding on a run and then asserts the stored row is
byte-for-byte what the engine produced, `acknowledged` key included nowhere.

### Nothing disappears

An acknowledged finding is still in the API payload, still in the HTML, still
counted in the list. Only its position and its styling change.

A checklist that removed things would be the never-silently-pass rule broken by a
new route. The whole product rests on a marketer being unable to end up with a
screen that looks clean when it is not, and a "dismiss" button would hand them
one. Sinking and dimming keeps the decision visible and reversible — including to
the next person who opens the campaign.

## Two verdicts, both shown

The page shows the stored verdict and, next to it, what is **outstanding**: the
same rollup arithmetic over only the findings that have not been marked.

```
blocked findings          <- what the rules found. never changes.
advisory only             <- what is left once 2 were marked intentional.
```

`outstanding` is computed by [`acknowledge.py`](../app/acknowledge.py) using
`roll_up` imported from [`check_engine.py`](../app/check_engine.py) — the same
function the engine itself uses, so the two answers cannot drift apart.

When every finding has been marked, the line reads *all N findings marked
intentional. nothing left outstanding, and every one of them is still listed
below.* That sentence is deliberate: it is the moment the product is most tempted
to say "clean", and it says where the findings went instead.

## What a judgement is attached to

A campaign, not a run. Re-checking after a fix makes a new run, and a marketer
should not have to re-state a decision they already made.

`campaign_key(vendor, fields, run_id)` resolves in this order:

| Key | When | Survives |
|---|---|---|
| `moengage:id:ffee…` | `campaign_id` was extracted | Renames, re-checks, new runs |
| `moengage:name:diwali-sale` | Only a name was extracted | Re-checks, not renames |
| `moengage:run:7c614dcc5aff` | Neither | Nothing: that run alone |

The last fallback is deliberately useless for persistence. A key that might
collide is worse than one that does not persist: two nameless captures sharing
judgements would mean one campaign's "deliberate" silencing another campaign's
real finding. `campaign_id` comes from the ruleset's `identity` block, described
in [03-check-pipeline.md](03-check-pipeline.md).

## The route

```
POST /api/acknowledge
  run_id=7c614dcc5aff  rule_id=sms_length  acknowledged=1
```

Returns `{ok, campaign_key, rule_id, acknowledged, outstanding, order}`. `order`
is the rule ids in their new display order, so a client can reorder without
re-fetching the run.

A `rule_id` that is not a finding on that run is refused with a 422 naming what
the run does have, rather than quietly storing a judgement about nothing.

Both clients revert the checkbox and show the error if the call fails. Neither
shows a state that was not saved.

## Storage

One table, `acknowledgement`, keyed `(campaign_key, rule_id)`, written with
`INSERT OR REPLACE` so ticking a box back on is the same operation as ticking it
off. It is the only table holding a human judgement rather than a machine result,
and it is deliberately separate from `check_run` for exactly that reason.

## The audit

[`check_run_findings`](../app/audit.py) folds blocked pre-send runs into the paid
audit. A finding the customer's own team marked intentional is **not** reported
back to them as a defect: this document is what they pay for, and selling them a
decision they already made is wrong.

It is not silently deleted either. A run with some findings marked still reports,
and says how many were set aside:

> the sms draft failed its pre-send check (7 checks run, 2 still outstanding).
> 1 further finding on this campaign was marked intentional by your team and is
> not counted here.

A run whose findings were **all** marked drops out of the audit entirely, because
there is nothing left on it that anybody considers a problem.

## What this is not

It is not a permission system. Anyone who can reach the server can tick any box,
same as every other route — see the access-control gap in
[06-operations.md](06-operations.md). It is a working note between people who
already share a campaign, not an approval workflow.

It also carries no reason text yet. "Why is this deliberate" is the obvious next
field, and the table has room for it.
