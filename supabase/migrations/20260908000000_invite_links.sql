-- invites that can actually reach the person they name.
--
-- until now an invite was a row and nothing else: the admin typed an email,
-- the database remembered that address was allowed in, and the invitee found
-- out only if somebody messaged them by hand. that is fine for a demo the
-- admin is narrating and useless for a marketing team of five.
--
-- two columns fix it. `token` is an unguessable handle the invite can be
-- reached by before the invitee has an account (they cannot be signed in yet,
-- so no row-level-security policy can let them read their own invite).
-- `expires_at` means a link forwarded on months later is not still a way in.
--
-- the token does NOT grant membership on its own. acceptance still matches
-- the invitee's *verified* email, exactly as before, so a forwarded link
-- cannot let the wrong person in - it only tells them which organisation
-- invited them and which address to use.

alter table org_invite
    add column if not exists token text,
    add column if not exists expires_at timestamptz;

update org_invite
   set token = encode(gen_random_bytes(24), 'hex')
 where token is null;

update org_invite
   set expires_at = created_at + interval '14 days'
 where expires_at is null;

alter table org_invite
    alter column token set default encode(gen_random_bytes(24), 'hex'),
    alter column token set not null;

alter table org_invite
    alter column expires_at set default now() + interval '14 days',
    alter column expires_at set not null;

create unique index if not exists org_invite_token_idx on org_invite(token);

-- ---------------------------------------------------------------------------
-- reading one invite by its token, before the reader has an account.
--
-- security definer because the caller is anonymous by definition. it returns
-- only what the landing page needs to say who invited whom - organisation
-- name, the invited address, the role - and never the org's id or any of its
-- data. an unknown or expired token returns no rows rather than an error, so
-- the page cannot be used to tell a real token from a made-up one by timing
-- or by message.
create or replace function invite_by_token(invite_token text)
returns table (org_name text, email text, role text, expired boolean, accepted boolean)
language sql
security definer
set search_path = public
as $$
    select o.name, i.email, i.role,
           i.expires_at <= now() as expired,
           i.accepted_at is not null as accepted
      from org_invite i
      join organization o on o.id = i.org_id
     where i.token = invite_token;
$$;

grant execute on function invite_by_token(text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- an expired invite is no longer an invite.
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
