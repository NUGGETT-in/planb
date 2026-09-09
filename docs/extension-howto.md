# the plan B extension (phase 2 capture)

The extension replaces the manual HAR export for pre-send checks. Same pipeline,
new front door: it observes the campaign draft your own dashboard session loads,
packages it as a synthetic HAR, and posts it to the plan B server's `/api/check`.

The hard lines hold by construction:

- **read-only** — it never makes a request of its own, never modifies one, and
  never reads the page. It only watches responses the dashboard already fetched.
  The one on-page presence it has, a small floating icon bottom-right of every
  moengage tab, never looks at anything either: it is dim until capture is
  armed, and only turns "campaign detected" on the same signal that already
  drives the toolbar badge. Being visible is not being armed - a click on it
  only opens the panel, never starts a capture by itself (see
  `documentation/05-extension.md`).
- **human-initiated** — nothing is captured until you ask for it, either by
  clicking *start capture* or by switching on *capture campaign screens
  automatically*, which is off until you turn it on. No background polling, no
  automated navigation. Running the checks is always a click: nothing leaves the
  browser on its own. Captured data dies with the browser session.
- **same determinism** — the server cannot tell an extension capture from a
  manual HAR upload; `tests/test_extension_contract.py` pins that shape.

## install (unpacked, for now)

1. Start the plan B server (`planb` launch config, port 8321).
2. Chrome → `chrome://extensions` → enable **Developer mode** → **Load
   unpacked** → pick the `audit-machine/extension` folder.
3. Pin "plan B" to the toolbar.

## the flow you demo

1. Open a campaign draft in the MoEngage dashboard.
2. Click the plan B icon — the side panel opens.
3. Click **start capture**, then reload the page with `ctrl+r` (or just click
   through the campaign's steps). The panel counts captured responses, and the
   badge bottom-right - already on screen, dim, since before you clicked -
   lights up full colour and expands to "campaign detected" the moment
   something is captured.
4. Click **run the checks** (in the panel, or from the badge). The verdict
   renders in the panel: findings with
   severity, and a *fix in: …* line telling the marketer which dashboard step
   to open — content, audience, delivery controls, or the template picker.
   The line under the verdict names the campaign that was checked. Untick
   anything deliberate; it sinks to the bottom rather than disappearing.
5. Fix, reload, re-run. Same capture, same verdict, every time.

## the flow a customer actually lives with

Tick **capture campaign screens automatically** in the panel, once. After that:

1. Create a campaign, or open a draft to edit. It captures itself, no clicks.
2. Open the panel and click **run the checks**.
3. Move on to the next campaign. Nothing to clear and nothing to re-arm: when a
   different campaign's draft loads, the buffer drops the previous one, so the
   verdict is always about the campaign on screen. The line under the verdict
   names it, so this is checkable rather than merely promised.

The toggle survives closing the browser, which the one-off *start capture* does
not. Untick it to stop observing entirely. Demo the manual flow when the point
is the hard lines, and this one when the point is what the job feels like.

## getting a fresh draft before you check

The checks read the draft the dashboard fetched when the campaign screen opened.
A campaign filled in over several steps is therefore checked as it was *before*
any of it was typed, unless the page is reloaded first.

There is no switch for this — the extension never reloads the tab itself.
Reloading a page that has unsaved input is exactly the moment Chrome's own
"leave site, changes may not be saved" dialog exists to protect, and an
extension quietly working around that dialog would risk discarding a real,
unsaved campaign edit without telling anyone. Save the campaign if it needs
saving, reload it yourself (`ctrl+r`), and then click **run the checks**.

Every finding is a checkbox, ticked, meaning still to fix. If one of them is
deliberate — the sms really is meant to be that long — untick it. The finding
drops to the bottom of the list and greys out, and the line above the list says
what is still outstanding. It is never removed, and the verdict chip keeps saying
what the rules found. Tick it back on and it returns to its place.

That judgement is remembered against the campaign, not the run, so re-checking
after a fix does not ask again. It does not carry to a different campaign.

If a campaign has no findings at all, the line above the list says so rather
than leaving a blank — *nothing to tick: no rule found a problem*, or *not enough
was captured to judge this campaign* when the capture was too thin to check.

Anything not verifiable is listed under *could not verify* with the reason —
the panel never silently passes, same as everywhere else in plan B. The brief
checks are the one grouping: with no sheet attached all six say the same thing,
so the panel shows the count on one line and the console shows each. Right-click
the panel and pick *inspect* to read the full answer of any check: verdict,
findings, and every could-not-verify row with its reason.

Under *settings*, **also open the campaign's links and check where they land**
turns on link checking. With it on, plan B follows every web link in the copy and
reports the ones that are dead, the ones still carrying an unresolved token, and
the ones that answer but land on the site homepage instead of the page they point
at, which is what a deeplink to a deleted product usually does. App deeplinks
(`myapp://…`) cannot be followed by a link check, and pages drawn by javascript
cannot be read by one: both are listed under *could not verify* rather than
counted as fine. It is off by default because it makes real requests to the
destination site.

The server url lives under *settings* in the panel (default
`http://localhost:8321`), so the same build points at a hosted plan B later
without a code change.
