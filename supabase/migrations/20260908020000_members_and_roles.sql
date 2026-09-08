-- an invite is for someone who is not here yet. a role change is a separate act.
--
-- inviting an existing member was accepted and did something surprising: it
-- wrote a pending invite that, on their next sign-in, quietly changed the role
-- they already had. two different intentions - "let this person in" and
-- "change what this person can do" - were riding the same control, and only
-- one of them was named on the button.
--
-- so inviting a member is now refused outright, and changing a role becomes
-- its own function with its own guard. that guard matters more than the
-- refusal: without a way to change a role, blocking the invite would leave an
-- organisation unable to promote anyone, and an admin who was made one by
-- accident could never be made a member again.

-- ---------------------------------------------------------------------------
-- who is in this organisation. a security-definer function because the member
-- list needs each person's email, which lives in auth.users where an ordinary
-- authenticated role cannot read - but it is gated on membership, so it tells
-- you about your own organisations and no others.
create or replace function org_members(target_org uuid)
returns table (user_id uuid, email text, role text, joined_at timestamptz)
language plpgsql
security definer
set search_path = public
as $$
begin
    if not is_org_member(target_org) then
        raise exception 'not a member of this organization';
    end if;

    return query
        select m.user_id, u.email::text, m.role, m.created_at
          from org_member m
          join auth.users u on u.id = m.user_id
         where m.org_id = target_org
      order by m.created_at;
end;
$$;

grant execute on function org_members(uuid) to authenticated;

-- ---------------------------------------------------------------------------
-- inviting someone who is already here is refused, and says what they are.
create or replace function invite_to_organization(target_org uuid, invitee_email text, invitee_role text default 'member')
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    new_invite_id uuid;
    existing_role text;
begin
    if not is_org_admin(target_org) then
        raise exception 'only an admin can invite to this organization';
    end if;

    select m.role into existing_role
      from org_member m
      join auth.users u on u.id = m.user_id
     where m.org_id = target_org
       and lower(u.email) = lower(invitee_email);

    if existing_role is not null then
        raise exception '% is already % of this organization. change their role from the members list instead of inviting them again.',
            lower(invitee_email),
            case when existing_role = 'admin' then 'an admin' else 'a member' end;
    end if;

    insert into org_invite (org_id, email, role, invited_by)
    values (target_org, lower(invitee_email), invitee_role, auth.uid())
    on conflict (org_id, lower(email)) where accepted_at is null
    do update set role       = excluded.role,
                  invited_by = excluded.invited_by,
                  created_at = now(),
                  expires_at = now() + interval '14 days'
    returning id into new_invite_id;
    return new_invite_id;
end;
$$;

grant execute on function invite_to_organization(uuid, text, text) to authenticated;

-- ---------------------------------------------------------------------------
-- changing a role, with the one guard that keeps an organisation reachable.
--
-- an organisation with no admin cannot invite anyone, cannot change any role,
-- and cannot make itself an admin again: it is locked, permanently, by a
-- single click. the likeliest way to do it is an admin demoting themselves
-- while being the only one, so that is refused by name rather than left as a
-- trap.
create or replace function set_member_role(target_org uuid, member_user uuid, new_role text)
returns text
language plpgsql
security definer
set search_path = public
as $$
declare
    current_role_of_member text;
    remaining_admins int;
begin
    if not is_org_admin(target_org) then
        raise exception 'only an admin can change roles in this organization';
    end if;

    if new_role not in ('admin', 'member') then
        raise exception 'a role is either admin or member';
    end if;

    select role into current_role_of_member
      from org_member where org_id = target_org and user_id = member_user;

    if current_role_of_member is null then
        raise exception 'that person is not a member of this organization';
    end if;

    if current_role_of_member = 'admin' and new_role <> 'admin' then
        select count(*) into remaining_admins
          from org_member
         where org_id = target_org and role = 'admin' and user_id <> member_user;
        if remaining_admins = 0 then
            raise exception 'this is the only admin. make someone else an admin first, or the organization would be left with nobody who can invite or change roles.';
        end if;
    end if;

    update org_member set role = new_role
     where org_id = target_org and user_id = member_user;
    return new_role;
end;
$$;

grant execute on function set_member_role(uuid, uuid, text) to authenticated;
