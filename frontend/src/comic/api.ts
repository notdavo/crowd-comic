// Read-only comic queries, straight to Supabase under RLS (anon: visible comics, published
// pages). Columns are always named: the anon role only has column-level grants.
import { getSupabase } from '../lib/supabase'
import { parseBubbles, type Bubble } from './bubbleLayout'

export const ASSET_BUCKET = 'comic-assets'

export interface Comic {
  id: string
  slug: string
  title: string
  premise: string
  status: 'active' | 'completed'
  max_pages: number
}

export interface Panel {
  id: string
  panel_index: number
  image_url: string
  width: number
  height: number
  alt_text: string
  bubbles: Bubble[]
}

export interface Page {
  id: string
  page_number: number
  caption: string | null
  /** A short recap of what happens on the page, for readers. */
  summary: string
  published_at: string | null
  /** The round whose winning idea became this page; null for pages written by hand (page 1). */
  round_id: string | null
  panels: Panel[]
}

export interface PageSummary {
  page_number: number
  caption: string | null
  /** First panel, used as the page's thumbnail; null if the page has no panels. */
  thumb: { image_url: string; width: number; height: number; alt_text: string } | null
}

const COMIC_COLUMNS = 'id, slug, title, premise, status, max_pages'

/** The comic being told now: the newest active one, else the newest completed one. */
export async function fetchCurrentComic(): Promise<Comic | null> {
  const { data, error } = await getSupabase()
    .from('comics')
    .select(COMIC_COLUMNS)
    .in('status', ['active', 'completed'])
    .order('status', { ascending: true }) // enum order: active before completed
    .order('created_at', { ascending: false })
    .limit(1)
    .maybeSingle()
  if (error) throw new Error(error.message)
  return data as Comic | null
}

/** A visible comic by its URL slug (RLS hides drafts and paused comics: they return null). */
export async function fetchComicBySlug(slug: string): Promise<Comic | null> {
  const { data, error } = await getSupabase().from('comics').select(COMIC_COLUMNS).eq('slug', slug).maybeSingle()
  if (error) throw new Error(error.message)
  return data as Comic | null
}

/** Every published page of a comic, oldest first, with its first panel as a thumbnail. */
export async function fetchPageIndex(comicId: string): Promise<PageSummary[]> {
  const sb = getSupabase()
  const { data, error } = await sb
    .from('pages')
    .select('page_number, caption, panels(image_path, width, height, alt_text)')
    .eq('comic_id', comicId)
    .eq('is_published', true)
    .eq('panels.panel_index', 1)
    .order('page_number', { ascending: true })
  if (error) throw new Error(error.message)

  const storage = sb.storage.from(ASSET_BUCKET)
  return data.map((pg) => {
    const p = pg.panels[0]
    return {
      page_number: pg.page_number,
      caption: pg.caption,
      thumb: p
        ? { image_url: storage.getPublicUrl(p.image_path).data.publicUrl, width: p.width, height: p.height, alt_text: p.alt_text }
        : null,
    }
  })
}

/** A published page with its panels; the latest one when `pageNumber` is omitted. */
export async function fetchPage(comicId: string, pageNumber?: number): Promise<Page | null> {
  const sb = getSupabase()
  let q = sb
    .from('pages')
    .select(
      'id, page_number, caption, summary, published_at, round_id, panels(id, panel_index, image_path, width, height, bubbles, alt_text)',
    )
    .eq('comic_id', comicId)
    .eq('is_published', true)
  q = pageNumber === undefined ? q.order('page_number', { ascending: false }) : q.eq('page_number', pageNumber)
  const { data, error } = await q
    .order('panel_index', { referencedTable: 'panels', ascending: true })
    .limit(1)
    .maybeSingle()
  if (error) throw new Error(error.message)
  if (!data) return null

  const storage = sb.storage.from(ASSET_BUCKET)
  return {
    id: data.id,
    page_number: data.page_number,
    caption: data.caption,
    summary: data.summary,
    published_at: data.published_at,
    round_id: data.round_id,
    panels: data.panels.map((p) => ({
      id: p.id,
      panel_index: p.panel_index,
      image_url: storage.getPublicUrl(p.image_path).data.publicUrl,
      width: p.width,
      height: p.height,
      alt_text: p.alt_text,
      bubbles: parseBubbles(p.bubbles),
    })),
  }
}
