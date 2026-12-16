-- V1 (#69): profiles, comics, characters, pages, panels + the comic-assets Storage bucket.
-- docs/ARCHITECTURE.md §5. Reads by anon/authenticated go straight through the Data API under
-- RLS; every write goes through the backend (postgres role over the pooler, bypasses RLS).
--
-- Column-level grants: clients only see the columns the reader needs. Internal fields
-- (story_bible, style_guide, budget, page summaries) stay backend-only. Clients must name
-- columns in their selects (`select=*` is refused).

create type public.comic_status as enum ('draft', 'active', 'paused', 'completed');
create type public.user_role as enum ('user', 'admin');

-- ---------------------------------------------------------------------------------------------
-- profiles: one row per auth user, created by trigger.
create table public.profiles (
  id           uuid primary key references auth.users (id) on delete cascade,
  display_name text check (char_length(display_name) between 2 and 32),
  role         public.user_role not null default 'user',
  is_banned    boolean not null default false,
  created_at   timestamptz not null default now()
);

alter table public.profiles enable row level security;
revoke all on table public.profiles from anon, authenticated;
grant select on table public.profiles to authenticated;
grant update (display_name) on table public.profiles to authenticated;

create policy profiles_select_own on public.profiles
  for select to authenticated using (id = (select auth.uid()));
create policy profiles_update_own on public.profiles
  for update to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id) values (new.id) on conflict (id) do nothing;
  return new;
end;
$$;

-- Trigger-only: not callable through the Data API (/rpc).
revoke execute on function public.handle_new_user() from public, anon, authenticated;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------------------------
-- comics
create table public.comics (
  id             uuid primary key default gen_random_uuid(),
  slug           text unique not null check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  title          text not null check (char_length(title) between 1 and 120),
  premise        text not null,
  story_bible    jsonb not null default '{}'::jsonb,   -- tone, setting, rules (backend-only)
  style_guide    text not null,                         -- image style preamble (backend-only)
  status         public.comic_status not null default 'draft',
  max_pages      smallint not null default 10 check (max_pages between 1 and 50),
  round_duration interval not null default '24 hours',
  budget_usd     numeric(10, 4) not null default 8 check (budget_usd >= 0),
  created_at     timestamptz not null default now()
);

alter table public.comics enable row level security;
revoke all on table public.comics from anon, authenticated;
grant select (id, slug, title, premise, status, max_pages, created_at)
  on table public.comics to anon, authenticated;

create policy comics_public_read on public.comics
  for select to anon, authenticated
  using (status in ('active', 'completed'));

-- ---------------------------------------------------------------------------------------------
-- characters (backend-only for now: prompts + reference sheet)
create table public.characters (
  id                   uuid primary key default gen_random_uuid(),
  comic_id             uuid not null references public.comics (id) on delete cascade,
  name                 text not null,
  personality          text,
  visual_descriptor    text not null,          -- repeated verbatim in every panel prompt
  reference_image_path text,                   -- path in the comic-assets bucket
  unique (comic_id, name)
);

alter table public.characters enable row level security;
revoke all on table public.characters from anon, authenticated;

-- ---------------------------------------------------------------------------------------------
-- pages
create table public.pages (
  id           uuid primary key default gen_random_uuid(),
  comic_id     uuid not null references public.comics (id) on delete cascade,
  page_number  smallint not null check (page_number >= 1),
  round_id     uuid,                            -- fk to rounds added with that table (V3+)
  caption      text,
  summary      text not null,                   -- ≤80 words, narrative context (backend-only)
  is_published boolean not null default false,
  published_at timestamptz,
  unique (comic_id, page_number),               -- no duplicate pages
  check (not is_published or published_at is not null)
);

alter table public.pages enable row level security;
revoke all on table public.pages from anon, authenticated;
grant select (id, comic_id, page_number, caption, is_published, published_at)
  on table public.pages to anon, authenticated;

-- The comics subquery runs under the caller's RLS, so hidden comics hide their pages too.
create policy pages_public_read on public.pages
  for select to anon, authenticated
  using (
    is_published
    and exists (select 1 from public.comics c where c.id = pages.comic_id)
  );

-- ---------------------------------------------------------------------------------------------
-- panels
create table public.panels (
  id          uuid primary key default gen_random_uuid(),
  page_id     uuid not null references public.pages (id) on delete cascade,
  panel_index smallint not null check (panel_index between 1 and 6),
  image_path  text not null,                    -- path in the comic-assets bucket
  width       int not null check (width > 0),
  height      int not null check (height > 0),
  bubbles     jsonb not null default '[]'::jsonb  -- [{speaker, text, kind, anchor_x}]
                check (jsonb_typeof(bubbles) = 'array'),
  alt_text    text not null check (char_length(alt_text) > 0),
  unique (page_id, panel_index)
);

alter table public.panels enable row level security;
revoke all on table public.panels from anon, authenticated;
grant select on table public.panels to anon, authenticated;

-- The pages subquery applies the pages policy: published page of a visible comic.
create policy panels_public_read on public.panels
  for select to anon, authenticated
  using (exists (select 1 from public.pages p where p.id = panels.page_id));

-- ---------------------------------------------------------------------------------------------
-- Storage: public-read bucket for panel images and reference sheets. No storage.objects
-- policies: public buckets serve objects by URL without RLS, and only the service role
-- (backend / seed script) writes. Paths are deterministic: comics/<slug>/...
-- Guarded because CI's Postgres-only stack may lack the Storage API's columns.
do $$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'storage' and table_name = 'buckets' and column_name = 'allowed_mime_types'
  ) then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('comic-assets', 'comic-assets', true, 5242880,
            array['image/png', 'image/webp', 'image/jpeg'])
    on conflict (id) do update
      set public = excluded.public,
          file_size_limit = excluded.file_size_limit,
          allowed_mime_types = excluded.allowed_mime_types;
  end if;
end;
$$;
