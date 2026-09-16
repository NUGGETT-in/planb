# waffled: September 10 handoff

**September 14 update:** the owner requested local acceptance before hosting. The hosting request below is historical. Use `scripts/preflight.py --local --online --json` to check local integration configuration, then complete the real private-sheet and Chrome/MoEngage acceptance in `documentation/10-launch.md`. The September 10 synthetic demo evidence below remains distinct from live integration acceptance.

The September 14 browser rehearsal confirmed the in-app sample's 50% offer is blocked against the approved 20%, the corrected version is clean for runnable checks, the saved “terms required” custom check passes, and both results appear in history. Six checks without evidence remain visibly unverified in both runs. The local configuration check passed database, schema, storage and encryption checks; Google remained disabled. Company dashboard sign-in and real Chrome/MoEngage acceptance are still pending.

**Validation:** all 362 pytest cases passed locally on September 10, including
the embedded extension and password-recovery runtime checks. The generated
0.2.3 ZIP contains 15 runtime files and the correctly sized new icons. Local
readiness returned HTTP 200. Live integration and hosting gates remain below.

The product is now waffled. The temporary identity uses orange `#ffad44`, coral
`#ff776a` and pink `#ff56a0`, with dark text and white work surfaces. The shared
website palette is in `templates/brand.css`; the editable mark is in
`icon/waffled.svg`. Extension 0.2.3 carries the same identity. Its permissions,
automatic local capture, pause control and website session reuse are unchanged.
The designer can replace these assets without changing accounts or saved runs.

## Run it today

1. Double-click `start-waffled.bat` in the repository. The old launcher is an alias.
2. Open http://127.0.0.1:8321 and sign in to the existing demo account.
3. Open **demo studio**. Load the sample brief if needed.
4. Check the wrong offer: 50% in the campaign versus 20% in the sheet must be
   blocked, with the actual and expected values shown.
5. Check the corrected 20% version. The mismatch must resolve; missing evidence
   remains under **could not verify**, even when the runnable checks are clean.
6. Open **custom checks**. The demo's existing “terms required” rule checks that
   the message contains “Terms apply”. Inspect its version and result on the run.
7. Open **history** and compare the two saved verdicts. The older result must
   retain its original capture, sheet snapshot and custom-rule versions.

The browser walkthrough on September 10 verified existing-account sign-in,
the push mismatch, its corrected result, both history entries and the saved
custom-check evidence. Connections and custom checks were also inspected at
390px width; the desktop sign-in and workspace gradients were visually checked.
These are synthetic samples, not proof of a live MoEngage integration.

## Update the extension

Download **waffled extension v0.2.3** from **connections** and extract it. For an
existing unpacked install, replace the files in its existing folder, then click
Reload in `chrome://extensions`. Reload the open MoEngage tab once after updating.
Keeping the same extension installation preserves its saved capture preference.
Do not install a second copy alongside the first.

Sign in to the website in the same Chrome profile. There is no extension password
form. The panel is limited to MoEngage. Opening a saved draft starts local capture;
clicking **run checks** submits it for evaluation. After changing the campaign,
save and manually reload it before checking again. The extension never reloads,
changes or sends a campaign for you.

## Tomorrow's inputs and launch gates

Hosting details are expected on September 11. The existing deployment bundle is
ready for a Mumbai Docker host and HTTPS; no server or domain has been provisioned.
Supply the hostname, hosting provider and account access through the provider.
Keep passwords, database URLs and private keys out of chat.

The remaining release gates are:

- Company Google Cloud and Supabase configuration, then a real private Sheet
  import using the same email as the waffled account. Google is currently disabled.
- Hosted signup confirmation and password reset emails; test an actual delivered
  recovery link, expired link and sign-in after a reset.
- A real Chrome/MoEngage walkthrough for each pilot channel, including campaign
  switching, save/reload, pause/resume, website logout and workspace switching.
- Invited-pilot access enabled with the approved initial workspace creator email.
- Persistent file storage, readiness monitoring and a successful restore drill.

Use the [deployment and acceptance runbook](../documentation/10-launch.md) for the
exact steps, and the [demo/manual test guide](demo-and-launch-guide.md) for detailed
campaign cases. Record results against the build you deploy. The September 15
target is an invited pilot, conditional on these gates; a synthetic demo is not
launch sign-off.

## Compatibility notes for Misha

The repository URL and `PLANB_*` environment keys stay as they were. Cookie names,
extension message/storage keys and stored historical filenames also stay intact.
Do not reset the database, rotate the token encryption key or recreate customer
accounts for this rename. New downloads and user-facing text use waffled.

The website CSS and SVG mark are included in the existing template directory, so
the container carries them without an additional asset server. Committed PNGs
cover Chrome's 16/48/128 icons and on-page badge. To rebuild those icons locally,
run `python scripts/build_brand_icons.py` with Pillow installed; Pillow is not a
production dependency.
