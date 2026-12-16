import { useQuery } from '@tanstack/react-query'
import { ComicReader } from '../comic/ComicReader'
import { api } from '../lib/api'

function StatusDot({ tone }: { tone: 'ok' | 'warn' | 'down' | 'pending' }) {
  const color = {
    ok: 'bg-emerald-500',
    warn: 'bg-amber-500',
    down: 'bg-rose-500',
    pending: 'bg-stone-300 animate-pulse',
  }[tone]
  return <span aria-hidden className={`inline-block size-2 rounded-full ${color}`} />
}

export function HomePage() {
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal) })
  const config = useQuery({ queryKey: ['config'], queryFn: ({ signal }) => api.config(signal) })

  const apiTone = health.isPending ? 'pending' : health.isError ? 'down' : health.data.db === 'ok' ? 'ok' : 'warn'
  const apiText = health.isPending
    ? 'Checking…'
    : health.isError
      ? 'Unreachable'
      : health.data.db === 'ok'
        ? 'Online'
        : `Online, database ${health.data.db.replace('_', ' ')}`

  return (
    <main className="mx-auto flex min-h-dvh max-w-6xl flex-col gap-8 px-4 py-8 sm:px-6 sm:py-12">
      <header>
        <h1 className="text-4xl font-black tracking-tight">CrowdComic</h1>
        <p className="mt-2 text-stone-600">
          One idea per person per day. The crowd picks the story; AI draws the page.
        </p>
      </header>

      <ComicReader />

      <footer aria-label="System status" className="mt-auto flex flex-wrap items-center gap-x-6 gap-y-1 border-t border-stone-200 pt-4 text-xs text-stone-500">
        <span className="flex items-center gap-1.5">
          API <StatusDot tone={apiTone} /> <span data-testid="api-status">{apiText}</span>
        </span>
        <span data-testid="max-idea-chars">
          {config.isPending
            ? '…'
            : config.isError
              ? 'Unavailable'
              : `Up to ${config.data.max_idea_chars} characters`}
        </span>
        <span>{health.data ? `api v${health.data.version}` : 'api —'}</span>
      </footer>
    </main>
  )
}
