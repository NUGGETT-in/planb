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
- It **captures nothing until a human clicks start**. The observer scripts are
  registered on that click and unregistered on stop.
- **Capture state dies with the browser session.** Everything lives in
  `chrome.storage.session`.

## Four layers

Chrome MV3 isolates extension code from page code, so reaching a page's `fetch`
requires a relay. Each layer exists because the one next to it cannot do its job.

```
page world            isolated world        service worker        side panel
tap.js         ──→    bridge.js      ──→    background.js   ←──→  panel.js
patches fetch         postMessage to        buffers per tab       arms capture,
and XHR               chrome.runtime        keeps the badge       posts to server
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

### `background.js`, the buffer

The MV3 service worker. Buffers captures per tab in `chrome.storage.session`
under `cap_{tabId}`, and tap health under `meta_{tabId}`.

- One entry per URL, newest wins, so re-fetching the same draft replaces its
  entry instead of accumulating duplicates.
- Capped at 50 entries per tab.
- Sets a badge with the capture count so state is visible without opening the
  panel, and clears the badge when the panel clears a tab.

It registers no scripts of its own. All injection is driven by the panel, which
means by a human click.

### `panel.js`, the surface

The side panel. It arms and disarms capture, renders the verdict, and talks to
the server.

**Arming** registers both scripts as persistent content scripts via
`chrome.scripting.registerContentScripts`, so the observer survives page reloads,
and also injects them into the current tab immediately, so clicking through the
campaign's steps captures without needing a reload first.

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

The `could not verify` list renders below the findings, same as everywhere else
in the product.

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
check pipeline for push, SMS, and email drafts, plus the case where nothing
matches. If either side drifts, that test breaks before a user does.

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
   verdict renders in the panel with fix hints.
6. Every run is stored server-side, so **view the full run** opens `/runs/{id}`.
7. Fix, reload, re-run. Same capture, same verdict, every time.

Next: [06-operations.md](06-operations.md).
