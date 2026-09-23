# Manage workspace checks

Open **custom checks** in the website. The built-in catalog lists every current
campaign check, its channels, failure severity and blocking/advisory behavior.
Expand a check to inspect the evidence it needs, any condition, and its definition.
These are automatic checks, not a manual approval checklist.

Admins can **turn off** a check for future campaign runs. **Remove** takes it out
of the active catalog; expand **removed checks** to restore it as disabled, then
turn it on when ready. Changes apply only to the selected workspace. Members can
read the catalog but cannot change it. Existing findings and verdicts remain visible.
Applicable disabled built-ins appear under **could not verify**; they never count
as a successful check. A run with no checks evaluated is incomplete.

To create a custom rule:

1. Name it, choose a captured field and an operator, then enter the expected text
   or length. Sheet matching uses the corresponding field from the matched row.
2. Select channels, severity and whether a failure blocks or advises. No selected
   channels means all channels. Missing captured evidence is not a pass.
3. Under **try this rule before saving**, enter sample input and a test channel.
   For sheet matching, enter a sample approved sheet value too.
4. Click **test draft rule**. Try a passing sample, a failing sample, and the
   missing-field option. A channel mismatch is reported as not applicable.
5. Click **add check**, or **save new version** when editing. Previewing alone
   saves neither a rule nor a campaign run. Editing and state changes increase
   the rule version; historical verdicts retain their definitions and results.

Custom rules support presence, contains/does-not-contain, equality, length bounds
and sheet matching. They are structured rules, not arbitrary executable code.
Saved custom checks can also be dragged into the form as a starting point for a
new rule. Extension checks, demo checks and a recheck of an archived capture all
use the same campaign pipeline and workspace settings. Sheet-quality diagnostics
retain the standard built-in pack, independently of campaign-check preferences.

After pulling this release, run `python scripts/setup_supabase.py` before restarting
waffled. This additive migration preserves existing rules and verdicts.
