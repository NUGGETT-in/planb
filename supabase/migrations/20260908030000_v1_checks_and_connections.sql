-- Additive V1 features. All client rules remain organisation scoped.
create table custom_check (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organization(id) on delete cascade,
    created_by uuid not null references auth.users(id),
    created_at timestamptz not null default now(),
    version integer not null default 1,
    definition jsonb not null
);
create index custom_check_org_idx on custom_check(org_id);
alter table custom_check enable row level security;
create policy custom_check_read on custom_check for select to authenticated using (is_org_member(org_id));
create policy custom_check_insert on custom_check for insert to authenticated with check (is_org_admin(org_id) and created_by=auth.uid());
create policy custom_check_update on custom_check for update to authenticated using (is_org_admin(org_id)) with check (is_org_admin(org_id));
grant select, insert, update on custom_check to authenticated;

-- Personal connection: colleagues may consume a sheet snapshot, never a token.
create table google_connection (
    user_id uuid primary key references auth.users(id) on delete cascade,
    encrypted_token text not null,
    email text not null,
    expires_at timestamptz not null
);
alter table google_connection enable row level security;
create policy google_connection_own on google_connection for all to authenticated using (user_id=auth.uid()) with check (user_id=auth.uid());
grant select, insert, update, delete on google_connection to authenticated;

-- Immutable provenance for passed rules and successful brief matches too.
alter table check_run add column context jsonb not null default '{}'::jsonb;
