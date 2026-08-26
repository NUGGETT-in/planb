# CLAUDE.md: audit-machine local rules

This is the phase-1 codebase of the pivoted company (read-only QA and observability for lifecycle messaging). The source of truth is the onboarding pack one folder up (`../`); `09-prd.md` and `10-build-plan.md` win over everything, including this file.

## Hard lines, from the pack

- **Read-only, permanently.** Nothing in this codebase creates, edits, pauses or sends anything in a customer system. If a change would write to a customer platform, it is out of scope.
- **No headless scraping, no automated navigation, no background polling of dashboards.** Campaign capture is human-authorised only: a person hands us a HAR file, or arms the extension's observer. Arming may be a one-off click or a standing opt-in that survives restarts (pavan, 19 aug 2026), but it is off until a human turns it on, it is revocable from the same control, and it only ever observes responses that person's own dashboard already fetched. Sending anything to the server stays a per-run click. Convenience may reduce the number of clicks; it may never remove the consent.
  - **The one movement allowed on a customer's screen is reloading the page they are already on** (pavan, 26 aug 2026), and only on its own standing opt-in, separate from capture and off until turned on. It is a reload, never a navigation: it may not change the url, open a tab, follow a link, or move a marketer between steps. Its purpose is to make the dashboard re-fetch its own draft, which is the only refresh a read-only observer can have. It happens on a click the human was already making, never on the extension's own initiative — the service worker holds no ability to reload a tab at all — and when it does not produce a fresh capture the surface says so rather than checking the older one quietly.
- **Determinism.** The same capture checked twice returns an identical verdict. LLM calls are allowed in exactly two future rules (segment intent, copy quality), marked advisory. Everything else is fixed rules. A stored verdict is never edited afterwards: a marketer marking a finding intentional is a layer applied when the run is read, never a write into what the engine returned.
- **Never silently pass.** A check that cannot run reports `could_not_verify` with a reason, visible in the verdict. Nor may a finding ever be hidden: one marked intentional sinks to the bottom of the list and greys out, and stays on screen. No surface gets a control that removes a finding from view.
- **The product name is plan B** (pavan, 14 aug 2026): a deliberate working name used everywhere, including the product surface and the audit report, until a final name is chosen. The rename is a template and parameter change only. Never use the old brand name anywhere.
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
