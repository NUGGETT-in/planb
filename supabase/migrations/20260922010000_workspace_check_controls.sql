-- Workspace controls never alter the shared rulepack or saved verdicts.
create table builtin_check_setting (
    org_id uuid not null references organization(id) on delete cascade,
    rule_id text not null,
    state text not null check (state in ('enabled', 'disabled', 'removed')),
    version integer not null default 1,
    updated_by uuid not null references auth.users(id),
    updated_at timestamptz not null default now(),
    primary key (org_id, rule_id)
);
alter table builtin_check_setting enable row level security;
create policy builtin_check_read on builtin_check_setting for select to authenticated using (is_org_member(org_id));
create policy builtin_check_insert on builtin_check_setting for insert to authenticated with check (is_org_admin(org_id) and updated_by=auth.uid());
create policy builtin_check_update on builtin_check_setting for update to authenticated using (is_org_admin(org_id)) with check (is_org_admin(org_id) and updated_by=auth.uid());
grant select, insert, update on builtin_check_setting to authenticated;
alter table custom_check add column archived boolean not null default false;
