# Standup demo: ten minutes

## Fifteen minutes before the meeting

Start the app, run local online preflight and sign in. In the presenting Chrome
profile, confirm extension v0.2.5, disable older copies, save/reload the MoEngage
test draft, and confirm capture becomes ready. Reconnect Google if needed.
Do not start Google consent, a password reset or extension installation for the
first time while screen sharing.

Use only synthetic campaign content. Keep credentials, provider consoles, raw
HARs, private email and unrelated customer tabs off the shared screen.

Prepare two saved drafts with the same campaign matching fields as the test
sheet: one wrong 50% offer and one approved 20% offer. Use one channel you have
actually rehearsed. Load the five-tab synthetic workbook through connections or
the extension. Google/XLSX import requires channel-named tabs.

## The presentation

1. **0:00–1:00 — problem and workflow.** “waffled compares a saved campaign with
   approved sheet data and team rules before we send. It gives evidence and keeps
   a history.” Explain that it never sends or edits the campaign.
2. **1:00–2:00 — approved source.** Show the private sheet's approved 20% offer,
   then its imported snapshot in waffled. Explain snapshot provenance.
3. **2:00–4:00 — catch a mistake.** Open the rehearsed saved 50% draft, show the
   extension capture and chosen sheet, click run checks and explain the mismatch.
   Call out missing-evidence checks instead of implying everything was verified.
4. **4:00–5:30 — corrected draft.** Open the saved 20% draft, capture and recheck.
   Show which finding cleared and which checks remain unverified. Avoid live
   editing if time is tight; if editing, save and manually reload before recheck.
5. **5:30–7:00 — team-specific checks.** Show a prepared custom rule and its
   pass/fail behavior. Explain that rules are versioned and can be disabled.
6. **7:00–8:30 — decision history.** Open the two saved results and compare the
   exact campaign, brief snapshot and rule versions. An old result does not get
   rewritten when the sheet changes.
7. **8:30–10:00 — status and next step.** State verified features and remaining
   acceptance honestly. Invite the team to test one channel/account each.

## Fallback that stays honest

If live Chrome capture fails, use /demo and explicitly call it a synthetic
workflow demonstration, or open the previously saved runs in history. Do not
claim a synthetic result proves the current live integration. The website's
manual "upload a HAR file" form was retired once automatic capture shipped, so
it is no longer a fallback path here - a failed live capture has no site-side
workaround, and the honest response is to say so and fall back to /demo or
history.

Useful saved owner-workspace evidence from the private-sheet rehearsal:

- Wrong offer: /runs/cb41bd38-b364-4a37-929f-b39e19a3b748
- Corrected offer: /runs/b7ef5c82-650d-4eb7-b30f-c60b95db8582
- Custom check failed: /runs/2e88c104-7ad1-4568-9983-6a84952e06b8
- Custom check passed: /runs/54cddc2a-c0b4-4e48-854c-a00923387249

These are synthetic campaign captures compared with a real private Google sheet.
Show them as historical rehearsal evidence, not as captures made during this call.

## Do not claim full V1 acceptance yet

Owner reset-email receipt is verified. Customer email delivery and a fresh password-change/login round trip still need acceptance.
Each teammate's Google access must be verified on their installation. Real Chrome
capture and each promised pilot channel still need acceptance. In-app creative
widget text is not extracted. Backup restoration still needs a rehearsal.
Hosting and final design are separately deferred; they are not the only work left.

## Fresh 21 September teammate rehearsal

These two synthetic API runs were made using Misha's new account in the shared
workspace, after verifying sign-in and all core pages:

- Wrong 50% offer, blocked: /runs/c0edcca1-22d3-4393-88d1-56a02cee5180
- Corrected 20% offer, clean: /runs/2e808000-ba5c-4dc9-a04e-b32d7f5fdf91

The owner also confirmed receipt of the test recovery email. SMTP is still the
restricted default sender; do not demonstrate it as customer-ready email service.
