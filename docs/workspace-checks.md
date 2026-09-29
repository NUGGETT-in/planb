# Manage workspace checks

Open **custom checks** in the website. The built-in catalog lists every current
campaign check, its channels, failure severity and blocking/advisory behavior.
Expand a check to inspect the evidence it needs, any condition, and its definition.
These are automatic checks, not a manual approval checklist.

Admins can **turn off** a check for future campaign runs. **Remove** takes it out
of the active catalog; open the **removed** folder to restore it as disabled, then
turn it on when ready. Changes apply only to the selected workspace. Members can
read the catalog but cannot change it. Existing findings and verdicts remain visible.
Applicable disabled built-ins appear under **could not verify**; they never count
as a successful check. A run with no checks evaluated is incomplete.

To describe a custom rule:

1. In **describe your check**, type one requirement, such as `every sms must
   include "Terms apply"` or `email subjects must be at most 60 characters`.
2. Click **show me the rule**. The model proposes an unsaved rule or asks you to
   clarify. Review the condition, channel/campaign scope and failure effect.
   Open **edit rule details** to correct any interpretation. **Discard draft**
   returns to the catalog without saving.
3. Under **test with sample input (optional)**, enter sample input and a test channel.
   For sheet matching, enter a sample approved sheet value too.
4. Click **test draft rule**. Try a passing sample, a failing sample, and the
   missing-field option. A channel mismatch is reported as not applicable.
5. Click **confirm and add rule**, or **save new version** when editing. Previewing alone
   saves neither a rule nor a campaign run. Editing and state changes increase
   the rule version; historical verdicts retain their definitions and results.

For a fully manual rule, expand **manual setup or edit a rule**, name the rule,
choose a field/operator/value and select its scope and failure effect. No selected
channels means all channels. A campaign filter matches a campaign-name substring.
Sheet matching uses the corresponding field from the matched row. Missing
captured evidence is not a pass.

The assistant does not decide campaign verdicts or execute generated code. It
only translates the typed description into the existing rule vocabulary. Names,
fields and expected values still need human review. Unsupported requests, such as
judging tone or combining several requirements into one rule, should be clarified
or split into separate supported rules. Manual setup remains available if the
provider is down or its quota is exhausted.

The initial provider is Gemini 3.1 Flash-Lite. See
[private model setup](../documentation/06-operations.md#plain-language-rule-drafting).
Only the description goes to the configured provider; connected sheets and
captures do not. Do not put confidential customer requirements in a free-tier
model whose terms allow product-improvement use. The key belongs in `.env`, never
in Git or the frontend handoff.

Custom rules support presence, contains/does-not-contain, equality, length bounds
and sheet matching. They are structured rules, not arbitrary executable code.
Saved custom checks can also be dragged into the form as a starting point for a
new rule. Extension checks, demo checks and a recheck of an archived capture all
use the same campaign pipeline and workspace settings. Sheet-quality diagnostics
retain the standard built-in pack, independently of campaign-check preferences.

After pulling this release, run `python scripts/setup_supabase.py` before restarting
waffled. This additive migration preserves existing rules and verdicts.
