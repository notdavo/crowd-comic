import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

function StatusDot({ tone }: { tone: 'ok' | 'warn' | 'down' | 'pending' }) {
  const color = {
    ok: 'bg-emerald-500',
    warn: 'bg-amber-500',
    down: 'bg-rose-500',
    pending: 'bg-stone-300 animate-pulse',
  }[tone]
  return <span aria-hidden className={`inline-block size-2.5 rounded-full ${color}`} />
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
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-8 px-6 py-16">
      <header>
        <h1 className="text-4xl font-black tracking-tight">CrowdComic</h1>
        <p className="mt-2 text-stone-600">
          One idea per person per day. The crowd picks the story; AI draws the page.
        </p>
      </header>

      <section aria-label="System status" className="rounded-xl border border-stone-200 bg-white p-5 shadow-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          <dt className="text-stone-500">API</dt>
          <dd className="flex items-center gap-2 font-medium" data-testid="api-status">
            <StatusDot tone={apiTone} />
            {apiText}
          </dd>

          <dt className="text-stone-500">Idea length</dt>
          <dd className="font-medium" data-testid="max-idea-chars">
            {config.isPending
              ? '…'
              : config.isError
                ? 'Unavailable'
                : `Up to ${config.data.max_idea_chars} characters`}
          </dd>
        </dl>
      </section>

      <footer className="text-xs text-stone-400">
        Walking skeleton · {health.data ? `api v${health.data.version}` : 'api —'}
      </footer>
    </main>
  )
}
