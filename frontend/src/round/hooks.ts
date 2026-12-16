import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { fetchCurrentRound, type Round } from './api'
import { measureOffset } from './clock'

export const roundKey = (comicId: string | undefined) => ['round', comicId] as const

/** While a page is being made, look again every minute so the reader sees it land. */
export const PROCESSING_POLL_MS = 60_000

/** Poll while the pipeline works on the round, or while it is past its close but not yet moved. */
export function roundPollInterval(round: Round | null | undefined, nowMs = Date.now()): number | false {
  if (!round) return false
  if (round.phase === 'processing') return PROCESSING_POLL_MS
  if (round.phase === 'open' && Date.parse(round.closes_at) <= nowMs) return PROCESSING_POLL_MS
  return false
}

/** The comic's current round. Polls while the pipeline works on it. */
export function useCurrentRound(comicId: string | undefined) {
  return useQuery({
    queryKey: roundKey(comicId),
    queryFn: () => fetchCurrentRound(comicId!),
    enabled: !!comicId,
    refetchInterval: (q) => roundPollInterval(q.state.data),
  })
}

/**
 * serverNow - clientNow in ms, from GET /api/time. Falls back to 0 (trust the local clock) while
 * loading or if the API is unreachable: the countdown still works, just without the correction.
 */
export function useServerOffset(enabled = true): number {
  const q = useQuery({
    queryKey: ['serverOffset'],
    queryFn: ({ signal }) => measureOffset(async () => Date.parse((await api.time(signal)).now)),
    enabled,
    staleTime: 10 * 60_000,
    retry: 1,
  })
  return q.data?.offsetMs ?? 0
}
