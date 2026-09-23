# waffled extension v0.2.3

## Install or update for the demo

1. Start waffled using `START_WAFFLED.bat` in the parent folder.
2. Open the website in **Chrome**, and sign in there with your waffled account.
   Google sign-in and email/password both produce the same website session.
3. On **connections**, click **download extension v0.2.3** and extract the zip.
   Alternatively use this repository's `audit-machine/extension` folder directly.
4. Open `chrome://extensions`, enable **developer mode**, choose **load unpacked**
   and select that extracted folder (the one containing `manifest.json`).
5. Pin **waffled - campaign checks**. To update an existing unpacked install,
   replace the files inside the **same folder Chrome already loaded**, then click
   its reload button in `chrome://extensions` and reload MoEngage once. If Chrome
   loaded this repository's `audit-machine/extension` directly, its files are
   already updated; only reload is needed. Loading a second extracted folder
   creates a second extension, so use the existing folder for updates.

The website and extension must use the **same Chrome profile**. Signing in inside
Codex's in-app browser, Edge or a different profile does not sign Chrome in.
There is no extension login form and no extension password to set.

## Everyday flow

1. Sign in to the waffled website once, import your sheet and set custom checks.
2. Open a saved MoEngage campaign normally. Automatic capture is enabled on a
   fresh install, and the badge announces a captured draft.
3. Click the waffled badge or toolbar icon. The panel opens **only on MoEngage**.
4. Click **run the checks**. The panel submits the captured draft to the same
   check pipeline the website's api uses, including sheet comparisons and
   custom checks.
5. Review the verdict, findings, coverage and matched sheet. Open the full
   report to select a brief row, review custom results or revisit history.
6. Save edits in MoEngage, reload the campaign and run again. Each run is saved.

Capture watches only responses the dashboard already requested. It never sends
campaigns, navigates dashboard steps or polls MoEngage. Captures remain local
until **run the checks**. They are discarded when the browser session ends.

## Automatic capture and fresh edits

**Pause capture** immediately stops forwarding data from already-open pages and
prevents capture on future pages. Resume from the same control. The automatic
capture checkbox and pause button share the same saved setting; an existing
pause is respected after a restart or update.

A page observer cannot see unsaved edits or responses loaded before installation.
Save in MoEngage and reload the campaign (ctrl+r) yourself before running the
checks. There is no setting that reloads the tab for you: a reload on a campaign
screen with unsaved input triggers Chrome's own "leave site, changes may not be
saved" dialog, and an extension has no safe way to dismiss that on your behalf.

Campaign switches clear old drafts, including the in-app editor. Duplicate URLs
and query variants replace earlier captures. Slow responses from an older
campaign are ignored. Navigation clears the old capture and verdict; a result
that finishes after a draft changed remains in history but is not shown as the
current campaign's result.

## Website session

The worker reads only the named waffled session cookies on the configured local
website. It never reads MoEngage cookies. The extension needs Chrome's `cookies`
permission for this. It does not store passwords or a second copy of access or
refresh tokens in extension storage. Expired sessions refresh through Supabase
and update the website's HttpOnly cookies. Logout and workspace changes on the
website are reflected in an open panel.

The local V1 build discovers sign-in at `http://127.0.0.1:8321` or
`http://localhost:8321`, then keeps the selected address. For a different local
port, edit the address under **connection & link checks**. A hosted deployment
needs its exact HTTPS host added to the extension's permissions and session
origin validation; this local demo build does not request access to every site.

## If something needs attention

- **Connect through the website:** sign in to waffled in this Chrome profile, then
  return to MoEngage. Use **reconnect** if the local server was just restarted.
- **Watching this tab:** open a saved campaign, or reload after installation.
  Template metadata alone is insufficient; a draft is required before checking.
- **Older capture cleared:** session storage made room for another tab. Reopen
  this campaign to capture it again.
- **No matching brief:** open the full report to choose a sheet row, or import
  the correct brief from the website.
- **Could not verify:** the captured API response lacks required evidence.
  The panel keeps that limitation visible. In-app body extraction is still
  limited by the current verified ruleset.

## Verification boundary

Automated tests execute the real JavaScript with Chrome API fakes: site scoping,
startup, pause/resume, capture ordering, navigation cleanup, session refresh,
workspace changes, logout, HAR submission and stale verdict handling. The backend
contract tests cover extraction and saved results. These are separate from
loading the unpacked extension in real Chrome against a signed-in MoEngage
account, which remains the live demo acceptance step.

Since v0.2.2, template metadata updates invalidate the current verdict even when the draft itself is unchanged. The server's MoEngage ruleset v9 selects metadata by the saved draft's template ID, independent of capture order.


## Hosted pilot (v0.2.3)

Download the extension from the hosted waffled Connections page. Its manifest and
config.js include that deployment's exact website and authentication origins.
Sign into that website in the same Chrome profile, then install the extracted
folder. No separate extension login or manual hosted URL setup is needed.
Hosted packages do not request access to local waffled cookies. If the website
address changes, download a new package, update the same loaded folder and reload
the extension. The source extension/ folder defaults to local development.
The panel still only opens on MoEngage; checking never reloads the campaign tab.
