-- A server-only switch, also enforced for direct Supabase RPC callers.
create table pilot_access (
    singleton boolean primary key default true check (singleton),
    invite_only boolean not null default false,
    workspace_creators text[] not null default '{}'
);
insert into pilot_access(singleton) values (true);
alter table pilot_access enable row level security;
revoke all on pilot_access from anon, authenticated;

create or replace function workspace_creation_allowed()
returns boolean language sql stable security definer set search_path = public
as $$
    select auth.uid() is not null and exists (
        select 1 from pilot_access p where p.singleton and
        (not p.invite_only or exists (
            select 1 from auth.users u where u.id = auth.uid()
            and lower(u.email) = any(p.workspace_creators)
        ))
    );
$$;
revoke all on function workspace_creation_allowed() from public;
grant execute on function workspace_creation_allowed() to authenticated;

create or replace function create_organization(org_name text)
returns uuid language plpgsql security definer set search_path = public
as $$
declare new_org_id uuid;
begin
    if not workspace_creation_allowed() then
        raise exception 'workspace creation requires a pilot invitation' using errcode = '42501';
    end if;
    insert into organization(name) values(org_name) returning id into new_org_id;
    insert into org_member(org_id, user_id, role) values(new_org_id, auth.uid(), 'admin');
    return new_org_id;
end;
$$;
revoke all on function create_organization(text) from public;
grant execute on function create_organization(text) to authenticated;
