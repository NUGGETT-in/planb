# waffled documentation

Reference documentation for the waffled audit machine: what it is, how it is put
together, and how to work on it.

waffled is a read-only QA and observability tool for lifecycle messaging. It
checks marketing campaigns before they send, and audits what a company already
sent, without ever writing to a customer's system.

## Read in this order

| Doc | What it covers |
|---|---|
| [01-overview.md](01-overview.md) | The product, the problem it solves, the hard lines it never crosses, and the vocabulary used everywhere else |
| [02-architecture.md](02-architecture.md) | The system map, the two data planes, module-by-module reference, the storage schema, and the contracts that hold it together |
| [03-check-pipeline.md](03-check-pipeline.md) | The pre-send half: HAR parsing, extraction rulesets, the check engine, every rule, and how to add your own |
| [04-audit-pipeline.md](04-audit-pipeline.md) | The audit half: historical collection, enrichment, report ingestion, waste arithmetic, and the deliverable |
| [05-extension.md](05-extension.md) | The browser extension: its four layers, its shared definitions, its message flow, the pre-check refresh, and why it stays read-only by construction |
| [06-operations.md](06-operations.md) | Running, testing, configuring, and deploying it, plus the known gaps and doc drift |
| [07-acknowledgements.md](07-acknowledgements.md) | The findings checklist: marking a finding intentional without letting it disappear |
| [08-briefs.md](08-briefs.md) | Checking a campaign against the sheet that said what it was asked to be, and never guessing which row is which |
| [09-v1.md](09-v1.md) | Private Google Sheets, custom checks, immutable provenance, browser session fixes and the five-channel demo |

## Quickstart

```powershell
# install
python -m venv .venv-win
.venv-win\Scripts\python.exe -m pip install -r requirements.txt

# run (or just double-click start-waffled.bat)
.venv-win\Scripts\python.exe -m uvicorn app.server:app --port 8321

# test
.venv-win\Scripts\python.exe -m pytest -q
```

Then open `http://127.0.0.1:8321`, sign in, and install the browser extension
from `/connections`: open a saved campaign in MoEngage, capture starts
automatically, and the panel runs the checks. See
[06-operations.md](06-operations.md) for the full setup, environment
variables, and troubleshooting.

## How this relates to the other docs in the repo

- [`../CLAUDE.md`](../CLAUDE.md) holds the local build rules and the hard lines.
  It is the shortest statement of what this codebase may and may not do.
- [`../README.md`](../README.md) is the one-page orientation for someone who
  just cloned the repo.
- [`../docs/`](../docs/) holds two task-shaped how-to guides written for the
  people running the product, not the people building it:
  [extension-howto.md](../docs/extension-howto.md) (installing and demoing the
  extension) and [report-export-howto.md](../docs/report-export-howto.md)
  (creating a MoEngage report export so WhatsApp campaign names reach the
  audit). This folder explains the system; `docs/` explains the chores.
- The onboarding pack one folder up (`../../09-prd.md`,
  `../../10-build-plan.md`) is the source of truth and wins over everything
  here, including this folder.

- [10-launch.md](10-launch.md): invited pilot deployment, Google setup, acceptance and September launch gates.
- [11-check-catalog.md](11-check-catalog.md): every pre-send check a senior lifecycle lead would run, per channel, which are built, and what the rest are waiting on.

External tester preparation is in [`../docs/external-pilot-test-pack.md`](../docs/external-pilot-test-pack.md). The pack records the current release gates and is not a production approval; complete its checklist before inviting testers to use company data.
