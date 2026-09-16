# waffled frontend handoff

This folder is a copy of the working website and Chrome extension frontend.
Send the whole zip to the designer. The live application stays in audit-machine;
do not move its templates or extension folders. SOURCE.json records provenance.
The handoff contains no backend credentials, customer captures or account data.

## Files to design

- website/templates: every website screen, shared layout, CSS, JavaScript and logo.
- website/templates/base.html: signed-in navigation, layout and shared styles.
- website/templates/brand.css, brand-mark.html, brand-head.html: shared identity.
- index.html, result.html, history.html: check submission, verdict and history.
- connections.html, briefs.html, checks.html, team.html: Google connection,
  approved sheet snapshots, custom checks and workspace invitations.
- login.html, onboarding.html, invite.html, recovery.html, auth_callback.html:
  account and connection states. Include errors and loading states in the design.
- extension/panel.html: extension layout and styles; panel.js: its interactions.
- extension/badge.js: isolated MoEngage badge; icons/: existing W logo PNGs.
- brand/waffled.svg: editable vector logo; examples/sample_report.html: standalone
  illustrative audit report that can be opened directly in a browser.
- Other extension JavaScript and manifest.json are included for a complete source
  handoff. They implement capture, authentication, permissions and routing.

There is no React build or npm frontend here. The website uses server-rendered
Jinja templates in FastAPI. Opening a template as a file will not render its
server variables. To preview working screens, run the full repo following its
README and visit http://127.0.0.1:8321. Designers without backend access can work
in Figma or edit the HTML/CSS, then return source files and responsive mockups.
Use synthetic content only in mockups. This package is not a standalone website.

## Direction and required states

Use the orange, coral and pink palette already in brand.css as the temporary
direction. The name is waffled, lowercase. The W logo continues into “affled”;
keep the accessible name “waffled”. Final visual decisions remain with design.

Design desktop and narrow website layouts, plus a narrow Chrome side panel.
Cover empty, loading, signed-out, expired Google access, permission denied,
capture paused, waiting for draft, captured draft, checking, failure, clean,
blocked and could-not-verify states. Findings and missing evidence stay visible.
Keep keyboard navigation, visible focus, contrast and accessible field labels.

User flow: website login → connect Google → choose and import a private sheet →
open a saved MoEngage draft → automatic passive capture → choose a sheet in the
extension if needed → click run checks → review findings → saved history.
The extension reuses the website session and has no separate login form.

## Integration contract

Preserve Jinja blocks, variables, form field names/actions, element IDs, script
loading order, event handlers and accessibility labels when returning code.
Do not redesign by removing errors, unverified checks or freshness warnings.
Do not change capture or authentication behavior as part of visual work.
Keep extension code local (Chrome CSP forbids remote executable scripts).

- GET /api/google/sheets: personal Google connection, file list, pagination and
  latest workspace snapshot metadata. Bearer authentication is required.
- POST /api/google/sheets/import: form sheet_id, returns brief_id, filename and
  campaign count. Imports a saved snapshot of the approved sheet.
- POST /api/check: existing capture form, vendor and optional brief_id. The
  selected snapshot is pinned to the run; an invalid ID must not fall back.
- Sheets are never edited; campaigns are never sent or edited by waffled.
- Capture observes responses MoEngage already fetched. It never reloads the
  dashboard automatically. Saving then manually reloading obtains fresh data.
- Legacy PLANB_* identifiers are compatibility keys, not visible branding.

## What to return

Return the edited folder or a Git branch, the design source, desktop/narrow
mockups, typography/assets and a list of screens or states still outstanding.
Keep changes focused on design so behavior can be regression-tested separately.
To regenerate this package from the repo, run:

    .venv-win/Scripts/python.exe scripts/build_frontend_handoff.py

## Current acceptance boundary

Automated and synthetic checks do not prove real MoEngage capture. Real Chrome
acceptance for the pilot channels is still required. Google access is currently
short-lived (about 50 minutes), so design a clear reconnect state. Google/XLSX
imports currently require channel-named tabs. Do not promise that every field
is verifiable: unavailable evidence is shown explicitly in verdicts.
