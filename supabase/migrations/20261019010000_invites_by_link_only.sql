-- an invite is accepted by opening its link, never by owning a matching address.
--
-- until now every sign-in ran accept_pending_invites(), which joined the caller
-- to any organisation with a pending invite for their email. that is only as
-- safe as the sign-in service's proof that the caller owns the address. with
-- email confirmation off (supabase's default, and how the shared development
-- project ran), anyone could sign up as an invited address without its inbox
-- and be let in - as an admin, if that was the invited role. proven against
-- the shared database on 7 oct 2026 with throwaway accounts.
--
-- now the token is the key as well as the pointer. accept_invite(token) joins
-- the caller only when they hold the link the admin sent AND are signed in as
-- the address it was sent to, with that address confirmed. a stranger who
-- squats an address has no link; someone forwarded a link is the wrong address.
--
-- accept_pending_invites() stays, as a function that accepts nothing. a copy of
-- the app deployed before this migration still calls it on every sign-in, and
-- dropping it would break sign-in there rather than just this one behaviour.

create or replace function accept_invite(invite_token text)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    my_email text;
    confirmed timestamptz;
    invite record;
begin
    if auth.uid() is null or invite_token is null or length(invite_token) > 200 then
        return null;
    end if;

    select email, email_confirmed_at into my_email, confirmed
      from auth.users where id = auth.uid();
    if my_email is null or confirmed is null then
        return null;
    end if;

    select * into invite from org_invite
     where token = invite_token
       and accepted_at is null
       and expires_at > now()
       and lower(email) = lower(my_email)
     for update;
    if not found then
        return null;
    end if;

    insert into org_member (org_id, user_id, role)
    values (invite.org_id, auth.uid(), invite.role)
    on conflict (org_id, user_id)
    do update set role = excluded.role;

    update org_invite set accepted_at = now() where id = invite.id;
    return invite.org_id;
end;
$$;

revoke all on function accept_invite(text) from public, anon;
grant execute on function accept_invite(text) to authenticated;

create or replace function accept_pending_invites()
returns setof uuid
language plpgsql
security definer
set search_path = public
as $$
begin
    -- deliberately accepts nothing: see accept_invite. kept so older app
    -- versions that still call this on sign-in keep signing people in.
    return;
end;
$$;

grant execute on function accept_pending_invites() to authenticated;
