-- V4 (#72): take the display name chosen at sign-up (auth user_metadata.display_name) into the
-- profile. The metadata is user-controlled, so it is cleaned here and dropped (null) when it does
-- not fit: a bad value must never make sign-up fail. Names can be changed later via PATCH /api/me.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  name text := btrim(coalesce(new.raw_user_meta_data ->> 'display_name', ''));
begin
  if char_length(name) not between 2 and 32 or name ~ '[[:cntrl:]]' then
    name := null;
  end if;
  insert into public.profiles (id, display_name) values (new.id, name) on conflict (id) do nothing;
  return new;
end;
$$;

revoke execute on function public.handle_new_user() from public, anon, authenticated;

-- Same rule for names set through the API, enforced by the DB too.
alter table public.profiles
  add constraint profiles_display_name_no_control check (display_name !~ '[[:cntrl:]]');
