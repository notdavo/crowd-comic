-- V7 (#75): moderated submissions. docs/ARCHITECTURE.md §2.1 (submit flow) and D6.
-- A rejected idea is kept (status 'rejected', with its moderation verdict) but no longer holds the
-- user's slot or the idea's words: the one-per-user and same-words rules now apply only to ideas
-- that are still in play. The API caps rejections at 3 per user per round (D6), after which the
-- slot counts as used. RLS and grants are unchanged (moderation/moderated_at stay backend-only).

alter table public.submissions drop constraint submissions_round_id_user_id_key;
create unique index submissions_one_live_per_user
  on public.submissions (round_id, user_id) where status <> 'rejected';

drop index public.submissions_round_body_norm;
create unique index submissions_round_body_norm
  on public.submissions (round_id, body_norm) where status <> 'rejected';

-- When the first-pass moderation verdict was recorded. Null on a needs_review idea means
-- moderation could not run yet (AI paused, budget exhausted, provider error): it is retried later.
alter table public.submissions add column moderated_at timestamptz;

create index submissions_pending_moderation
  on public.submissions (created_at) where status = 'needs_review' and moderated_at is null;

comment on column public.submissions.moderation is
  'First-pass verdict: {decision, reason, triggers, scores, flagged} or {pending: why}. '
  'Backend-only.';
