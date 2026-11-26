# waffled

Renamed from planB on 10 September. The temporary website and extension identity
uses orange, coral and pink. Existing `PLANB_*` configuration, browser session
keys and saved history remain compatible. Start locally with `start-waffled.bat`;
the old launcher still works. See [current acceptance status](docs/v1-status.md).

**Next milestone: complete local acceptance, then invite the first pilot.** Hosting and final design are deferred. See [deployment and launch gates](documentation/10-launch.md).

**Current V1:** accounts, brief imports, private Google Sheets integration,
custom client checks, verdict history and a five-channel demo studio.
See [the standup demo](docs/standup-demo.md), [teammate setup and email troubleshooting](docs/team-local-setup.md),
and [the checklist](V1_CHECKLIST.md). Private configuration and accounts are not copied by Git.
For team review, use [the demo script, manual tests and launch gates](docs/demo-and-launch-guide.md).

**A read-only QA layer for lifecycle messaging.** Marketing teams send millions of
push, SMS, WhatsApp, email and in-app messages, and a surprising number of them
fail silently: an empty body, a paused template, a dead link, a 40% offer that
went out as 50%. waffled catches those before the send, and prices what already
went wrong after it.

**The product name is waffled.** Earlier documents use the spelling “waffled”.

---

## The one-minute version

There are two halves, and they share a store.

**Before the send.** A marketer builds a campaign in MoEngage. Our browser
extension sees the draft their own dashboard just loaded, sends it to the waffled
server, and 26 rules run against it in about 30ms. The panel says blocked,
advisory or clean, with each finding naming the dashboard step to fix it in.

**After the send.** We pull what a customer actually sent through MoEngage's
documented APIs, work out what the failures cost in rupees, and render the audit
report we charge ₹50,000 for. Every figure on it shows its own arithmetic.

**And the middle.** Upload the brief sheet — what the campaigns were *asked* to
be — and we also check the campaign against its own intent. That is the feature
that catches the wrong discount.

## The five hard lines

These are not preferences. Each one is enforced by a test, and changing one needs
Pavan's sign-off (see [CLAUDE.md](CLAUDE.md), which is the short version of this
list and wins over anything here).

| Line | What it means in practice |
|---|---|
| **Read-only, permanently** | Nothing in this codebase writes to a customer's platform. There is no code path that could. |
| **Human-authorised capture** | Automatic local capture starts on fresh installs and can be paused. Upload/check remains a per-run click. No scraping, automated navigation or dashboard polling. |
| **Deterministic** | The same capture checked twice returns an identical verdict. No LLM sits in the verdict path. |
| **Never silently pass** | A check that cannot run says `could_not_verify` with a reason. A finding a marketer marks intentional greys out and sinks — it never disappears. |
| **Raw before parse** | Every input is archived byte-for-byte before anything reads it, so a parser bug is always recoverable. |

## How the pieces fit

```
        capture                    the deterministic core              what you see
  ┌────────────────────┐      ┌───────────────────────────┐     ┌────────────────────┐
  │ browser extension  │      │ har_parser.py             │     │ the panel          │
  │ HAR hand-over      │ ───▶ │ extraction.py  (rulesets) │ ──▶ │ /runs/{id}         │
  │ documented APIs    │      │ check_engine.py (rulepack)│     │ /history           │
  │ brief sheets       │      │ brief.py, deeplinks.py    │     │ /audit-report      │
  └────────────────────┘      └───────────────────────────┘     └────────────────────┘
                                          │
                              store.py (postgres, via supabase)
```

The two middle stages are driven by **data files, not code**:

- `rulesets/moengage.json` says *what to read* from a vendor (currently the
  MoEngage ruleset is at version 13, covering five channels and three push editor
  generations). Adding a field is a JSON edit.
- `rulepacks/pack_v1.yaml` says *what to check*.
  It is at rulepack version 10, 50 rules; adding a check built from an existing
  logic type is a YAML edit.

Only a genuinely new *kind* of check touches Python. That is why the same engine
handled push, WhatsApp, SMS, email and in-app as each real capture arrived.

## Run it

Use a configured hosted Supabase project in Mumbai, or a local Supabase stack.
Docker is needed only for the local stack. The V1 launcher uses the connection
already configured in `.env`.

```powershell
npx supabase start                     # local stack only; omit for hosted Supabase
# copy .env.example to .env, fill in the four values supabase start printed

python -m venv .venv-win
.venv-win\Scripts\python.exe -m pip install -r requirements.txt
.venv-win\Scripts\python.exe -m playwright install chromium   # once, for the audit report's pdf export
.venv-win\Scripts\python.exe -m uvicorn app.server:app --port 8321
```

Or double-click `start-waffled.bat` after `.env` is set up. Then open
<http://127.0.0.1:8321> and sign in - the first account creates its
organisation, everyone invited after that joins it.

The extension loads unpacked: `chrome://extensions` → Developer mode → **Load
unpacked** → pick the `extension/` folder. Full walkthrough in
[docs/extension-howto.md](docs/extension-howto.md).

Tests: `.venv-win\Scripts\python.exe -m pytest -q` (347 collected cases, including
24 V1 acceptance tests). Database tests use the configured Supabase project;
MoEngage and Google Drive calls use fixtures/mocks. With no database configured,
database-dependent cases skip explicitly. Isolation is checked against real row
level security.

## Working on it

Branch, test, PR, merge. The one-page version is in
[CONTRIBUTING.md](CONTRIBUTING.md); the short form:

```bash
git checkout -b your-feature
# work, and add tests for what you changed
.venv-win/Scripts/python.exe -m pytest -q
git push -u origin your-feature      # then open a PR on GitHub
```

Changes reach `main` by PR with CI green. GitHub cannot enforce that for us yet
(branch protection needs a paid plan on a private repo), so for now it is an
agreement between the three of us rather than a locked door — which makes it
worth honouring rather than less.

Two habits that keep this codebase honest, both worth knowing before your first
change:

- **Rulesets grow only from verified captures.** Every matcher was written from a
  real dashboard capture. If we have not seen a screen, extraction returns an
  honest "nothing matched" rather than a guess.
- **The docs are tested.** `tests/test_docs.py` fails if the documentation quotes
  a version, rule count, route or test count that is no longer true. If you bump
  the rulepack, the docs change in the same commit.

## Where to read more

| Doc | For |
|---|---|
| [documentation/01-overview.md](documentation/01-overview.md) | The product, the problem, the vocabulary |
| [documentation/02-architecture.md](documentation/02-architecture.md) | System map, module reference, storage schema |
| [documentation/03-check-pipeline.md](documentation/03-check-pipeline.md) | Every rule, and how to add one |
| [documentation/04-audit-pipeline.md](documentation/04-audit-pipeline.md) | Collection, waste arithmetic, the deliverable |
| [documentation/05-extension.md](documentation/05-extension.md) | The extension's four layers |
| [documentation/06-operations.md](documentation/06-operations.md) | Running, testing, config, and the known gaps |
| [documentation/07-acknowledgements.md](documentation/07-acknowledgements.md) | The findings checklist |
| [documentation/08-briefs.md](documentation/08-briefs.md) | Briefs: parsing, matching, the three comparisons |

The onboarding pack one folder up (`../09-prd.md`, `../10-build-plan.md`) is the
source of truth for the product and wins over everything in this repo.

Extension v0.2.1 reuses website sign-in, captures automatically and opens only on MoEngage tabs. Download it from **connections**; see [extension setup](docs/extension-howto.md).

### Manage workspace checks

Open **custom checks** to inspect every built-in rule and its channel, severity,
conditions and definition. Admins can turn checks off, remove them from the active
catalog, or restore them as disabled. Describe a custom check in plain language,
review the assistant's interpretation, then **confirm and add rule**. Optional
manual details and **test draft rule** remain available. The assistant needs a
server-side model configuration; see [setup](documentation/06-operations.md#plain-language-rule-drafting).
These settings apply
to new campaign runs from the website and extension; previous verdicts are retained.
After pulling, run `python scripts/setup_supabase.py` before restarting the app.

See [workspace check controls](docs/workspace-checks.md) for the full walkthrough.
