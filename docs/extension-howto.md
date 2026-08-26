# the plan B extension (phase 2 capture)

The extension replaces the manual HAR export for pre-send checks. Same pipeline,
new front door: it observes the campaign draft your own dashboard session loads,
packages it as a synthetic HAR, and posts it to the plan B server's `/api/check`.

The hard lines hold by construction:

- **read-only** — it never makes a request of its own, never modifies one,
  never touches the page. It only watches responses the dashboard already fetched.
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
3. Click **start capture**, then **reload page** (or just click
   through the campaign's steps). The panel counts captured responses.
4. Click **run the checks**. The verdict renders in the panel: findings with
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

## the reload, and why it is a separate switch

The checks read the draft the dashboard fetched when the campaign screen opened.
A campaign filled in over three steps is therefore checked as it was *before* any
of it was typed, unless someone reloads the page first. That is what the **reload
page** button has always been for, and it only ever worked for people who knew to
press it.

Tick **reload the campaign on the third page** and it happens by itself: arriving
at the third page of the wizard — delivery and scheduling, the one before *create
campaign* — reloads the campaign once, so the checks read what was actually
entered. It fires on arrival, before anything on that page is filled in, and once
per campaign.

It is a separate switch from automatic capture, off until you turn it on, because
it is the one thing in plan B that moves something on the marketer's own screen.
The panel says where the wizard is (*"page 2 of this campaign · reloading on 3"*)
and says afterwards that plan B was the one that reloaded it, so nothing happens
without an explanation on screen.

Try it on a throwaway campaign first. Whether MoEngage changes its url between
steps has not been verified against a real dashboard: if it does not, the count
never advances and nothing reloads, and the page counter in the panel is how you
will know within one campaign. The manual **reload page** button stays exactly
where it was either way.

Every finding is a checkbox, ticked, meaning still to fix. If one of them is
deliberate — the sms really is meant to be that long — untick it. The finding
drops to the bottom of the list and greys out, and the line above the list says
what is still outstanding. It is never removed, and the verdict chip keeps saying
what the rules found. Tick it back on and it returns to its place.

That judgement is remembered against the campaign, not the run, so re-checking
after a fix does not ask again. It does not carry to a different campaign.

Anything not verifiable is listed under *could not verify* with the reason —
the panel never silently passes, same as everywhere else in plan B.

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
