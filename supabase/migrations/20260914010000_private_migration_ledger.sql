-- Operational metadata belongs to the database administrator, never API users.
-- Also create it for Supabase CLI installs, which do not run our Python bootstrap.
create table if not exists public.applied_migration (
    filename text primary key,
    applied_at timestamptz not null default now()
);
alter table public.applied_migration enable row level security;
revoke all on table public.applied_migration from public, anon, authenticated;
