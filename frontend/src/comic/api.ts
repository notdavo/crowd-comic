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
  published_at: string | null
  panels: Panel[]
}

/** The comic being told now: the newest active one, else the newest completed one. */
export async function fetchCurrentComic(): Promise<Comic | null> {
  const { data, error } = await getSupabase()
    .from('comics')
    .select('id, slug, title, premise, status, max_pages')
    .in('status', ['active', 'completed'])
    .order('status', { ascending: true }) // enum order: active before completed
    .order('created_at', { ascending: false })
    .limit(1)
    .maybeSingle()
  if (error) throw new Error(error.message)
  return data as Comic | null
}

/** A published page with its panels; the latest one when `pageNumber` is omitted. */
export async function fetchPage(comicId: string, pageNumber?: number): Promise<Page | null> {
  const sb = getSupabase()
  let q = sb
    .from('pages')
    .select(
      'id, page_number, caption, published_at, panels(id, panel_index, image_path, width, height, bubbles, alt_text)',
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
    published_at: data.published_at,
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
