-- Readers see a short summary under each page (owner request, 2026-12-16). The summary was
-- backend-only narrative context; it is a plain recap of a published page, moderated with the
-- script (V8 pipeline), so it is now readable. RLS still limits reads to published pages of
-- visible comics. Pipeline rule: write it for readers (no prompt notes or spoilers of next pages).
grant select (summary) on table public.pages to anon, authenticated;

comment on column public.pages.summary is
  'Reader-facing recap of the page (<=80 words). Also the narrative context for the next script.';
