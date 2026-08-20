# 5. The browser extension

The extension is the phase-2 front door for pre-send checks. It replaces the
manual HAR export with a click, without changing anything behind it: the server
cannot tell an extension capture from a browser export.

Task-shaped install and demo instructions live in
[`../docs/extension-howto.md`](../docs/extension-howto.md). This document explains
how it is built and why.

## The constraint it has to satisfy

The hard lines from [01-overview.md](01-overview.md) apply in full, and a browser
extension is exactly the kind of software that usually breaks them. So the
design is defensive:

- It **never issues a request**. It observes responses the dashboard already
  fetched for its own reasons.
- It **never modifies a request or response**. The page receives exactly what it
  would have received.
- It **never touches the DOM**. No injected UI, no reading rendered content.
- It **captures nothing until a human says so**. The observer scripts are
  registered on that instruction and unregistered when it is withdrawn. There
  are two ways to give it, and both start with a person: *start capture* arms
  the current browser session, and the *capture campaign screens automatically*
  toggle arms until it is switched off. The toggle is off on a fresh install.
- **Nothing leaves the browser on its own.** Running the checks is a click in
  every mode. Automatic capture fills a local buffer; it never posts one.
- **Captured data dies with the browser session.** Everything lives in
  `chrome.storage.session`, whichever way capture was armed.

## Four layers, and a file they share

Chrome MV3 isolates extension code from page code, so reaching a page's `fetch`
requires a relay. Each layer exists because the one next to it cannot do its job.
`shared.js` is not a layer: it is the definitions two of them have to agree on,
loaded by both so there is only one copy.

```
page world            isolated world        service worker        side panel
tap.js         ──→    bridge.js      ──→    background.js   ←──→  panel.js
patches fetch         postMessage to        buffers per tab       arms capture,
and XHR               chrome.runtime        keeps the badge       posts to server
                                                  ↑                    ↑
                                                  └──── shared.js ─────┘
                                             script definitions, the consent
                                             default, the one-campaign rule
```

### `tap.js`, the observer

Runs in the page's **MAIN world** at `document_start`, which is the only timing
that works: the campaign draft JSON loads while the page is still booting, so a
later injection misses it entirely.

It wraps `window.fetch` and `XMLHttpRequest.prototype.open`. For each response it
checks the URL against a filter mirroring the MoEngage ruleset
(`/draft/campaigns/get/` and `/template_meta/`), and if it matches, clones and
reads the body.

Details that matter:

- `resp.clone()` is used so the page's own consumer still gets an unread stream.
- For XHR, `responseType: "json"` forbids reading `responseText`, so the tap
  re-serialises `this.response` instead.
- Relative URLs are made absolute against `location.href`, because the server
  filters by host and a relative URL would never match.
- Bodies of 2,000,000 characters or more are skipped.
- A guard flag prevents double-patching if the script loads twice.
- **Every handler is wrapped in try/catch** with the comment "observation must
  never break the page". A bug in the tap must not break someone's dashboard.

It also posts a `seen` ping for any API-shaped URL, which is what lets the panel
say "observer active, saw 14 dashboard calls, captured 2". That distinction
matters when debugging: seeing calls but capturing none means the user is on the
wrong screen, not that the extension is broken, and the panel says exactly that.

### `bridge.js`, the relay

The page world cannot reach `chrome.runtime`. This script runs in the isolated
world, listens for `window.postMessage` events tagged `source: "planb-tap"`, and
forwards them. It validates `event.source === window` and the tag before
forwarding anything.

### `shared.js`, the definitions both sides need

The panel and the service worker both arm capture and both reason about the
buffer, so the rules live in one file loaded by each (`importScripts` in the
worker, a script tag in the panel). It holds the content-script definitions,
`PLANB_AUTOCAPTURE_DEFAULT` (the consent default, `false`), and `planbAbsorb`,
the buffer rule described under the next heading. A test asserts neither side
keeps a private copy.

### `background.js`, the buffer

The MV3 service worker. Buffers captures per tab in `chrome.storage.session`
under `cap_{tabId}`, and tap health under `meta_{tabId}`.

- One entry per URL, newest wins, so re-fetching the same draft replaces its
  entry instead of accumulating duplicates.
- **One campaign at a time.** When a draft arrives for a campaign other than the
  one already buffered, the buffer starts again. See below.
- Capped at 50 entries per tab.
- Sets a badge with the capture count so state is visible without opening the
  panel, and clears the badge when the panel clears a tab.

The one thing it does unasked is re-register the observer when the browser
starts, and only when the user has already switched automatic capture on. That
reconciliation is **additive only**: it can arm what the user asked to have
armed, and it never unregisters anything, so a hand-armed session is never
disturbed by it. A test pins that `background.js` contains no unregister call at
all.

#### One campaign at a time, and why

This rule exists because of automatic capture, and it is the reason the feature
is safe rather than merely convenient.

Capture used to be clicked on per campaign, so a tab's buffer held one draft.
Left armed, a marketer who reviews campaign A and then opens campaign B leaves
**both** drafts in the buffer. Extraction takes the first value it finds for a
field, and the first entry is the older campaign, so the verdict would describe
the campaign they already left. Nothing on screen would say so. That is a
silent wrong answer, which the product forbids more strictly than a missing one.

`planbAbsorb` prevents it. The draft URL names its campaign
(`/draft/campaigns/get/{id}`, matched by `PLANB_CAMPAIGN_ID`); template metadata
does not, because it is keyed by template. When a draft arrives whose campaign
id differs from the one already buffered, the buffer is emptied first, which
also discards the previous campaign's template metadata. Without that, a paused
template from campaign A could decide `wa_template_active` for campaign B.

Re-fetching the *same* campaign, which the dashboard does as a marketer clicks
between steps, evicts nothing: it replaces that URL's entry so the check sees
the latest edit.

[`test_autocapture.py`](../tests/test_autocapture.py) pins all of this, and it
first asserts the bug itself, so the test would fail if the rule were quietly
removed. The verdict line in the panel also names the campaign it checked, which
is the last line of defence if a buffer is ever stale for a reason the rule does
not cover.

### `panel.js`, the surface

The side panel. It arms and disarms capture, renders the verdict, and talks to
the server.

**Arming** registers both scripts as content scripts via
`chrome.scripting.registerContentScripts`, so the observer survives page reloads,
and also injects them into the already-open tab immediately, so clicking through
the campaign's steps captures without needing a reload first.

The two modes differ in exactly one registration flag and in which tabs get the
immediate injection:

| | *start capture* | *capture campaign screens automatically* |
|---|---|---|
| `persistAcrossSessions` | `false` | `true` |
| Injected into | the active tab | every open MoEngage tab |
| Survives a browser restart | no | yes |
| Turned off by | the same button | the same toggle |

Nothing else changes. Both modes register the same two scripts against the same
`*://*.moengage.com/*` match, and both capture only what the URL filter already
allowed, so automatic capture observes no more than a hand-armed session does.
It just does not need arming again tomorrow.

While the toggle is on, the *start capture* button is disabled and says so on
hover. One control owns the observer at a time, so there is never a button that
silently fights the checkbox.

**Why there is no "campaign screen" URL pattern.** The obvious implementation of
"capture when they open a campaign" is to match the dashboard's create and edit
URLs. This does not do that, deliberately: no real capture of those page URLs
has been verified, and inventing patterns would mean guessing which screens a
customer's dashboard uses. It is unnecessary anyway. The tap's filter already
admits only the draft and template responses, and those fire precisely when
somebody opens a campaign. Scoping by the response that was verified beats
scoping by a page URL that was not.

**Running the check** packages the buffered captures into a synthetic HAR and
POSTs it as multipart form data to `/api/check`, with `vendor=moengage` and
optionally `network=1` for live link testing.

**Rendering** maps the four verdicts to human labels, then lists findings with
severity chips, advisory marking, and a `fix in: ...` hint. That hint comes from
the `WHERE` table, which regex-matches the finding's evidence field to a
dashboard step:

| Field pattern | Hint |
|---|---|
| `template` | the whatsapp template picker (content step) |
| `subject`, `title`, `body`, `message`, `content` | the content step |
| `segment`, `audience`, `filters` | step 1, the audience selection |
| `bypass`, `dnd`, `frequency`, `ignore_fc`, `opt_in` | delivery controls on the last step |
| `link`, `url` | the links inside your content |

It is a heuristic and additive by design: no match means no hint, never a wrong
one.

Findings render as a **checklist**. Ticked means still to fix; unticking one
records it as deliberate, which sinks it to the bottom and greys it out without
removing it, and posts to the server's `/api/acknowledge`. The judgement belongs
to the campaign, so the next check of it starts where this one left off. If the
post fails the checkbox goes back to where it was rather than showing a state
that was never saved. The rules and the reasoning are in
[07-acknowledgements.md](07-acknowledgements.md).

The `could not verify` list renders below the findings, same as everywhere else
in the product.

**The campaign review list** renders above the findings, from the `summary` array
`/api/check` returns. The panel does not build it: the server computes it once in
[`summary.py`](../app/summary.py) and both surfaces render the same rows, so the
panel and the result page cannot disagree about what was captured. Rows carrying
`warn` are highlighted, which is how a bypassed frequency cap or a non-`ACTIVE`
template status is visible in the panel even before the findings are read.
Clearing the panel empties it along with everything else.

## The synthetic HAR

`toHar(list)` in [`panel.js`](../extension/panel.js) wraps captures in the
minimum valid HAR structure:

```javascript
{
  log: {
    version: "1.2",
    creator: { name: "plan B extension", version: "0.1.0" },
    entries: [{
      request:  { method: "GET", url: e.url, headers: [] },
      response: { status: 200, headers: [],
                  content: { mimeType: "application/json", text: e.body, size: e.body.length } }
    }]
  }
}
```

This is the contract between the extension and the server, and it is pinned from
the Python side. [`test_extension_contract.py`](../tests/test_extension_contract.py)
rebuilds this exact structure and runs it through the real parse, extract, and
check pipeline for classic push, rich-push (the merlin-era editor, whose content
comes from the `moeBackup` paths), SMS, and email drafts, plus the case where
nothing matches. If either side drifts, that test breaks before a user does.

Extension runs are also visible as such: the filename is
`extension-capture.har`, and [`result.html`](../templates/result.html) adds
"captured via the extension" to the run's subtitle.

## Server-side support

Two things in [`server.py`](../app/server.py) exist only for the extension.

CORS is scoped to the extension scheme only:

```python
app.add_middleware(CORSMiddleware, allow_origin_regex=r"chrome-extension://.*",
                   allow_methods=["POST"], allow_headers=["*"],
                   allow_private_network=True)
```

Regular websites still cannot call the API cross-origin. `allow_private_network`
answers Chrome's private-network-access preflight; without it, an extension page
calling localhost fails with an unhelpful "Failed to fetch".

The server URL is configurable in the panel (default `http://localhost:8321`) and
persisted in `chrome.storage.local`, so the same build points at a hosted plan B
later with no code change.

## Permissions

[`manifest.json`](../extension/manifest.json) requests the minimum:

| Permission | Why |
|---|---|
| `scripting` | Register and unregister the tap on the user's click |
| `storage` | Session buffer for captures, local storage for the server URL |
| `sidePanel` | The panel is the entire UI |
| Host: `*://*.moengage.com/*` | The only site the tap ever runs on |
| Host: `localhost`, `127.0.0.1` | Posting to the local plan B server |

No `tabs` permission for content access, no `webRequest`, no broad host access.
Minimum Chrome version 123, which is what `registerContentScripts` with
`world: "MAIN"` requires.

## The flow, end to end

1. Open a campaign draft in the MoEngage dashboard.
2. Click the plan B icon. The side panel opens.
3. Click **start capture**. Both scripts register and inject.
4. Reload, or click through the campaign's steps. The panel counts calls seen
   and responses captured.
5. Click **run the checks**. The captures become a HAR, get posted, and the
   verdict renders in the panel, naming the campaign it checked, with fix hints.
6. Every run is stored server-side, so **view the full run** opens `/runs/{id}`.
7. Fix, reload, re-run. Same capture, same verdict, every time.

With automatic capture switched on, steps 3 and 4 disappear: opening a campaign
screen, or creating a new campaign, captures it. The marketer opens the panel
and clicks **run the checks**. Moving on to the next campaign needs nothing at
all, because the buffer follows whichever campaign is on screen.

Next: [06-operations.md](06-operations.md).
