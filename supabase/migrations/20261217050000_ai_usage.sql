-- V6 (#74): AI cost guard. docs/ARCHITECTURE.md §5 (ai_usage, budget reservation) and §6.2.
-- Every AI call reserves its worst-case cost here first, then settles the real cost (or releases
-- the reservation if the provider surely did not bill). Reservations are serialized by one
-- advisory lock, so two concurrent steps can never overspend together. Backend-only: RLS on,
-- no grants, functions not executable by anon/authenticated.

create type public.usage_status as enum ('reserved', 'settled', 'released');

create table public.ai_usage (
  id            bigint generated always as identity primary key,
  created_at    timestamptz not null default now(),
  usage_date    date not null default (now() at time zone 'utc')::date,
  comic_id      uuid references public.comics (id) on delete set null,
  round_id      uuid references public.rounds (id) on delete set null,
  task          text not null check (task ~ '^[a-z][a-z0-9_]*$'),
  provider      text not null,
  model         text not null,
  status        public.usage_status not null default 'reserved',
  reserved_usd  numeric(10, 5) not null default 0 check (reserved_usd >= 0),
  cost_usd      numeric(10, 5) check (cost_usd >= 0),          -- set on settle
  input_tokens  int check (input_tokens >= 0),
  output_tokens int check (output_tokens >= 0),
  images        int check (images >= 0),
  latency_ms    int check (latency_ms >= 0),
  request_id    text,
  error         text,
  settled_at    timestamptz,
  check ((status = 'settled') = (cost_usd is not null))
);

comment on table public.ai_usage is
  'AI cost ledger + budget reservations (V6). Backend-only. Spent = coalesce(cost, reserved) '
  'of every row that is not released.';

create index ai_usage_day on public.ai_usage (usage_date);
create index ai_usage_comic on public.ai_usage (comic_id);
create index ai_usage_open on public.ai_usage (created_at) where status = 'reserved';

alter table public.ai_usage enable row level security;
revoke all on table public.ai_usage from anon, authenticated;

-- ---------------------------------------------------------------------------------------------
-- Reserve: refuse (raise) unless AI is enabled and the estimate fits today's and the comic's
-- budget. Error messages are stable codes: ai_disabled, daily_budget_exhausted,
-- comic_budget_exhausted. An open reservation always counts at its estimate. Stale ones
-- (> 15 min, the call never reported back) are closed as settled at that estimate, since the
-- provider may have billed: never undercount. (A refusal rolls the cleanup back; harmless, the
-- rows count the same either way.)
create or replace function public.reserve_budget(
  p_task     text,
  p_provider text,
  p_model    text,
  p_estimate numeric,
  p_comic_id uuid default null,
  p_round_id uuid default null
) returns bigint
language plpgsql
set search_path = ''
as $$
declare
  v_today   date := (now() at time zone 'utc')::date;
  v_enabled boolean;
  v_limit   numeric;
  v_used    numeric;
  v_id      bigint;
begin
  if p_estimate is null or p_estimate < 0 then
    raise exception 'bad_estimate' using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(hashtext('crowdcomic.budget'));

  update public.ai_usage
     set status = 'settled', cost_usd = reserved_usd, settled_at = now(), error = 'stale'
   where status = 'reserved' and created_at < now() - interval '15 minutes';

  select coalesce((select value from public.app_settings where key = 'ai_enabled')::text::boolean,
                  false)
    into v_enabled;
  if not v_enabled then
    raise exception 'ai_disabled';
  end if;

  select coalesce((select (value::text)::numeric from public.app_settings
                    where key = 'daily_budget_usd'), 0)
    into v_limit;
  select coalesce(sum(coalesce(cost_usd, reserved_usd)), 0) into v_used
    from public.ai_usage where usage_date = v_today and status <> 'released';
  if v_used + p_estimate > v_limit then
    raise exception 'daily_budget_exhausted';
  end if;

  if p_comic_id is not null then
    select budget_usd into v_limit from public.comics where id = p_comic_id;
    if v_limit is null then
      raise exception 'comic_not_found' using errcode = '22023';
    end if;
    select coalesce(sum(coalesce(cost_usd, reserved_usd)), 0) into v_used
      from public.ai_usage where comic_id = p_comic_id and status <> 'released';
    if v_used + p_estimate > v_limit then
      raise exception 'comic_budget_exhausted';
    end if;
  end if;

  insert into public.ai_usage (usage_date, comic_id, round_id, task, provider, model, status,
                               reserved_usd)
  values (v_today, p_comic_id, p_round_id, p_task, p_provider, p_model, 'reserved', p_estimate)
  returning id into v_id;
  return v_id;
end;
$$;

-- Settle: record the real cost. Also accepts a row the cleanup already counted as stale (a slow
-- call that did report back), replacing the estimate with the real figure.
create or replace function public.settle_usage(
  p_id            bigint,
  p_cost          numeric,
  p_input_tokens  int default null,
  p_output_tokens int default null,
  p_images        int default null,
  p_latency_ms    int default null,
  p_request_id    text default null,
  p_error         text default null
) returns boolean
language sql
set search_path = ''
as $$
  update public.ai_usage
     set status = 'settled', cost_usd = p_cost, input_tokens = p_input_tokens,
         output_tokens = p_output_tokens, images = p_images, latency_ms = p_latency_ms,
         request_id = p_request_id, error = p_error, settled_at = now()
   where id = p_id and (status = 'reserved' or (status = 'settled' and error = 'stale'))
  returning true;
$$;

-- Release: the provider surely did not bill (e.g. refused before generating). Only an open
-- reservation can be released; a stale one stays counted.
create or replace function public.release_usage(p_id bigint, p_error text default null)
returns boolean
language sql
set search_path = ''
as $$
  update public.ai_usage
     set status = 'released', error = p_error, settled_at = now()
   where id = p_id and status = 'reserved'
  returning true;
$$;

-- What the public status needs: the kill switch, today's spend vs limit, and the active comic's
-- spend vs its budget (null when no comic is active).
create or replace function public.ai_budget_state()
returns table (
  ai_enabled  boolean,
  daily_limit numeric,
  daily_used  numeric,
  comic_id    uuid,
  comic_limit numeric,
  comic_used  numeric
)
language sql
stable
set search_path = ''
as $$
  with c as (
    select id, budget_usd from public.comics
     where status = 'active' order by created_at desc limit 1
  )
  select
    coalesce((select (value::text)::boolean from public.app_settings where key = 'ai_enabled'),
             false),
    coalesce((select (value::text)::numeric from public.app_settings
               where key = 'daily_budget_usd'), 0),
    (select coalesce(sum(coalesce(u.cost_usd, u.reserved_usd)), 0) from public.ai_usage u
      where u.usage_date = (now() at time zone 'utc')::date and u.status <> 'released'),
    (select id from c),
    (select budget_usd from c),
    (select coalesce(sum(coalesce(u.cost_usd, u.reserved_usd)), 0) from public.ai_usage u
      where u.comic_id = (select id from c) and u.status <> 'released');
$$;

revoke execute on function public.reserve_budget(text, text, text, numeric, uuid, uuid)
  from public, anon, authenticated;
revoke execute on function public.settle_usage(bigint, numeric, int, int, int, int, text, text)
  from public, anon, authenticated;
revoke execute on function public.release_usage(bigint, text) from public, anon, authenticated;
revoke execute on function public.ai_budget_state() from public, anon, authenticated;
