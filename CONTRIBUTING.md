# Working on waffled

Three of us share this repo. The workflow below exists so review happens *before*
a change is on `main`, not after — nothing more ceremonious than that.

## The loop

```bash
git checkout main && git pull                 # start from what everyone else has
git checkout -b briefs-paste-box              # a branch per change

# ... work, and write tests for what you changed ...

.venv-win/Scripts/python.exe -m pytest -q     # green before you push
git push -u origin briefs-paste-box
```

Then open a pull request on GitHub. CI runs the suite on every push and every PR.
When it is green and someone has looked at it, merge it — you may merge your own
PR, and you should delete the branch afterwards.

`main` takes changes by PR with CI green. That applies to all of us, including
Claude.

**A note on enforcement.** GitHub will not protect `main` on a private repo
without a paid plan, so nothing physically stops a direct push today. Until that
changes this is an agreement, not a gate: push to a branch, open the PR, let CI
run. If we would rather have the door locked than the habit trusted, GitHub Team
is about $4 per person per month and turns on branch protection, required checks
and required reviews.

**Branch names**: whatever describes the change — `inapp-widget-text`,
`fix-stale-buffer`. Short and lowercase.

## What a good change carries

**Tests for the thing you changed.** Not coverage for its own sake: the suite is
also how we state what the product promises. `documentation/06-operations.md`
lists the tests that pin product promises rather than code behaviour — if you
touch anything those cover, expect to argue for the change in the PR.

**Docs updated in the same commit.** `tests/test_docs.py` fails the build if the
documentation quotes a version, rule count, route or test count that is no longer
true. This is deliberate: it means the docs cannot quietly rot.

**A commit message that says why.** The what is in the diff. The why is not, and
in six months it is the only part anyone needs.

## Things that need Pavan's sign-off

The five hard lines in [CLAUDE.md](CLAUDE.md) are the product, not preferences. A
change that touches one of them — read-only, human-authorised capture,
determinism, never silently pass, raw before parse — needs his explicit yes
before it merges, and the PR should quote the line it changes.

Two examples of how that has gone in practice: the standing opt-in for automatic
capture was approved in the group and the wording in `CLAUDE.md` was amended in
the same PR; the findings checklist tightened two lines rather than loosening
them, and said so in the commit.

## Rules and rulesets are data

Most changes to *what waffled checks* are not code changes.

- **Reading a new field from a vendor** → edit `rulesets/{vendor}.json`, bump its
  version, and note what real capture proved it in the ruleset's own `note`.
- **A new check built from an existing logic type** → add a rule to
  `rulepacks/pack_v1.yaml`, bump the pack version.
- **A genuinely new kind of check** → that is engine code, and wants a test that
  shows what it does when its input is missing.

Rulesets grow only from verified captures. If nobody has captured the screen, we
do not guess at its shape; extraction reports "nothing matched" and that is the
honest answer.

## Running it

See the [README](README.md). One command to install, one to run, one to test.
If a test suite takes longer than fifteen seconds, something is reaching the
network that should not be.

## When something breaks in the field

The most valuable thing you can produce is the capture that reproduces it. Every
extraction bug so far — the rich-push editor, the SMS body path, the in-app
endpoint — was fixed the same day because someone handed over a HAR. Save it,
keep it out of git (it is customer data and `.gitignore` covers it), and say what
screen it came from.
