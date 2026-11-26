# CLAUDE.md: audit-machine local rules

This is the phase-1 codebase of the pivoted company (read-only QA and observability for lifecycle messaging). The source of truth is the onboarding pack one folder up (`../`); `09-prd.md` and `10-build-plan.md` win over everything, including this file.

How the team works day to day (green and red zones, the shared database, what to do before a pull request) is in `AGENTS.md`. Read it too.

## V1 extension update, 9 September 2026

Pavan explicitly requested (and on the day of the V1 review confirmed as the rule) automatic capture, no extension login after
website sign-in, and a MoEngage-only panel. This supersedes the older capture-off
default below: fresh installs capture automatically, an existing pause remains
respected, and users can pause immediately. Website session reuse is implemented
through the named planB cookies in the extension worker. Upload/check remains a
per-run click. Other read-only limits remain.

**Automatic checks, 26 November 2026** (pavan, canon v3.3): the per-run click may
be replaced by the marketer's standing yes. The panel asks once ("check campaigns
automatically?"); until they answer yes nothing is sent, and they can turn it off
in the panel at any time. With it on, the worker checks a captured draft once its
responses settle and shows the answer as one line on the badge. What is sent is
exactly what the run button sends.

**How the answer reads, 26 November 2026** (pavan: "the reading is off"): every
check is shown as one of four kinds, never as a raw rule id. Problems, passed,
didn't apply (nothing to check, like no links) and couldn't check (should have
run and did not). `app/presentation.py` sorts them; `planbHeadline` in
`extension/shared.js` is the one place the headline is worded, for the badge and
the panel alike. "Good to go" needs the campaign read, nothing open and nothing
in couldn't check. A new rule needs a plain name in `presentation.RULES`
(`test_every_rule_in_the_pack_has_plain_words` enforces it).

**Retired the same day: the optional dashboard reload is gone, not just off by
default** (misha, 9 sep 2026). It called `chrome.tabs.reload()` on click, which
surfaces chrome's own native "leave site, changes may not be saved" dialog on any
campaign screen with unsaved input - jarring on every check, and not something an
extension can dismiss on the marketer's behalf without risking silent loss of a
real draft, which the read-only rule forbids. Getting the checks to read the
latest edit is a ctrl+r the marketer does themselves, same as before this
extension existed.

## Hard lines, from the pack

- **Read-only, permanently.** Nothing in this codebase creates, edits, pauses or sends anything in a customer system. If a change would write to a customer platform, it is out of scope.
- **No headless scraping, no automated navigation, no background polling of dashboards.** Campaign capture is human-authorised only. Installing the extension on a MoEngage account is the authorising act: since V1, capture is on from install (pavan, 9 sep 2026, superseding the 19 aug "off until a human turns it on" default), it can be paused from the panel at any time and a pause is kept, and it only ever observes responses that person's own dashboard already fetched. **Sending anything to the server needs the marketer's consent**: a per-run click, or their explicit standing yes to automatic checks (26 nov 2026), which is off until they say yes - guarded by `test_a_capture_only_leaves_the_browser_with_consent`. Convenience may reduce the number of clicks; it may never remove the consent.
  - **Retired: the extension no longer reloads the page at all** (misha, 9 sep 2026 — see the V1 extension update note above). The 26 aug 2026 exception below is kept for history but no longer applies.
    - ~~The one movement allowed on a customer's screen is reloading the page they are already on~~ (pavan, 26 aug 2026), and only on its own standing opt-in, separate from capture and off until turned on. It is a reload, never a navigation: it may not change the url, open a tab, follow a link, or move a marketer between steps. Its purpose is to make the dashboard re-fetch its own draft, which is the only refresh a read-only observer can have. It happens on a click the human was already making, never on the extension's own initiative — the service worker holds no ability to reload a tab at all — and when it does not produce a fresh capture the surface says so rather than checking the older one quietly.
  - **A second, narrower exception: a self-contained on-page badge is permitted** (pavan, 27 aug 2026). It may render its own isolated presence on the page — a shadow-DOM-rooted icon, and, on a capture, a "campaign detected" pill — but it may never read the host page (no `innerText`, no reading page-owned elements, no cookies or storage), never issue a request, and never navigate. "Campaign detected" is never a new read of the page: it rides the same signal that already drives the toolbar badge count — a draft or template response the tap matched — so the trust story ("we only observe responses your dashboard already fetched") stays true with the badge on screen too. This narrows, not replaces, "no injected UI, no reading rendered content" in `documentation/05-extension.md`: the badge is UI, but nothing it shows is built on reading anything new. Since 26 nov 2026 it may also show one line sent by the worker: the one-time automatic-check question, "checking", or the verdict line the server returned for captured drafts. Still never a read of the page.
    - **The badge's visibility is separate from arming, and is not itself capture** (pavan, 27 aug 2026, revised). It renders on every moengage tab regardless of whether that tab's observer is armed - dim when it is not, full colour when it is - because being *seen* is not the thing the consent rule governs; *watching* is. Nothing about making the icon always-present loosens "campaign capture is human-authorised only" above: the badge cannot arm capture, cannot itself observe anything, and a click on it only ever opens the panel, where the actual start-capture and automatic-capture controls still default to off and still need a human. An always-visible icon that looked the same whether or not it was watching would be a small dishonesty this product does not allow, so the two colours are the whole of what changed - not what it is permitted to do.
- **Determinism.** The same capture checked twice returns an identical verdict. During evaluation, LLM calls are allowed in exactly two future rules (segment intent, copy quality), marked advisory. Everything else is fixed rules. A stored verdict is never edited afterwards: a marketer marking a finding intentional is a layer applied when the run is read, never a write into what the engine returned.
  - **Rule authoring exception** (pavan, 29 sep 2026): the user requested a text box and an LLM that interprets a requested check and shows it before adding it. An LLM may draft one bounded declarative custom rule from that description. Validate its output and require explicit confirmation before saving. Never execute generated code or use the model to decide campaign verdicts. Only the description goes to the model; captures, sheets and credentials do not.
- **Never silently pass.** A check that cannot run reports `could_not_verify` with a reason, visible in the verdict. Nor may a finding ever be hidden: one marked intentional sinks to the bottom of the list and greys out, and stays on screen. No surface gets a control that removes a finding from view.
- **The product name is waffled** (user, 10 sep 2026), replacing planB. Use the supplied orange, coral and pink palette for the temporary identity. Existing PLANB_* environment keys, cookie/storage names and saved records remain compatible; customer-facing text uses waffled.
- **Checks are content, not code.** Rules live in `rulepacks/*.yaml`; extraction lives in `rulesets/*.json`. Adding a check or a vendor field should not require touching engine code.

## Conventions

- Python 3.12, one language. FastAPI for the surface. pytest for everything.
- Lowercase for user-facing strings. No exclamation marks, no em dashes in copy.
- Every rupee figure shown to a customer is computed from a formula visible in the rule definition, never hardcoded.
- Raw uploads are kept as received (the raw-before-parse rule from the plan applies from day one).

## Build loop

1. `pytest -q` green before any commit.
2. Commit specific files, lowercase messages.
3. No secrets in git. `.har` files are customer data: gitignored, never committed, even samples from our own accounts.
