import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router'
import { useAuth } from '../auth/context'
import { signInPath } from '../auth/hooks'
import { api, ApiError, type Submission } from '../lib/api'
import { useCurrentRound, useServerOffset } from '../round/hooks'
import { useMyIdea, useSubmitIdea } from './hooks'
import { ideaLength, MIN_IDEA_CHARS } from './length'

const box = 'rounded-xl border-2 border-stone-900 bg-white px-4 py-3 shadow-[4px_4px_0_0_#1c1917]'
const button =
  'rounded-full border-2 border-stone-900 bg-amber-300 px-4 py-1.5 text-sm font-bold hover:bg-amber-200 disabled:cursor-not-allowed disabled:opacity-50'

function errorText(err: unknown): string {
  if (err instanceof ApiError) return err.message
  return 'Couldn’t reach the server. Check your connection and try again.'
}

/** True once the round's close time has passed on the (server-corrected) clock. */
function useClosed(closesAt: string | undefined, offsetMs: number): boolean {
  const [closedFor, setClosedFor] = useState<string | null>(null)
  useEffect(() => {
    if (!closesAt) return
    const ms = Date.parse(closesAt) - (Date.now() + offsetMs)
    // setTimeout caps at ~24.8 days; rounds are a day long.
    const id = setTimeout(() => setClosedFor(closesAt), Math.max(0, Math.min(ms, 2 ** 31 - 1)))
    return () => clearTimeout(id)
  }, [closesAt, offsetMs])
  return !!closesAt && closedFor === closesAt
}

/**
 * The one idea a person can send for the comic's next page. Visitors see it locked with a sign-in
 * link; people who already sent theirs see it; everyone else gets the form with a live counter.
 * Shown only while the round is open.
 */
export function IdeaForm({ comicId }: { comicId: string }) {
  const round = useCurrentRound(comicId)
  const r = round.data
  const isOpen = r?.phase === 'open'
  const offsetMs = useServerOffset(isOpen)
  const closed = useClosed(isOpen ? r.closes_at : undefined, offsetMs)
  if (!r || !isOpen || closed) return null
  return <IdeaBox roundId={r.id} pageNumber={r.target_page_number} />
}

function IdeaBox({ roundId, pageNumber }: { roundId: string; pageNumber: number }) {
  const { client, loading, session } = useAuth()
  const location = useLocation()
  const mine = useMyIdea(roundId)
  const labelId = useId()

  if (!client || loading) return null

  if (!session) {
    return (
      <section aria-labelledby={labelId} className={box} data-testid="idea-form" data-state="locked">
        <h3 id={labelId} className="font-bold">
          What should happen on page {pageNumber}?
        </h3>
        <textarea
          disabled
          aria-label="Your idea"
          placeholder="Sign in to suggest an idea…"
          rows={2}
          className="mt-2 w-full resize-none rounded-lg border-2 border-stone-300 bg-stone-100 px-3 py-2 text-sm"
        />
        <p className="mt-2 flex flex-wrap items-center gap-3 text-sm text-stone-600">
          <Link to={signInPath(location.pathname)} className={button}>
            Sign in to suggest an idea
          </Link>
          One idea per person per round.
        </p>
      </section>
    )
  }

  if (mine.isPending) {
    return (
      <section className={box} data-testid="idea-form" data-state="loading" aria-busy="true">
        <p className="text-sm text-stone-600">Checking for your idea…</p>
      </section>
    )
  }

  if (mine.isError) {
    const forbidden = mine.error instanceof ApiError && mine.error.status === 403
    return (
      <section className={box} data-testid="idea-form" data-state="error">
        <p role="alert" className="text-sm font-semibold text-rose-700">
          {forbidden && mine.error.message === 'email not confirmed'
            ? 'Confirm your email address to suggest ideas.'
            : forbidden
              ? 'This account can’t suggest ideas.'
              : 'Couldn’t check whether you’ve sent an idea yet.'}
        </p>
        {!forbidden && (
          <button type="button" className={`${button} mt-2`} onClick={() => void mine.refetch()}>
            Try again
          </button>
        )}
      </section>
    )
  }

  const idea = mine.data
  if (idea && idea.status !== 'rejected') {
    const checking = idea.status === 'needs_review'
    return (
      <section
        aria-labelledby={labelId}
        className={box}
        data-testid="idea-form"
        data-state={checking ? 'checking' : 'submitted'}
      >
        <h3 id={labelId} className="font-bold">
          {checking ? `Your idea for page ${pageNumber} was received` : `Your idea for page ${pageNumber} is in`}
        </h3>
        <blockquote className="mt-2 border-l-4 border-amber-300 pl-3 text-stone-800" data-testid="my-idea">
          {idea.body}
        </blockquote>
        <p className="mt-2 text-xs text-stone-600">
          {checking
            ? 'It’s being checked and will count once it clears. You don’t need to do anything.'
            : 'When the round closes, the idea the most people suggested becomes the page. Ideas like yours are counted together.'}
        </p>
      </section>
    )
  }

  if (idea && idea.attempts_left === 0) {
    return (
      <section aria-labelledby={labelId} className={box} data-testid="idea-form" data-state="no-tries">
        <h3 id={labelId} className="font-bold">
          No more ideas for page {pageNumber}
        </h3>
        <p className="mt-2 text-sm text-stone-700" data-testid="rejection">
          Your last idea couldn’t be used: {idea.reason}. You can suggest again for the next page.
        </p>
      </section>
    )
  }

  return <IdeaEntry roundId={roundId} pageNumber={pageNumber} rejected={idea ?? null} />
}

function tries(n: number): string {
  return `${n} ${n === 1 ? 'try' : 'tries'}`
}

function IdeaEntry({
  roundId,
  pageNumber,
  rejected,
}: {
  roundId: string
  pageNumber: number
  /** The user's last idea this round, turned down by moderation. */
  rejected: Submission | null
}) {
  const [text, setText] = useState('')
  const config = useQuery({ queryKey: ['config'], queryFn: ({ signal }) => api.config(signal) })
  const submit = useSubmitIdea(roundId)
  const fieldId = useId()
  const counterId = useId()
  const errorId = useId()

  const max = config.data?.max_idea_chars
  const length = ideaLength(text)
  const over = max !== undefined && length > max
  const ready = max !== undefined && length >= MIN_IDEA_CHARS && !over && !submit.isPending

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (ready) submit.mutate(text)
  }

  return (
    <form className={box} data-testid="idea-form" data-state="open" onSubmit={onSubmit} noValidate>
      <label htmlFor={fieldId} className="font-bold">
        What should happen on page {pageNumber}?
      </label>
      <textarea
        id={fieldId}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          if (submit.isError) submit.reset()
        }}
        rows={3}
        placeholder="e.g. Bolt finds the signal is coming from inside the lighthouse."
        aria-describedby={`${counterId} ${submit.isError ? errorId : ''}`.trim()}
        aria-invalid={over || submit.isError}
        className="mt-2 w-full rounded-lg border-2 border-stone-900 px-3 py-2 text-sm focus:outline-none focus-visible:ring-4 focus-visible:ring-amber-300"
      />
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
        <p id={counterId} className={`text-xs tabular-nums ${over ? 'font-bold text-rose-700' : 'text-stone-600'}`}>
          {max === undefined ? (
            config.isError ? (
              'Limits unavailable right now.'
            ) : (
              '…'
            )
          ) : (
            <>
              <span data-testid="idea-count">
                {length}/{max}
              </span>{' '}
              {over
                ? `· ${length - max} over the limit`
                : length < MIN_IDEA_CHARS
                  ? `· at least ${MIN_IDEA_CHARS}`
                  : ''}
            </>
          )}
        </p>
        <button type="submit" className={button} disabled={!ready}>
          {submit.isPending ? 'Sending…' : 'Send my idea'}
        </button>
      </div>
      {submit.isError ? (
        <p id={errorId} role="alert" className="mt-2 text-sm font-semibold text-rose-700">
          {errorText(submit.error)}
        </p>
      ) : (
        rejected && (
          <p className="mt-2 text-sm text-rose-700" data-testid="rejection">
            Your last idea couldn’t be used: {rejected.reason}. Try a different one ({tries(rejected.attempts_left)}{' '}
            left this round).
          </p>
        )
      )}
      <p className="mt-2 text-xs text-stone-600">One idea per person per round. You can’t change it after sending.</p>
    </form>
  )
}
