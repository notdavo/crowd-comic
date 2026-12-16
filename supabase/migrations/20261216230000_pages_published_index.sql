-- V2 (#70): page history + deep links. The reader lists a comic's published pages (thumbnail
-- index, prev/next) and opens /c/:slug/p/:n. Both filter on (comic_id, is_published) and
-- order or match on page_number; this partial index serves exactly that and stays small
-- (drafts in progress are left out). RLS is unchanged: pages_public_read already hides
-- unpublished pages and pages of hidden comics (tests: backend/tests/test_comics_db.py).
create index pages_published_by_number
  on public.pages (comic_id, page_number)
  where is_published;
