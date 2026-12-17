import { useMyIdea } from '../idea/hooks'
import type { CrowdGroup } from './api'
import { useCrowdChoice, useCurrentRound } from './hooks'

const box = 'rounded-xl border-2 border-stone-900 bg-white px-4 py-3 shadow-[4px_4px_0_0_#1c1917]'

function people(n: number): string {
  return `${n} ${n === 1 ? 'person' : 'people'}`
}

function YourIdea({ roundId, groups }: { roundId: string; groups: CrowdGroup[] }) {
  const mine = useMyIdea(roundId)
  const rank = mine.data?.cluster_rank
  if (!rank) return null
  if (rank === 1) {
    return (
      <p className="rounded-md bg-emerald-100 px-2 py-1 text-sm font-semibold text-emerald-900" data-testid="your-idea-won">
        Your idea was in the winning group!
      </p>
    )
  }
  const group = groups.find((g) => g.rank === rank)
  return group ? (
    <p className="text-sm text-stone-700" data-testid="your-idea-group">
      Your idea was in “{group.label}”.
    </p>
  ) : null
}

/**
 * What the crowd chose for the next page, shown once the round has closed and the ideas are
 * grouped: the most suggested direction, how many people backed it, and the runner-ups.
 */
export function CrowdChoice({ comicId }: { comicId: string }) {
  const round = useCurrentRound(comicId)
  const r = round.data
  const processing = r?.phase === 'processing'
  const choice = useCrowdChoice(processing ? r.id : undefined, r?.status)
  if (!r || !processing || !choice.data || choice.data.length === 0) return null

  const [winner, ...others] = choice.data
  return (
    <section aria-label="The crowd's choice" className={`${box} flex flex-col gap-2`} data-testid="crowd-choice">
      <p className="text-xs font-bold tracking-wide text-stone-500 uppercase">The crowd chose</p>
      <p className="text-xl font-black" data-testid="crowd-choice-label">
        {winner.label}
      </p>
      <p className="text-sm text-stone-700" data-testid="crowd-choice-count">
        {people(winner.unique_user_count)} suggested this. It happens on page {r.target_page_number}
        {r.page_count > 1 ? `, and the story moves on in page ${r.target_page_number + 1}` : ''}.
      </p>
      <YourIdea roundId={r.id} groups={choice.data} />
      {others.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-stone-500">Also suggested</p>
          <ol className="list-inside list-decimal text-sm text-stone-700" start={2} data-testid="crowd-runner-ups">
            {others.map((g) => (
              <li key={g.rank}>
                {g.label} <span className="text-stone-500">· {people(g.unique_user_count)}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}

/** Under a published page: the crowd's choice that it was made from. */
export function PageOrigin({ roundId }: { roundId: string }) {
  const choice = useCrowdChoice(roundId, 'published')
  const winner = choice.data?.[0]
  if (!winner) return null
  return (
    <p className="text-sm text-stone-700" data-testid="page-origin">
      <span className="font-semibold">The crowd chose:</span> {winner.label}{' '}
      <span className="text-stone-500">· {people(winner.unique_user_count)} suggested it</span>
    </p>
  )
}
