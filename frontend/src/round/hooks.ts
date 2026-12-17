import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '../lib/api'
import { fetchCrowdChoice, fetchCurrentRound, type Round } from './api'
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

export const crowdChoiceKey = (roundId: string | undefined, status: string | undefined) =>
  ['crowdChoice', roundId, status] as const

/**
 * The top groups of ideas for a round. Keyed on the round's status too, so the reader looks again
 * when the pipeline moves on (the groups appear once clustering is done).
 */
export function useCrowdChoice(roundId: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: crowdChoiceKey(roundId, status),
    queryFn: () => fetchCrowdChoice(roundId!),
    enabled: !!roundId,
    staleTime: 5 * 60_000,
  })
}

/**
 * When the round the reader was watching stops processing (its page was published, so a newer
 * round took its place or it completed), reload the pages: the new page appears without a reload.
 */
export function useRefreshOnPublish(comicId: string | undefined, round: Round | null | undefined) {
  const qc = useQueryClient()
  const prev = useRef<Round | null | undefined>(undefined)
  useEffect(() => {
    const before = prev.current
    prev.current = round
    if (!comicId || !round || before?.phase !== 'processing') return
    if (round.id === before.id && round.phase === 'processing') return
    void qc.invalidateQueries({ queryKey: ['page', comicId] })
    void qc.invalidateQueries({ queryKey: ['pageIndex', comicId] })
    void qc.invalidateQueries({ queryKey: ['comic'] }) // the last page completes the comic
  }, [qc, comicId, round])
}
