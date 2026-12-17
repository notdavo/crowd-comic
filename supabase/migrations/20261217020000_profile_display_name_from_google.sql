-- V4G (#100): Google sign-ins carry no display_name, but Google puts the person's name in
-- user_metadata.full_name / name. Use the first usable one: the name typed at email sign-up wins,
-- then Google's. Same cleaning as before (2–32 chars, no control characters); Google names longer
-- than 32 characters are cut rather than dropped. Still never makes sign-up fail.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  meta jsonb := coalesce(new.raw_user_meta_data, '{}'::jsonb);
  typed text := btrim(coalesce(meta ->> 'display_name', ''));
  candidate text;
  name text := null;
begin
  if char_length(typed) between 2 and 32 and typed !~ '[[:cntrl:]]' then
    name := typed;
  else
    foreach candidate in array array[meta ->> 'full_name', meta ->> 'name'] loop
      candidate := btrim(left(btrim(coalesce(candidate, '')), 32));
      if char_length(candidate) >= 2 and candidate !~ '[[:cntrl:]]' then
        name := candidate;
        exit;
      end if;
    end loop;
  end if;
  insert into public.profiles (id, display_name) values (new.id, name) on conflict (id) do nothing;
  return new;
end;
$$;

revoke execute on function public.handle_new_user() from public, anon, authenticated;
