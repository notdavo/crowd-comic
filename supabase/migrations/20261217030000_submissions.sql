-- V5 (#73): one idea per user per round. docs/ARCHITECTURE.md §2.1 (submit flow) and §5.
-- Every write goes through the backend (FastAPI over the pooler as `postgres`). Signed-in users
-- may read their own rows, and only the columns that are theirs to see.

create type public.submission_status as enum ('accepted', 'needs_review', 'rejected');

create table public.submissions (
  id          uuid primary key default gen_random_uuid(),
  round_id    uuid not null references public.rounds (id) on delete cascade,
  user_id     uuid not null references public.profiles (id) on delete cascade,
  body        text not null check (char_length(body) between 1 and 2000),
  body_norm   text not null,                       -- folded form for duplicate detection
  status      public.submission_status not null,
  moderation  jsonb,                               -- category scores + reviewer verdict (V7)
  embedding   extensions.vector(1536),             -- text-embedding-3-small (V9)
  cluster_id  uuid,                                -- fk added with clusters (V9)
  ip_hash     text,                                -- keyed hash, never the raw IP
  created_at  timestamptz not null default now(),
  unique (round_id, user_id)                       -- ★ one idea per user per round
);

-- The same idea, word for word, only once per round (rewording still counts: clustering groups it).
create unique index submissions_round_body_norm on public.submissions (round_id, body_norm);
create index submissions_user_id on public.submissions (user_id);

comment on table public.submissions is
  'Ideas for a round. One per user per round. Written only by the backend.';

alter table public.submissions enable row level security;
revoke all on table public.submissions from anon, authenticated;
-- No inserts/updates for clients. Internals (body_norm, ip_hash, moderation, embedding,
-- cluster_id) are never granted.
grant select (id, round_id, user_id, body, status, created_at)
  on table public.submissions to authenticated;

create policy submissions_own_read on public.submissions
  for select to authenticated
  using (user_id = (select auth.uid()));
