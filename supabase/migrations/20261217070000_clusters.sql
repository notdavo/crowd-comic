-- V9 (#77): the round closes and the crowd's choice is shown. docs/ARCHITECTURE.md §2.2 and §5.
-- The tick clusters a closed round's accepted ideas and stores the groups here, ranked by how
-- many different people backed each one (rank 1 = the crowd's choice). Readers see the groups of
-- rounds that are no longer open (D8: ideas visible after close); everything else is backend-only.

create table public.clusters (
  id                 uuid primary key default gen_random_uuid(),
  round_id           uuid not null references public.rounds (id) on delete cascade,
  rank               smallint not null check (rank >= 1),
  label              text not null check (char_length(label) between 1 and 120),
  unique_user_count  int not null check (unique_user_count >= 1),
  idea_count         int not null check (idea_count >= unique_user_count),
  representative_ids uuid[] not null default '{}',  -- the ideas nearest the group's centre
  created_at         timestamptz not null default now(),
  unique (round_id, rank)
);

comment on table public.clusters is
  'Groups of similar ideas for a closed round, ranked by unique supporters. Written by the tick.';

alter table public.submissions
  add constraint submissions_cluster_id_fkey foreign key (cluster_id)
  references public.clusters (id) on delete set null;
create index submissions_cluster_id on public.submissions (cluster_id);

alter table public.rounds
  add constraint rounds_winning_cluster_id_fkey foreign key (winning_cluster_id)
  references public.clusters (id) on delete set null;

-- Tick worker lease and retry bookkeeping (backend-only: not granted to clients).
alter table public.rounds
  add column lease_id        uuid,                       -- who holds locked_until
  add column next_attempt_at timestamptz,                -- backoff / budget wait
  add column resume_status   public.round_status;        -- the step a waiting_budget round resumes

-- The tick's "what can I work on" scan.
create index rounds_pipeline on public.rounds (closes_at)
  where status in ('closed', 'reviewing', 'clustering', 'waiting_budget');

alter table public.clusters enable row level security;
revoke all on table public.clusters from anon, authenticated;
grant select (id, round_id, rank, label, unique_user_count, idea_count, created_at)
  on table public.clusters to anon, authenticated;

-- The rounds subquery runs under the caller's RLS (rounds of visible comics only).
create policy clusters_public_read on public.clusters
  for select to anon, authenticated
  using (exists (
    select 1 from public.rounds r where r.id = clusters.round_id and r.status <> 'open'
  ));
