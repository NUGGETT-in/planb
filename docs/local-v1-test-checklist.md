# Local V1 acceptance checklist

Use synthetic campaign details and saved drafts. Never send a campaign for these
tests. Record the tester, date, main commit, extension version and saved run URL.
Hosting is outside this checklist. Recovery email is already owner-verified.

## Prepare

1. Start the local app with START_WAFFLED.bat in the parent workspace, or follow
   the repo README. Open http://127.0.0.1:8321 in Chrome.
2. Download the latest extension from connections. Extract v0.2.5 into its own
   folder. In chrome://extensions, disable any old planB/waffled copy, enable
   developer mode, and load the new folder unpacked. Keep only one copy enabled.
3. Sign in on the website in that same Chrome profile. Reload open MoEngage tabs
   once after the extension update. Confirm the panel says v0.2.5 and has no
   separate login form. Confirm it cannot open on unrelated websites.
4. Connect Google on the website. Use the private synthetic workbook already
   created for the owner: https://docs.google.com/spreadsheets/d/1nyYtg5_JKd3LckkvpGVx1pV-wJl_AzGvfquh6fnTlOE/edit
   It has push, sms, email, whatsapp and inapp tabs. Reconnect when access expires.

## Campaign and Sheets acceptance

1. Open a saved MoEngage test draft. Automatic capture should become ready without
   clicking start. Repeat ten times across two drafts and editor steps. If it
   fails, record channel, editor URL, extension state and exact sequence.
2. In the extension, refresh the Sheets list, choose the synthetic workbook and
   load it. Confirm a selected snapshot is shown. Run checks with an intentionally
   wrong 50% offer against the approved 20% offer. Confirm a mismatch is visible.
3. Correct the saved MoEngage draft to 20%, save it there, manually reload, and
   run again. Confirm the mismatch disappears. Unavailable checks must remain
   explicitly unverified; a clean verdict does not prove complete coverage.
4. Change the approved sheet to 25%, load it again and check the 20% draft. Confirm
   a new mismatch. Open the old run: its original snapshot/verdict must remain.
   Restore the synthetic sheet to 20% when done.
5. Add a custom check on the website. Prove a failure and a corrected pass, then
   disable the temporary rule. Confirm both runs remain in history.
6. Repeat for every channel the pilot will use. For WhatsApp, include selected
   template metadata. In-app creative text is not mapped yet: do not accept
   in-app copy verification based only on structural fields or a synthetic demo.

## Session and interruption acceptance

1. Pause capture, reload the dashboard manually and confirm pause is respected.
   Resume, save/reload a draft and verify it captures again.
2. Switch campaign A to B. A's verdict must not appear as B's result. Move between
   editor steps and ensure an already captured matching draft stays available.
3. Switch workspace during a sheet import and during a check. Old workspace
   selections/results must clear and may not appear in the new workspace.
4. Sign out on the website. The panel must stop permitting checks and clear the
   previous account view. Sign in again without entering credentials in the panel.
5. Invite a consenting teammate using the team page. Have them join, sign in,
   connect their own Google account and run a test. Do not send unsolicited test
   invitations. Verify their access matches their role.
6. Restart the local app. Confirm history still opens. Before storing pilot data,
   complete the separate backup/restore drill in documentation/10-launch.md.

## Acceptance record

| Test/channel | Tester/date | App commit / extension | Saved run or evidence | Pass / failure |
| --- | --- | --- | --- | --- |
| Repeated automatic capture | | | | |
| Push | | | | |
| SMS | | | | |
| Email | | | | |
| WhatsApp | | | | |
| In-app (scope explicitly limited) | | | | |
| Sheets selection / snapshot history | | | | |
| Custom checks | | | | |
| Session / workspace / pause | | | | |
| Invited teammate | | | | |
| Persistence / restore | | | | |
