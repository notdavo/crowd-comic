-- V10 (#78): the crowd's choice becomes a published page. docs/ARCHITECTURE.md §2.2.
-- scripting → illustrating → publishing. The script is stored on the round (`rounds.script`,
-- added in V3); panel art progress and attempt counters are backend-only bookkeeping here.

alter table public.rounds
  add column script_attempts smallint not null default 0 check (script_attempts >= 0),
  -- {"1": {"path": ..., "mime": ..., "width": ..., "height": ..., "attempts": n}, ...}
  add column panel_art jsonb not null default '{}'::jsonb
    check (jsonb_typeof(panel_art) = 'object');

comment on column public.rounds.panel_art is
  'Per-panel image progress for the illustrating step (path once drawn, attempts). Backend-only.';

-- The tick's "what can I work on" scan now covers the new steps.
drop index public.rounds_pipeline;
create index rounds_pipeline on public.rounds (closes_at)
  where status in ('closed', 'reviewing', 'clustering', 'scripting', 'illustrating',
                   'publishing', 'waiting_budget');

-- A round produces at most one page: publishing twice can't make a second one.
create unique index pages_one_per_round on public.pages (round_id) where round_id is not null;

-- Readers see which round made a page, to show the crowd's choice under it.
grant select (round_id) on table public.pages to anon, authenticated;
