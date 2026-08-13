# CLAUDE.md: audit-machine local rules

This is the phase-1 codebase of the pivoted company (read-only QA and observability for lifecycle messaging). The source of truth is the onboarding pack one folder up (`../`); `09-prd.md` and `10-build-plan.md` win over everything, including this file.

## Hard lines, from the pack

- **Read-only, permanently.** Nothing in this codebase creates, edits, pauses or sends anything in a customer system. If a change would write to a customer platform, it is out of scope.
- **No headless scraping, no automated navigation, no background polling of dashboards.** Campaign capture is human-initiated only: a person hands us a HAR file, or (later, phase 2) clicks a check button in an extension.
- **Determinism.** The same capture checked twice returns an identical verdict. LLM calls are allowed in exactly two future rules (segment intent, copy quality), marked advisory. Everything else is fixed rules.
- **Never silently pass.** A check that cannot run reports `could_not_verify` with a reason, visible in the verdict.
- **The company has no real name.** Internal working label: "plan B" (pavan, 14 aug 2026) — fine in conversation, commit messages and internal docs, never in anything customer-facing (the audit report, the upload page, emails). Do not put the old brand name anywhere. Folder and package names stay descriptive.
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
