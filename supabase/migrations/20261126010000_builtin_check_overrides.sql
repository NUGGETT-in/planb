-- A workspace's own numbers and strictness for a built-in check (26 nov 2026,
-- the check catalog). Additive: one column with an empty default, so every
-- existing row keeps behaving exactly as before. The shared rulepack and saved
-- verdicts are never altered; each run records the overrides it used in its
-- context. Values are validated in app code against the rule's `tunable`
-- bounds (check_engine.validate_override) before they are written.
alter table builtin_check_setting
    add column if not exists overrides jsonb not null default '{}'::jsonb;
