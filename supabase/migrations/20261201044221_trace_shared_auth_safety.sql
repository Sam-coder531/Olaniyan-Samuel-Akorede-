-- Shared-Auth safety correction for TRACE.
-- This migration preserves all existing rows. It removes TRACE's project-wide
-- auth.users trigger and disables account deletion that would delete shared Auth
-- identities (and could cascade into records owned by other products).
-- Review the target project and take an appropriate backup before applying.

begin;

drop trigger if exists trace_auth_user_profile on auth.users;
drop function if exists public.create_trace_profile_after_signup();

-- Called on demand by the TRACE client for its current authenticated user;
-- unlike the removed trigger, this does not run for every shared Auth signup.
-- It is scoped to auth.uid() and accepts no target user ID or role.
create or replace function public.ensure_my_trace_profile()
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_user_id uuid := auth.uid();
  v_display_name text;
  v_locale text;
begin
  if v_user_id is null then
    raise exception 'Authentication required.' using errcode = '42501';
  end if;

  insert into public.profiles (id, display_name)
  select u.id, left(coalesce(u.raw_user_meta_data ->> 'display_name', ''), 80)
  from auth.users u
  where u.id = v_user_id
  on conflict (id) do nothing;

  select p.display_name, p.locale
    into v_display_name, v_locale
  from public.profiles p
  where p.id = v_user_id;

  if not found then
    raise exception 'Authenticated account was not found.' using errcode = '42501';
  end if;

  return jsonb_build_object(
    'display_name', v_display_name,
    'locale', v_locale
  );
end;
$$;

-- Never allow a TRACE RPC to delete an identity in shared auth.users. Keep a
-- fail-closed body as defence in depth if a future grant is accidentally added.
create or replace function public.delete_my_account()
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  raise exception 'Self-service deletion is disabled while Auth is shared. Use a reviewed TRACE-only deletion workflow.'
    using errcode = '55000';
end;
$$;

revoke all on function public.ensure_my_trace_profile() from public, anon, authenticated, service_role;
grant execute on function public.ensure_my_trace_profile() to authenticated;
revoke all on function public.delete_my_account() from public, anon, authenticated, service_role;

commit;
