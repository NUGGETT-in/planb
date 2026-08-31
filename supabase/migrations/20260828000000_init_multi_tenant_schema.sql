-- plan B: multi-tenant control-plane schema.
--
-- carries over the six sqlite tables documented in documentation/02-architecture.md
-- unchanged in shape, plus the tenancy layer: organization, org_member, org_invite.
-- every existing table gains org_id and is scoped to it by row level security -
-- RLS is the real isolation boundary here, application code scoping is
-- defense in depth on top of it, never the only thing standing between two
-- customers' data.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- tenancy
-- ---------------------------------------------------------------------------

create table organization (
    id         uuid primary key default gen_random_uuid(),
    name       text not null,
    created_at timestamptz not null default now()
);

create table org_member (
    org_id     uuid not null references organization(id) on delete cascade,
    user_id    uuid not null references auth.users(id) on delete cascade,
    role       text not null default 'member' check (role in ('admin', 'member')),
    created_at timestamptz not null default now(),
    primary key (org_id, user_id)
);

create index org_member_user_idx on org_member(user_id);

-- a company inviting a teammate who has not signed up yet: matched to a real
-- user by email the first time that person logs in (see accept_pending_invites).
create table org_invite (
    id          uuid primary key default gen_random_uuid(),
    org_id      uuid not null references organization(id) on delete cascade,
    email       text not null,
    role        text not null default 'member' check (role in ('admin', 'member')),
    invited_by  uuid not null references auth.users(id),
    created_at  timestamptz not null default now(),
    accepted_at timestamptz
);

create index org_invite_email_idx on org_invite(lower(email)) where accepted_at is null;

-- ---------------------------------------------------------------------------
-- membership helpers
--
-- security definer + a fixed search_path so RLS policies that call these
-- don't recurse into org_member's own RLS (that recursion is the classic way
-- this pattern breaks) and can't be hijacked by a caller-controlled search_path.
-- ---------------------------------------------------------------------------

create or replace function is_org_member(target_org uuid)
returns boolean
language sql
security definer
set search_path = public
stable
as $$
    select exists (
        select 1 from org_member
        where org_id = target_org and user_id = auth.uid()
    );
$$;

create or replace function is_org_admin(target_org uuid)
returns boolean
language sql
security definer
set search_path = public
stable
as $$
    select exists (
        select 1 from org_member
        where org_id = target_org and user_id = auth.uid() and role = 'admin'
    );
$$;

-- bootstrap: the only way an org is created. atomic so nobody ends up with an
-- org and no admin, or an admin row pointing at an org that doesn't exist.
create or replace function create_organization(org_name text)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    new_org_id uuid;
begin
    if auth.uid() is null then
        raise exception 'must be signed in to create an organization';
    end if;

    insert into organization (name) values (org_name) returning id into new_org_id;
    insert into org_member (org_id, user_id, role) values (new_org_id, auth.uid(), 'admin');
    return new_org_id;
end;
$$;

grant execute on function create_organization(text) to authenticated;

-- an admin inviting someone who may not have an account yet.
create or replace function invite_to_organization(target_org uuid, invitee_email text, invitee_role text default 'member')
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    new_invite_id uuid;
begin
    if not is_org_admin(target_org) then
        raise exception 'only an admin can invite to this organization';
    end if;

    insert into org_invite (org_id, email, role, invited_by)
    values (target_org, lower(invitee_email), invitee_role, auth.uid())
    returning id into new_invite_id;
    return new_invite_id;
end;
$$;

grant execute on function invite_to_organization(uuid, text, text) to authenticated;

-- run once after a user signs in: turns any invite matching their verified
-- email into real membership. safe to call every login, it only ever
-- consumes invites that are still pending.
create or replace function accept_pending_invites()
returns setof uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    my_email text;
    invite record;
begin
    if auth.uid() is null then
        return;
    end if;

    select email into my_email from auth.users where id = auth.uid();
    if my_email is null then
        return;
    end if;

    for invite in
        select * from org_invite
        where lower(email) = lower(my_email) and accepted_at is null
    loop
        insert into org_member (org_id, user_id, role)
        values (invite.org_id, auth.uid(), invite.role)
        on conflict (org_id, user_id) do nothing;

        update org_invite set accepted_at = now() where id = invite.id;
        return next invite.org_id;
    end loop;
    return;
end;
$$;

grant execute on function accept_pending_invites() to authenticated;

alter table organization enable row level security;
alter table org_member    enable row level security;
alter table org_invite    enable row level security;

create policy organization_select on organization
    for select using (is_org_member(id));

create policy org_member_select on org_member
    for select using (is_org_member(org_id));

create policy org_member_admin_manage on org_member
    for delete using (is_org_admin(org_id));

create policy org_invite_admin_select on org_invite
    for select using (is_org_admin(org_id));

-- ---------------------------------------------------------------------------
-- capture + check_run
-- (documentation/02-architecture.md: "capture", "check_run")
-- ---------------------------------------------------------------------------

create table capture (
    id         uuid primary key default gen_random_uuid(),
    org_id     uuid not null references organization(id) on delete cascade,
    created_by uuid not null references auth.users(id),
    filename   text not null,
    vendor     text not null,
    raw_ref    text not null,
    matched    boolean not null,
    fields     jsonb not null,
    created_at timestamptz not null default now()
);

create index capture_org_created_idx on capture(org_id, created_at desc);

create table check_run (
    id                uuid primary key default gen_random_uuid(),
    org_id            uuid not null references organization(id) on delete cascade,
    capture_id        uuid not null references capture(id) on delete cascade,
    verdict           text not null,
    rulepack_version  int not null,
    duration_ms       int not null,
    checks_run        int not null,
    findings          jsonb not null,
    not_verified      jsonb not null,
    created_at        timestamptz not null default now()
);

create index check_run_org_created_idx on check_run(org_id, created_at desc);
create index check_run_capture_idx on check_run(capture_id);

-- ---------------------------------------------------------------------------
-- brief + brief_pin
-- (documentation/02-architecture.md: "brief", "brief_pin")
-- ---------------------------------------------------------------------------

create table brief (
    id           uuid primary key default gen_random_uuid(),
    org_id       uuid not null references organization(id) on delete cascade,
    created_by   uuid not null references auth.users(id),
    vendor       text not null,
    filename     text not null,
    raw_ref      text not null,
    content_hash text not null,
    campaigns    jsonb not null,
    created_at   timestamptz not null default now()
);

create index brief_org_vendor_created_idx on brief(org_id, vendor, created_at desc);

create table brief_pin (
    org_id         uuid not null references organization(id) on delete cascade,
    campaign_key   text not null,
    brief_row_key  text not null,
    updated_at     timestamptz not null default now(),
    primary key (org_id, campaign_key)
);

-- ---------------------------------------------------------------------------
-- acknowledgement
-- (documentation/02-architecture.md: "acknowledgement" -
--  the only table holding a human judgement, kept apart from check_run so a
--  stored verdict is never edited by one; that stays true here too.)
-- ---------------------------------------------------------------------------

create table acknowledgement (
    org_id        uuid not null references organization(id) on delete cascade,
    campaign_key  text not null,
    rule_id       text not null,
    acknowledged  boolean not null,
    updated_by    uuid references auth.users(id),
    updated_at    timestamptz not null default now(),
    primary key (org_id, campaign_key, rule_id)
);

-- ---------------------------------------------------------------------------
-- campaign_history
-- (documentation/02-architecture.md: primary key includes window_start/end so
--  re-collecting a window overwrites it rather than double-counting - that
--  property carries over unchanged, just with org_id added to the key.)
-- ---------------------------------------------------------------------------

create table campaign_history (
    org_id       uuid not null references organization(id) on delete cascade,
    vendor       text not null,
    campaign_id  text not null,
    window_start text not null,
    window_end   text not null,
    name         text not null,
    channel      text not null,
    metrics      jsonb not null,
    raw_ref      text not null,
    collected_at timestamptz not null default now(),
    primary key (org_id, vendor, campaign_id, window_start, window_end)
);

-- ---------------------------------------------------------------------------
-- RLS: every data table, same shape - members read and write within their
-- own org, nobody reads or writes outside it, no exceptions carved out for
-- "the app already checked".
-- ---------------------------------------------------------------------------

alter table capture           enable row level security;
alter table check_run         enable row level security;
alter table brief             enable row level security;
alter table brief_pin         enable row level security;
alter table acknowledgement   enable row level security;
alter table campaign_history  enable row level security;

create policy capture_org_rw on capture
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));

create policy check_run_org_rw on check_run
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));

create policy brief_org_rw on brief
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));

create policy brief_pin_org_rw on brief_pin
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));

create policy acknowledgement_org_rw on acknowledgement
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));

create policy campaign_history_org_rw on campaign_history
    for all using (is_org_member(org_id)) with check (is_org_member(org_id));
