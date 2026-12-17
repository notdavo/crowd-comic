// The current round of a comic, read straight from Supabase through the public_rounds view
// (RLS: rounds of visible comics only; pipeline internals are not granted).
import { getSupabase } from '../lib/supabase'

export type RoundPhase = 'open' | 'processing' | 'completed'

export interface Round {
  id: string
  target_page_number: number
  /** Pages this round makes: the crowd's idea happens on the first, the story moves on in the next. */
  page_count: number
  opens_at: string
  closes_at: string
  /** The pipeline's detailed state, e.g. 'scripting' or 'waiting_budget'. */
  status: string
  phase: RoundPhase
}

const PHASES: readonly string[] = ['open', 'processing', 'completed'] satisfies RoundPhase[]

/** The comic's newest round (the one deciding its next page), or null if it has none. */
export async function fetchCurrentRound(comicId: string): Promise<Round | null> {
  const { data, error } = await getSupabase()
    .from('public_rounds')
    .select('id, target_page_number, page_count, opens_at, closes_at, status, phase')
    .eq('comic_id', comicId)
    .order('target_page_number', { ascending: false })
    .limit(1)
    .maybeSingle()
  if (error) throw new Error(error.message)
  if (!data) return null
  // View columns are typed nullable; the table's NOT NULLs guarantee them.
  const { id, target_page_number, page_count, opens_at, closes_at, status, phase } = data
  if (!id || target_page_number === null || !opens_at || !closes_at || !status || !phase || !PHASES.includes(phase)) {
    throw new Error('Malformed round row')
  }
  return { id, target_page_number, page_count: page_count ?? 1, opens_at, closes_at, status, phase: phase as RoundPhase }
}

/** One group of similar ideas for a closed round (rank 1 = the crowd's choice). */
export interface CrowdGroup {
  rank: number
  label: string
  unique_user_count: number
  idea_count: number
}

/**
 * The winner and two runner-ups for a round, best first. RLS only shows groups of rounds that are
 * no longer open, so this is empty until the tick has grouped the ideas.
 */
export async function fetchCrowdChoice(roundId: string): Promise<CrowdGroup[]> {
  const { data, error } = await getSupabase()
    .from('clusters')
    .select('rank, label, unique_user_count, idea_count')
    .eq('round_id', roundId)
    .order('rank', { ascending: true })
    .limit(3)
  if (error) throw new Error(error.message)
  return data
}
