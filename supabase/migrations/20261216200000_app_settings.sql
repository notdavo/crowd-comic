-- Runtime-tunable settings (docs/ARCHITECTURE.md §5, §6.2). Admin-editable later (slice V8+).
-- Backend-only: the API reads them over the pooler as `postgres` and exposes a safe subset at
-- GET /api/config. RLS on with no policies and no grants, so anon/authenticated see nothing.

create table public.app_settings (
  key        text primary key check (key ~ '^[a-z][a-z0-9_]*$'),
  value      jsonb not null,
  updated_at timestamptz not null default now()
);

comment on table public.app_settings is
  'Runtime settings (key -> jsonb). Backend-only; public subset served by GET /api/config.';

alter table public.app_settings enable row level security;
revoke all on table public.app_settings from anon, authenticated;

create or replace function public.touch_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create trigger app_settings_touch_updated_at
  before update on public.app_settings
  for each row execute function public.touch_updated_at();

-- Trigger-only helper: not callable through the Data API (/rpc).
revoke execute on function public.touch_updated_at() from public, anon, authenticated;

insert into public.app_settings (key, value) values
  ('ai_enabled',                   'true'::jsonb),
  ('tick_enabled',                 'true'::jsonb),
  ('daily_budget_usd',             '1.0'::jsonb),
  ('comic_budget_usd',             '8.0'::jsonb),
  ('max_idea_chars',               '280'::jsonb),
  ('max_script_attempts',          '2'::jsonb),
  ('max_image_attempts_per_panel', '2'::jsonb)
on conflict (key) do nothing;
