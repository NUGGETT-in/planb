# waffled V1: local acceptance status

Status observed on 14 September 2026. Local demonstration comes before hosting.
Implementation and a passing synthetic demo do not establish live integration acceptance.

Local validation: 376 pytest cases passed after the migration-ledger fix, including extension runtime tests. The local health and readiness endpoints both returned HTTP 200 after the suite completed.

| Area | Implemented and verified | Remaining acceptance |
| --- | --- | --- |
| Accounts and workspaces | Email/password login, workspace membership and isolation; owner account exists | Confirm signup/recovery email delivery and complete a real password-reset flow |
| Google Sheets | Encrypted personal grants, private import pipeline, immutable snapshots and comparison tests | Complete company OAuth setup, consent with the owner account, import a real private sheet and prove reimport/disconnect/expiry behavior |
| Campaign checks | Five synthetic channel samples, mismatch/correction verdicts, visible missing evidence | Capture real saved MoEngage drafts for each pilot channel and confirm extracted fields |
| Custom checks | Saved, versioned client checks and per-run evidence | Demonstrate client rule pass/fail against real drafts |
| History | Original and corrected synthetic verdicts persist with their snapshot/rule versions | Repeat with live Sheets/MoEngage evidence and verify older results remain unchanged |
| Chrome extension | Automatic local capture, pause/resume, MoEngage-only panel, website-session reuse and logout tests | Install in real Chrome; test campaign switching, fresh saved edits, workspace switching and logout with MoEngage |
| Data access | Tenant isolation; pilot workspace gate; migration ledger now denies public API reads and writes; local regression suite passes | CI review and operational restore acceptance |
| Hosting | Deployment files and production validation exist | Intentionally deferred until local acceptance; then domain, HTTPS, email sender, persistence, monitoring and restore drill |

## Company setup observed

- Google Cloud project `waffled-508617` was created under `nuggett.in`.
- Google Drive API is enabled in that project. This alone grants no access to a user's files; OAuth consent and a real import remain pending.
- Consent branding is prepared as `waffled`, with the owner support contact and external testing audience. Final policy agreement is pending owner confirmation.
- Supabase Google provider is disabled with no client credentials configured.
- Supabase Site URL is still `http://localhost:3000`, with no redirect allow list. Configure the actual local app origin and callback/recovery URLs before OAuth acceptance.
- Email confirmation is currently off in the shared development project. Do not mistake this for verified email delivery.
- Never commit OAuth secrets, database credentials, HAR captures or private sheet contents.

## Next acceptance sequence

1. Finish Google policy agreement, web OAuth client, read-only Drive API setup and Supabase provider configuration.
2. Configure the exact local callbacks documented in `v1-demo-guide.md`, including recovery.
3. Sign into waffled and Google with the same real email; import a private test sheet.
4. In real Chrome, capture a saved MoEngage draft with a known mismatch, run checks, save the correction in MoEngage and manually reload, then run again.
5. Verify custom checks, missing-evidence reporting and both saved history entries.
6. Complete recovery-email and extension session/switching acceptance before presenting V1 as ready for a pilot.

Record tester, date, app commit, extension version, channel and saved run link for each real acceptance result. See `../documentation/10-launch.md` for the full test procedure.
