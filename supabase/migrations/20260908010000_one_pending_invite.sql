-- one pending invite per person per organisation.
--
-- found live, 8 sep 2026: an admin invited the same address thrice - twice as
-- admin, then as member - and all three rows sat pending at once. on sign-in,
-- accept_pending_invites looped over every match and inserted membership with
-- `on conflict do nothing`, so the first row to land won and the other two
-- were discarded without a word. the invitee became an admin on the strength
-- of a stale invite, against the admin's most recent decision.
--
-- three faults in that, and the third is the one that matters:
--   1. the loop had no ordering, so the outcome depended on arbitrary row
--      order. same inputs, different answer - which this codebase does not
--      accept anywhere else.
--   2. the newest invite, the one carrying what the admin actually decided
--      last, could lose to an older one.
--   3. it was silent. nothing recorded that two invitations disagreed.
--
-- the fix removes the ambiguity rather than picking a winner more carefully:
-- an organisation can hold at most ONE pending invite for an address, and
-- re-inviting updates it in place. with one row there is nothing to order and
-- nothing to discard. accepted invites are exempt from the constraint, so the
-- history of who was invited when is kept intact.

-- ---------------------------------------------------------------------------
-- collapse the duplicates that already exist: keep the newest pending invite
-- per (org, email), drop the rest. the newest is the admin's latest intent,
-- which is the whole point of the change.
delete from org_invite stale
 using org_invite newer
 where stale.accepted_at is null
   and newer.accepted_at is null
   and stale.org_id = newer.org_id
   and lower(stale.email) = lower(newer.email)
   and (stale.created_at, stale.id) < (newer.created_at, newer.id);

create unique index if not exists org_invite_one_pending_idx
    on org_invite (org_id, lower(email))
 where accepted_at is null;

-- ---------------------------------------------------------------------------
-- re-inviting updates the pending invite instead of stacking a second one.
--
-- the token is deliberately kept. an admin correcting a role has often
-- already sent the link, and breaking it would be a worse surprise than the
-- role changing under it - the person invited is the same person, and the
-- link resolves to whatever the row now says.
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
-- accepting: deterministic, and an invite may correct a role rather than be
-- thrown away.
--
-- the ordering is belt and braces now that only one pending invite per org
-- can exist, but it costs nothing and the previous version's bug was exactly
-- an unordered loop.
--
-- `do update set role` replaces `do nothing`: if an existing member is
-- invited again as an admin, that is an admin deliberately promoting them,
-- and silently ignoring it was how the old code lost the newest decision.
-- only an admin can create an invite at all, so this cannot raise anyone's
-- own privileges.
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
        where lower(email) = lower(my_email)
          and accepted_at is null
          and expires_at > now()
        order by created_at, id
    loop
        insert into org_member (org_id, user_id, role)
        values (invite.org_id, auth.uid(), invite.role)
        on conflict (org_id, user_id)
        do update set role = excluded.role;

        update org_invite set accepted_at = now() where id = invite.id;
        return next invite.org_id;
    end loop;
    return;
end;
$$;

grant execute on function accept_pending_invites() to authenticated;
