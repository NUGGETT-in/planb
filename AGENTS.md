# AGENTS.md

For Cursor, Codex, Claude and any other AI coding tool working in this repo.

`CLAUDE.md` is the rulebook. Read it in full before changing anything. It applies to every tool, not only Claude. This file adds how the team works day to day, and does not repeat it, so the two never drift apart.

## green and red zones

Every change is a pull request with exactly one of two labels.

Pavan approves every merge. Prasad and Misha advise: they are tagged on red changes and can comment or ask for an undo, but nothing waits for them.

- **green**: how waffled looks, reads and flows. templates, styles, copy, error and empty states, new pages that show data the app already has, the order of steps in a flow, docs. ships when pavan approves the look, `pytest -q` passes, and an AI code review finds nothing serious.
- **red**: anything a mistake would turn into a customer problem. the database and migrations, extension capture and permissions, sign-in and who can see what, the moengage and google connections, the check engine and how verdicts are decided, security, keys, hosting, CI. before pavan approves, the pull request must carry a plain-language note: what could break, who would notice, and how to undo it. a deeper AI review, a local run, and @prasad-debugs or @mishanuggett tagged for visibility.

If a change is unclear, it is red. `.github/red-zone.txt` lists the red files, and the `zone check` workflow fails a green pull request that touches one.

## the shared database

Each laptop's `.env` points at the shared hosted supabase project, which also holds real data.

- never run `scripts/setup_supabase.py`, the database test suite, or a migration against it as a side effect. a database change goes into a red pull request, and is applied once, deliberately, after pavan approves it and after checking that supabase's daily backup exists.
- name test accounts so they are easy to find and delete, for example `pavan+test-01@...`.

## before opening a pull request

1. `SUPABASE_URL=http://127.0.0.1:9 SUPABASE_ANON_KEY=dummy-anon-key-not-real SUPABASE_SERVICE_ROLE_KEY=dummy-service-key-not-real DATABASE_URL= pytest -q`. a plain `pytest -q` is not safe: the test setup loads `.env`, which points at the shared database, so the database tests run there and create (and usually delete) real accounts. a dead address and dummy keys skip them while the sign-in tests still have something to mock; check the summary says "skipped". CI runs them (found 26 nov 2026, when two test accounts were left behind).
2. run an AI code review on the diff and fix what it finds.
3. fill in the pull request template, with before and after screenshots for anything visible.
4. add the `green` or `red` label. never push to main directly.

## running it on a mac

Double-click `start-waffled.command`, or run `./start-waffled.command`. it opens http://127.0.0.1:8321.
