-- V3 (#71): participation rounds. docs/ARCHITECTURE.md §2.2 (state machine) and §5.
-- The `rounds` table is the pipeline's job queue: one row per page the crowd is deciding.
-- Clients read a public subset through the `public_rounds` view (security_invoker, so the
-- caller's grants and RLS apply); every write goes through the backend.

create type public.round_status as enum (
  'open', 'closed', 'reviewing', 'clustering', 'scripting', 'illustrating', 'publishing',
  'published', 'no_ideas', 'waiting_budget', 'failed'
);

create table public.rounds (
  id                 uuid primary key default gen_random_uuid(),
  comic_id           uuid not null references public.comics (id) on delete cascade,
  target_page_number smallint not null check (target_page_number >= 1),
  opens_at           timestamptz not null default now(),
  closes_at          timestamptz not null,
  status             public.round_status not null default 'open',
  attempts           smallint not null default 0 check (attempts >= 0),
  locked_until       timestamptz,                  -- lease for the tick worker
  last_error         text,
  winning_cluster_id uuid,                         -- fk added with clusters (V9)
  script             jsonb,                        -- validated narrative output
  updated_at         timestamptz not null default now(),
  unique (comic_id, target_page_number),           -- one round per page
  check (closes_at > opens_at)
);

-- At most one open round per comic.
create unique index one_open_round_per_comic on public.rounds (comic_id) where status = 'open';
-- The tick's "what is due" scan.
create index rounds_due on public.rounds (status, closes_at);

create trigger rounds_touch_updated_at
  before update on public.rounds
  for each row execute function public.touch_updated_at();

-- A published page points at the round that produced it (null for the seeded page 1).
alter table public.pages
  add constraint pages_round_id_fkey foreign key (round_id) references public.rounds (id)
  on delete set null;
create index pages_round_id on public.pages (round_id);

alter table public.rounds enable row level security;
revoke all on table public.rounds from anon, authenticated;
-- Public columns only: pipeline internals (attempts, lease, errors, script) stay backend-only.
grant select (id, comic_id, target_page_number, opens_at, closes_at, status)
  on table public.rounds to anon, authenticated;

-- The comics subquery runs under the caller's RLS: rounds of hidden comics stay hidden.
create policy rounds_public_read on public.rounds
  for select to anon, authenticated
  using (exists (select 1 from public.comics c where c.id = rounds.comic_id));

-- What the reader needs, with the pipeline's many states folded into three phases.
create view public.public_rounds
with (security_invoker = true)
as
select
  r.id,
  r.comic_id,
  r.target_page_number,
  r.opens_at,
  r.closes_at,
  r.status,
  case
    when r.status = 'open' then 'open'
    when r.status = 'published' then 'completed'
    else 'processing'
  end as phase
from public.rounds r;

comment on view public.public_rounds is
  'Public round info for the countdown. phase: open | processing | completed.';

revoke all on table public.public_rounds from anon, authenticated;
grant select on table public.public_rounds to anon, authenticated;
