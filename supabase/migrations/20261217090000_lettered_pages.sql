-- New-story test (#12 + #11): a round makes two pages, each page is one lettered image.
--
-- * comics.story_plan: the hidden story plan (the mystery's answer + an outline to the ending).
--   Backend-only, like story_bible: never granted to clients.
-- * rounds.page_count: a round decides pages target_page_number .. + page_count - 1
--   (page A acts out the crowd's choice, page B moves the plan on). Old rounds made one page.
-- * pages.layout: 'panels' (old: separate panel images + SVG bubbles) or 'lettered' (one page
--   image, text lettered by the image model). pages.transcript keeps every panel's description,
--   narration and dialogue for screen readers and the "read as text" view.
-- * round_status 'cancelled': the open round of a comic that was ended by hand.

alter type public.round_status add value if not exists 'cancelled';

alter table public.comics
  add column story_plan jsonb not null default '{}'::jsonb
    check (jsonb_typeof(story_plan) = 'object');

comment on column public.comics.story_plan is
  'Hidden story plan (answer to the mystery, outline, revisions). Backend-only, never shown.';

alter table public.rounds
  add column page_count smallint not null default 1 check (page_count between 1 and 2);

alter table public.pages
  add column layout text not null default 'panels' check (layout in ('panels', 'lettered')),
  add column transcript jsonb not null default '[]'::jsonb
    check (jsonb_typeof(transcript) = 'array');

comment on column public.pages.transcript is
  'Lettered pages: [{panel, description, lines: [{kind, speaker?, text}]}], for alt text.';

-- A round can now publish two pages.
drop index public.pages_one_per_round;

grant select (layout, transcript) on table public.pages to anon, authenticated;
grant select (page_count) on table public.rounds to anon, authenticated;

-- The public view gains page_count; a cancelled round reads as finished.
create or replace view public.public_rounds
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
    when r.status::text in ('published', 'cancelled') then 'completed'
    else 'processing'
  end as phase,
  r.page_count
from public.rounds r;

comment on view public.public_rounds is
  'Public round info for the countdown. phase: open | processing | completed. '
  'The round decides pages target_page_number .. target_page_number + page_count - 1.';
