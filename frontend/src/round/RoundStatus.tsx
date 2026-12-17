import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'
import { Countdown } from './Countdown'
import { roundKey, useCurrentRound, useServerOffset } from './hooks'

export const RECHECK_AFTER_CLOSE_MS = 30_000

const box = 'rounded-xl border-2 border-stone-900 bg-amber-50 px-4 py-3 shadow-[4px_4px_0_0_#1c1917]'

const closeTimeFormat = new Intl.DateTimeFormat(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })

/**
 * Where the comic's next page stands: ideas being collected (with a live countdown), the page
 * being made, or nothing left to make. Renders nothing until there is a round to talk about.
 */
export function RoundStatus({ comicId, comicStatus }: { comicId: string; comicStatus: 'active' | 'completed' }) {
  const round = useCurrentRound(comicId)
  const isOpen = round.data?.phase === 'open'
  const offsetMs = useServerOffset(isOpen)
  const qc = useQueryClient()
  // The countdown reaching zero is the reader's cue that the round closed, before the DB says so.
  const [elapsedRound, setElapsedRound] = useState<string | null>(null)
  const roundId = round.data?.id
  const onElapsed = useCallback(() => setElapsedRound(roundId ?? null), [roundId])

  // The tick (every 10 min) moves a closed round on; look again shortly after the close.
  useEffect(() => {
    if (!elapsedRound) return
    const id = setTimeout(() => void qc.invalidateQueries({ queryKey: roundKey(comicId) }), RECHECK_AFTER_CLOSE_MS)
    return () => clearTimeout(id)
  }, [qc, comicId, elapsedRound])

  if (round.isPending || round.isError) return null
  const r = round.data
  if (!r) return null

  const n = r.target_page_number
  if (r.phase === 'open' && elapsedRound !== r.id) {
    const closesAtMs = Date.parse(r.closes_at)
    return (
      <section aria-label="Current round" className={box} data-testid="round-status" data-phase="open">
        <p className="text-sm font-semibold text-stone-700">Ideas for page {n} close in</p>
        <Countdown closesAtMs={closesAtMs} offsetMs={offsetMs} onElapsed={onElapsed} />
        <p className="text-xs text-stone-600">
          at <time dateTime={r.closes_at}>{closeTimeFormat.format(closesAtMs)}</time> your time. Then the idea that the
          most people suggested becomes the next page.
        </p>
      </section>
    )
  }

  if (r.phase === 'completed') {
    return comicStatus === 'completed' ? (
      <section aria-label="Current round" className={box} data-testid="round-status" data-phase="completed">
        <p className="font-semibold">This comic is complete.</p>
      </section>
    ) : null // published, and the next round isn't open yet: nothing useful to say
  }

  // processing, or an open round whose countdown just hit zero
  const delayed = r.status === 'waiting_budget'
  return (
    <section aria-label="Current round" className={box} data-testid="round-status" data-phase="processing">
      <p role="status" className="font-semibold">
        {delayed ? `Page ${n} is delayed.` : `Round closed. Page ${n} is being made.`}
      </p>
      <p className="text-xs text-stone-600">
        {delayed
          ? "Today's AI budget is used up; it will be drawn as soon as it resets."
          : 'The ideas are in. The AI is writing and drawing the most suggested one now.'}
      </p>
    </section>
  )
}
