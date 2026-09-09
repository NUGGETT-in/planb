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
- It **never touches the DOM** to read it. No querying page-owned elements, no
  reading rendered content. One narrow, dated exception permits *writing* an
  isolated presence of its own, visible whether or not anything is armed —
  see [`badge.js`](#badgejs-the-on-page-presence) below — but reading the page
  stays off the table entirely, and the badge cannot arm anything itself.
- It **captures nothing until a human says so**. The observer scripts are
  registered on that instruction and unregistered when it is withdrawn. There
  are two ways to give it, and both start with a person: *start capture* arms
  the current browser session, and the *capture campaign screens automatically*
  toggle arms until it is switched off. The toggle is off on a fresh install.
  The on-page badge is the one thing visible before either of these - see
  below - but visibility is not capture: the badge cannot arm anything itself.
- It **moves nothing on screen, ever.** There is no reload path anywhere in the
  extension. A marketer who wants the checks to read what they just typed
  reloads the campaign page themselves (ctrl+r) before clicking *run the
  checks*.
- **Nothing leaves the browser on its own.** Running the checks is a click in
  every mode. Automatic capture fills a local buffer; it never posts one.
- **Captured data dies with the browser session.** Everything lives in
  `chrome.storage.session`, whichever way capture was armed.

## Five layers, and a file they share

Chrome MV3 isolates extension code from page code, so reaching a page's `fetch`
requires a relay. Each layer exists because the one next to it cannot do its job.
`shared.js` is not a layer: it is the definitions the worker and the panel have
to agree on, loaded by both so there is only one copy.

`badge.js` sits apart from the other three deliberately. `tap.js` and
`bridge.js` are registered dynamically (`PLANB_SCRIPTS` in `shared.js`,
`chrome.scripting.registerContentScripts`) precisely so they exist only while
a human has armed them. `badge.js` is declared statically in `manifest.json`
instead, so it exists on every moengage tab regardless - see below for why
that split is still consent-safe.

```
page world            isolated world        service worker        side panel
tap.js         ──→    bridge.js      ──→    background.js   ←──→  panel.js
patches fetch         postMessage to        buffers per tab,     arm()/disarm(),
and XHR               chrome.runtime        keeps the toolbar    broadcastArmState()
                                             badge                     │
                                                  │                     │
                                                  │ chrome.tabs.sendMessage
                                                  │ (capture, armed/disarmed)
                                                  ▼                     │
                                             badge.js  ──open panel on click
                                        isolated world, statically declared,
                                        its own shadow-dom overlay - dim
                                        when unarmed, lit when watching,
                                        a pill when a capture lands

shared.js: loaded by background.js and panel.js - the tap/bridge pair,
the consent defaults, the one-campaign rule, the freshness test.
badge.js loads none of it; it only ever renders what a message tells it.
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

The tap does not navigate, and a test enforces it: it greps `tap.js` for every
way of moving a page — `location.assign`, `location.replace`, `location.reload`,
assigning `location.href`, `window.open`, `pushState`, `replaceState`,
`history.back` — and fails if any appears. The refresh's reload is Chrome's,
asked for by the panel on a click.

### `bridge.js`, the relay

The page world cannot reach `chrome.runtime`. This script runs in the isolated
world, listens for `window.postMessage` events tagged `source: "planb-tap"`, and
forwards them. It validates `event.source === window` and the tag before
forwarding anything.

### `shared.js`, the definitions both sides need

The panel and the service worker both arm capture and both reason about the
buffer, so the rules live in one file loaded by each (`importScripts` in the
worker, a script tag in the panel). It holds the content-script definitions,
the consent default (`PLANB_AUTOCAPTURE_DEFAULT`, `false`), `MOENGAGE_TAB` (the
host test) and `planbAbsorb` (the buffer rule described under the next
heading). A test asserts neither side keeps a private copy of any of them.

`planbAbsorb` is a pure function, which is what lets
[`test_autocapture.py`](../tests/test_autocapture.py) mirror it in Python and
then cross-check the mirror by running the real JavaScript under `node` over the
same inputs. Node is not a project dependency; that test skips when it is absent.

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

Every message it accepts is re-checked against `MOENGAGE_TAB` before it acts.
The observer is registered for MoEngage only, so this is belt and braces.

Each of those writes is a read, a change and a write back, and the messages
arrive independently: a `seen` ping and a capture can land while the other is
mid-flight, and the later one would write back a stale copy. They go through one
queue and take turns. The worker holds **no** ability to reload a tab — the test
harness throws if it tries — because a service worker that could reload on its
own initiative is precisely what the hard line forbids.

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

#### The refresh, and the trigger that did not work

**The problem.** The tap loads with the page, and the draft JSON the checks read
is fetched while the page boots. A marketer who opens a campaign, fills in three
steps and then runs the checks is checking the draft **as it was when the screen
opened** — not what they just typed. Reloading the page by hand solved this,
which meant the feature only worked for people who knew to do it.

**Why a reload, and not a refetch.** Asking the dashboard for the draft ourselves
would be one line. It is also the read-only line: the tap observes requests the
dashboard made for its own reasons and is never allowed to make one. Reloading
makes the dashboard fetch its own draft again. It is the only refresh available,
and that is a constraint worth keeping rather than working around.

**The first trigger was wrong, and this is why it is written down.** The original
build counted the pages of the wizard by watching the URL — `pushState`,
`popstate`, `hashchange` — and reloaded on the third. It shipped with that
assumption stated as unverified in this document, and a live page counter in the
panel so one real session would settle it. One session settled it: **MoEngage
does not change its URL between wizard steps.** The counter sat on page 1 however
far a marketer clicked, so the trigger could never fire. The counting machinery
was removed rather than left in place, because code that can never fire is a
promise the product cannot keep.

**The trigger is the check itself.** Clicking *run the checks* is the moment the
marketer says they are finished, and it needs no vendor knowledge at all: it
works on every channel, every editor generation, and on a dashboard whose URLs we
have never seen. It also costs nothing extra — that click was already being made.

**What happens on the click**, in [`panel.js`](../extension/panel.js):

1. Note when the newest draft response in the buffer arrived (`planbNewestDraft`).
2. Reload the tab.
3. Wait for a capture whose newest draft is newer than that. The wait is
   event-driven — the worker writing the capture wakes the panel — so nothing
   polls, and it is bounded by `PLANB_REFRESH_WAIT_MS`.
4. Run the check either way, and say which happened.

**Freshness is measured, never assumed.** Step 3 is the whole difference between
this and hoping. `planbNewestDraft` ignores template metadata, because that also
arrives on a reload and would make every reload look successful. It matches both
editor generations, because the in-app v4 editor puts the campaign id inside its
path where `PLANB_CAMPAIGN_ID` cannot see it — freshness could not have been
built on the campaign id.

**A refresh that did not land is never silent.** If the reload produces no new
draft — the tab is not a campaign screen, capture is off, the dashboard was too
slow — the check still runs on what is held, and the panel says so in amber above
the verdict, naming the reason. Quietly grading a stale draft and presenting it
as the campaign now is the exact failure this feature exists to prevent, and it
would be invisible. A test pins each of those three reasons.

**What is still not known.** Whether MoEngage saves the draft server-side when a
marketer moves between steps. If it does not, a reload loses unsaved work. Every
capture we hold shows the draft being fetched from the server by id, which is
consistent with it being saved, but consistent is not verified — so the switch
ships off, and the panel says to save first if something has just been typed.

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

The panel has no reload path of its own — no button, no switch, no
`chrome.tabs.reload` call anywhere in the extension. A campaign's own editor
sets its own unsaved-changes guard on the tab, so any reload the extension
forced would surface the browser's native "leave site" confirmation on top of
it, which is jarring on every click and, if ever auto-dismissed, risks
discarding a marketer's real unsaved edits — exactly the kind of silent
side-effect the read-only rule exists to prevent. Reloading a page stays
`ctrl+r`, on the marketer, same as it always was; the panel's status line says
so.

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

**An empty checklist says so.** A campaign with no findings used to render
nothing at all between the verdict and the could-not-verify list, and nothing at
all is exactly what a checklist that failed to draw looks like. That ambiguity
was reported as a bug in the rendering, and the rendering turned out to be fine:
the run had no findings. The line now always speaks - *nothing to tick: no rule
found a problem with this campaign*, or, when the verdict is `incomplete`,
*nothing to tick: not enough was captured to judge this campaign*. Those are
opposite answers and a test asserts they never read the same.

The `could not verify` list renders below the findings, same as everywhere else
in the product, with one grouping. All six `brief_*` checks report
could_not_verify for the same single reason when no sheet is attached, so the
panel repeated one sentence six times and pushed the rest of itself off a strip
320px wide. They are counted into one line - *6 brief checks: no brief is
attached to this campaign. the console lists them* - and printed in full to the
side panel's console.

Counted, not dropped. A check that could not run may get quieter; it may never
go silent, and a console nobody opens does not satisfy the never-silently-pass
rule. The number stays on screen, every non-brief reason is still named in full,
and the run page still lists all of them individually.

**The console.** Every check writes its whole answer to the side panel's console
- right-click the panel, *inspect* - as one collapsed group: the verdict, the
run id, the findings as a table, and every could-not-verify row with its reason.
The panel is a narrow strip where every line competes for room; the console has
room and costs none.

**The campaign review list** renders above the findings, from the `summary` array
`/api/check` returns. The panel does not build it: the server computes it once in
[`summary.py`](../app/summary.py) and both surfaces render the same rows, so the
panel and the result page cannot disagree about what was captured. Rows carrying
`warn` are highlighted, which is how a bypassed frequency cap or a non-`ACTIVE`
template status is visible in the panel even before the findings are read.
Clearing the panel empties it along with everything else.

### `badge.js`, the on-page presence

A floating icon, bottom-right of the moengage tab, rendered inside a closed
[shadow root](https://developer.mozilla.org/en-US/docs/Web/API/Web_components/Using_shadow_DOM)
so its markup and styles cannot collide with the dashboard's own, and the
dashboard's own script cannot reach into it either. It has three states: dim
(present, nothing armed), lit (armed, watching), and, on a capture, a
"campaign detected - click for insights" pill that collapses back after a few
seconds but stays clickable throughout. Clicking it, in any state, opens the
side panel - it never arms capture by itself.

**Why it exists, and why it is narrow.** [01-overview.md](01-overview.md) and
this document's opening section forbid injected UI outright. `CLAUDE.md`'s
27 aug 2026 entries carve out exactly one exception for it, and `badge.js` is
written to use no more of that exception than was granted: it may draw its own
overlay and say whether it is watching, and it may not read anything else.
There is no `document.querySelector` reaching past its own host element, no
`innerText`, no cookies, no storage - [`tests/test_badge.py`](../tests/test_badge.py)
greps the source for all of that and fails the build if any of it appears.

**Visible is not armed, and the badge is written to never blur the two.**
The first version of this tied the badge's existence to arming, the same way
`tap.js` and `bridge.js` are - present only while armed, gone the moment
capture stopped. Asked to make it behave like an always-on assistant icon
(Wisprflow, Grammarly), the honest way to do that turned out to be splitting
what changes: visibility never gates on consent, but *watching* still does,
exactly as strictly as before. So `badge.js` is declared statically in
`manifest.json`'s `content_scripts`, not in `PLANB_SCRIPTS` - it exists on
every moengage tab the moment the extension is installed, before anyone has
armed anything. What it is allowed to do in that state is nothing: it cannot
read the page, cannot request anything, and a click only ever opens the panel,
where the real start-capture and automatic-capture controls still default to
off and still need a human. Making the icon always-present did not touch that
rule at all. What it does have to do honestly is say, in colour, whether the
tab is being watched right now - an always-on icon that looked identical
whether or not it was watching would itself be the kind of small silent
untruth this product refuses everywhere else.

**How it knows the state.** Two paths, because a static content script has no
memory of what happened before it loaded. On load it asks once:
`chrome.runtime.sendMessage({ type: "planb_badge_state" })`, and
`background.js` answers from `isArmed()` - the real
`chrome.scripting.getRegisteredContentScripts()` check, not a stored flag - so
a tab that loads after automatic capture was already turned on lights up
immediately instead of sitting dim until something happens. After that it
just listens: `panel.js`'s `arm()`/`disarm()` calls `broadcastArmState()`,
which tells every open moengage tab live via `chrome.tabs.sendMessage`
(`planb_badge_armed` / `planb_badge_disarmed`). Disarming also clears any
"campaign detected" pill still showing, because a capture from before the
tab stopped being watched is not still true.

**Detection is not a new read.** "Campaign detected" is not `badge.js` looking
at anything. It rides the exact message `background.js` already sends itself
when a draft or template response matches - the same event that sets the
toolbar badge's count - relayed on with `chrome.tabs.sendMessage`. If that
message never arrives, the icon never shows the pill. The trust property the
tap was built on - "we only observe responses your dashboard already fetched"
- holds with the on-page badge present exactly as it held without it.

**Opening the panel is routed through the worker.** A content script has no
`chrome.sidePanel`, so a click posts `planb_open_panel` to `background.js`,
which calls `chrome.sidePanel.open({ tabId })` - gated by the same
`MOENGAGE_TAB` check every other message in that listener already goes
through. The click never touches `chrome.scripting` or `arm()` - it opens a
door, and a human still has to walk through it.

**A tab already open when the extension (re)loads.** A static content script
only reaches a tab's *next* navigation, so `background.js`'s `backfillBadge()`
runs on `onStartup`/`onInstalled` and injects `badge.js` once into every
already-open moengage tab, the same way `reconcile()` re-arms the observer on
a stored opt-in - additive, best-effort, and it does not touch anything the
tap or bridge own.

**The icon is a placeholder.** `extension/icons/badge.png` is a stand-in logo
until the product has a real one; swapping it is a one-file change, referenced
from `badge.js` via `chrome.runtime.getURL`, exposed only to moengage tabs
through `web_accessible_resources` in `manifest.json` rather than to every
site.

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

## Signing in

The extension is a caller like any other now that the server is multi-tenant
(see [02-architecture.md](02-architecture.md)): `/api/check` and
`/api/acknowledge` are behind `require_user`/`require_org` and reject a
request with no bearer token outright. The panel gets a login screen for
exactly that reason - [`auth.js`](../extension/auth.js) holds all of it,
loaded before `panel.js` the same way `shared.js` is.

**Signing in talks to supabase directly**, the same way
[`login.html`](../templates/login.html) does from a browser tab: the anon key
is safe client-side because row level security is what actually gates data,
not the key. The extension has no `.env` of its own, so it asks whichever
plan B server it is pointed at (the `server` field already in settings) for
the two public values it needs: `GET /api/auth-config` returns
`supabase_url` and `supabase_anon_key`, the same pair `login.html` gets
rendered server-side. That is what lets one build point at a local stack or a
hosted deployment with no code change, same as the server URL already did.

**Tokens live in `chrome.storage.local`**, not `chrome.storage.session`: a
signed-in marketer should not have to sign in again every time the browser
restarts, unlike a capture buffer, which is deliberately wiped with the
browser (see `shared.js` above). `planbAuthedFetch` is the one place that
calls the server authenticated - it attaches `Authorization: Bearer` and, if
the account has more than one organisation, `X-Org-Id`, then retries exactly
once after a silent refresh (`grant_type=refresh_token` against supabase) on
a `401`, so an expired token surfaces as nothing a marketer notices rather
than a raw failure to interpret. A refresh that itself fails clears the
stored session and the panel falls back to the login screen.

**`GET /api/me`** runs once right after sign-in: it returns the caller's
email and every organisation they belong to. One organisation resolves
silently, same as `require_org` does for every other bearer call; more than
one puts a `<select>` next to the email in the panel, and the choice is
remembered in the same stored session as `org_id`. An account with no
organisation yet - a fresh signup that has not been through `/onboarding` -
is told to finish that on the web rather than shown a confusing 403 from the
first real check.

**The main UI stays hidden until a session resolves.** Capture and arming
touch no server at all and would work signed out, but hiding `start capture`
and everything under it keeps the panel honest about what "run the checks"
is actually about to need - and it means a captured buffer never has an
audience with nobody signed in to see the verdict.

## Server-side support

Two things in [`server.py`](../app/server.py) exist only for the extension.

CORS is scoped to the extension scheme only:

```python
app.add_middleware(CORSMiddleware, allow_origin_regex=r"chrome-extension://.*",
                   allow_methods=["GET", "POST"], allow_headers=["*"],
                   allow_private_network=True)
```

Regular websites still cannot call the API cross-origin. `allow_private_network`
answers Chrome's private-network-access preflight; without it, an extension page
calling localhost fails with an unhelpful "Failed to fetch". `GET` was added
alongside `POST` for `/api/auth-config` and `/api/me`, both read-only.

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

`badge.js` needed no new permission to exist - it runs under the host
permission the tap already holds, declared statically in `content_scripts`
rather than through `scripting`, and reaches the panel and the worker through
`chrome.runtime`/`chrome.tabs.sendMessage`, both permission-free:

```json
"content_scripts": [
  { "matches": ["*://*.moengage.com/*"], "js": ["badge.js"], "run_at": "document_idle" }
],
"web_accessible_resources": [
  { "resources": ["icons/badge.png"], "matches": ["*://*.moengage.com/*"] }
]
```

The second entry is so `badge.png` can be loaded into the page's shadow root
at all, scoped to moengage the same way everything else here is.
[`tests/test_badge.py`](../tests/test_badge.py) pins that `manifest.json`'s
`permissions` and `host_permissions` arrays are unchanged from the table
above, and that the `content_scripts` entry is scoped to moengage rather than
every site.

## The flow, end to end

0. Open any MoEngage tab. The on-page badge is already there, dim,
   bottom-right - present because the extension is installed, not because
   anything has been armed.
0.5. The first time (and again whenever a session has expired past
   refreshing), opening the panel shows a login screen instead of the capture
   controls. Sign in once; the session persists across browser restarts,
   same as the server URL setting does.
1. Open a campaign draft in the MoEngage dashboard.
2. Click the plan B icon, or click the badge. The side panel opens either way.
3. Click **start capture**. `tap.js` and `bridge.js` register and inject; the
   badge on this tab (and every other open moengage tab) lights up from dim to
   full colour, live, with no reload needed.
4. Reload the page (`ctrl+r`), or click through the campaign's steps. The panel
   counts calls seen and responses captured, and the badge expands to
   "campaign detected" the moment a draft or template response matches.
5. Click **run the checks**, either in the panel or by clicking the badge to
   open it first. The captures become a HAR, get posted, and the verdict
   renders in the panel, naming the campaign it checked, with fix hints.
6. Every run is stored server-side, so **view the full run** opens `/runs/{id}`.
7. Fix, reload, re-run. Same capture, same verdict, every time. Stopping
   capture dims the badge back down on every open tab and clears any pill
   still showing.

With automatic capture switched on, steps 3 and 4 disappear: opening a campaign
screen, or creating a new campaign, captures it. The marketer opens the panel
and clicks **run the checks**. Moving on to the next campaign needs nothing at
all, because the buffer follows whichever campaign is on screen.

Step 4 still matters if the marketer keeps typing after the last capture: the
checks read whatever the dashboard last fetched, so a campaign edited further
without a reload is checked as it stood before those edits. Reloading the
campaign page (`ctrl+r`) before clicking **run the checks** is how to make sure
what gets checked is what is on screen now — the extension will not do that
reload itself.

Next: [06-operations.md](06-operations.md).
