# 5. The browser extension

The maintained extension is **v0.2.3**. The V1 product direction updated on
9 September 2026 is automatic capture, website sign-in reuse and a panel limited
to MoEngage. This supersedes the older opt-in-by-default capture and independent
extension login descriptions in the August planning snapshots.

See [installation and demo flow](../docs/extension-howto.md) for exact steps.
The website also packages the runtime at `GET /extension/download`.

## Runtime

| File | Responsibility |
| --- | --- |
| `manifest.json` | MV3 worker, MoEngage-only badge, scripting/storage/sidePanel/cookies permissions; no global side-panel path |
| `shared.js` | Registration definitions, automatic-on default, MoEngage host guard, bounded single-campaign buffer, freshness helpers, and `planbHeadline`, the one answer the badge and panel share |
| `background.js` | Tab-specific panel enable/disable, persistent capture settings, per-tab session buffers, cleanup and trusted panel message boundary |
| `session.js` | Worker-only website cookie access, server validation, Supabase token refresh and workspace selection |
| `auth.js` | Panel-to-worker session requests and authenticated waffled API calls; no credentials form or separate session |
| `tap.js` | Passive wrappers around fetch/XHR in the page world; successful matching responses only |
| `bridge.js` | Idempotent isolated-world relay; immediate pause/resume control |
| `badge.js` | Self-contained shadow DOM presence; no host-page reads, requests or navigation |
| `autocheck.js` | Worker-only automatic checks after the marketer's one-time yes; sends the same capture as the run button and reports one line to the badge |
| `panel.html` / `panel.js` | Capture state, user-triggered checks, verdict/coverage/brief summary, history link |

## Capture lifecycle

New installs register the tap and bridge at `document_start` on MoEngage and
backfill already-open tabs without navigating them. Existing paused preferences
are respected. The worker coordinates both controls so concurrent panels cannot
create separate registrations. Pause unregisters future scripts, tells loaded
bridges/taps to stop forwarding, and also rejects captures in the worker.

The worker validates source tab, top frame, lifecycle, response host, endpoint,
JSON shape and size. Captures live in `chrome.storage.session`, keyed by tab.
Classic and in-app draft IDs scope the buffer to one campaign. Newer draft
requests replace old query variants; late replies to older requests are ignored.
Navigation clears the old buffer. Tab closure clears storage. Quota pressure
clears older tabs and records a visible explanation rather than silently stopping
capture. Nothing uploads until the marketer clicks **Check now**, or, since
v0.3.0, until they have answered yes to "check campaigns for you?". With
automatic checks on, `autocheck.js` in the worker checks the buffer two seconds
after its last capture settles and the badge shows one line.

Since v0.4.0 the answer is sorted before it is shown. The server adds a `view`
to every `/api/check` response (`app/presentation.py`) that puts each check in
one of four kinds: problems (what is wrong, why, where to fix it), passed,
didn't apply (no links to open, no sheet connected, turned off) and couldn't
check (a setting MoEngage did not load, live link checks off). It also says
whether the campaign could be read at all. `planbHeadline` in `shared.js` turns
that view into the one line both the badge and the panel show:

| State | Line | Dot |
| --- | --- | --- |
| Everything ran and passed | Good to go | green |
| Strict problems | N things to fix before sending | red |
| Only a missing template, message or subject | Not ready yet: pick a template | amber |
| Only advisory problems | Good to send. N things to look at | amber |
| Nothing wrong, but a check could not run | No problems found. N checks couldn't run | grey |
| Problems all marked intentional | Good to go. N marked intentional | green |
| Campaign not read (unknown type, nothing captured) | Couldn't read this campaign | grey |

"Didn't apply" never holds back "Good to go"; "couldn't check" always does.

The tap does not read unsaved DOM state. After edits, the marketer saves and
reloads in MoEngage (ctrl+r) before checking again. No part of the
extension reloads a tab itself: doing so on a campaign screen with unsaved
input would surface Chrome's own "leave site, changes may not be saved"
dialog, which an extension has no safe way to dismiss on the marketer's
behalf. A draft or template changed during checking invalidates the panel's
current verdict while the original run remains in history.

## Account and tab boundaries

The extension reads the website's named HttpOnly cookies, never MoEngage cookies.
Refresh is serialized across panels and updates the same website session. A
logout or new login observed during refresh prevents restoring the earlier
account. Tokens are not persisted to extension storage. Old v0.1 independent
extension tokens are removed on update. Both Google and password website logins
work through the same cookies. Website and extension must be in the same Chrome
profile; browser profiles do not share cookies.

Only an extension-owned panel can request a session or change settings. Page and
content-script messages cannot obtain tokens. The API continues verifying bearer
tokens and organisation membership on every request. The panel follows the
website's active organisation and checks account/workspace identity before upload.

There is no default/global side panel. The worker enables a unique panel path
for each MoEngage tab, disables the action elsewhere and disables the panel when
a tab navigates away. A hidden panel retains its own tab ID rather than following
whichever tab happens to be active. Website and report links open only on a
user click; the extension never opens a tab during startup or automatic capture.

## Verdicts and custom checks

`/api/check` runs extraction on the panel's synthetic HAR, compares the
matching sheet row, applies built-in and organisation custom checks, and
stores the immutable result. It is the only door into the pipeline now: the
website's manual "upload a HAR file" form was retired once automatic capture
made it redundant (pavan, 23 sep 2026). The panel renders all findings, intentional
acknowledgements, missing-evidence coverage, matched brief and custom pass count.
Identical brief failure reasons are grouped; different reasons remain distinct.
A clean result with unverified checks does not claim permission to send.

## Validation

`tests/test_extension_contract.py` covers the backend HAR contract.
`tests/test_autocapture.py`, `test_badge.py` and `test_panel_render.py` cover the
shared rules and display guarantees. `tests/test_extension_v1.py` runs the Node
suite in `tests/js/extension_v1.cjs`, executing actual scripts with Chrome API
fakes. Live unpacked Chrome/MoEngage acceptance is still a separate check.

Official API references: [tab-specific side panels](https://developer.chrome.com/docs/extensions/reference/api/sidePanel)
and [Chrome cookies](https://developer.chrome.com/docs/extensions/reference/api/cookies).

Since v0.2.2, template metadata updates invalidate the current verdict even when the draft itself is unchanged. The server's MoEngage ruleset v9 selects metadata by the saved draft's template ID, independent of capture order.
