import type { AiStatus } from '../lib/api'

const MESSAGES: Record<Exclude<AiStatus, 'ok'>, { title: string; body: string }> = {
  paused: {
    title: 'Page making is paused.',
    body: 'The next page is delayed. Reading still works, and the ideas you send are kept.',
  },
  budget_exhausted: {
    title: "Today's drawing budget is used up.",
    body: 'The next page is delayed until the budget resets. Reading still works, and the ideas you send are kept.',
  },
}

/** Shown while the AI can't make new pages (V6, #74). Renders nothing when all is well or unknown. */
export function AiStatusBanner({ status }: { status: AiStatus | undefined }) {
  if (status === undefined || status === 'ok') return null
  const { title, body } = MESSAGES[status]
  return (
    <div
      role="status"
      data-testid="ai-status-banner"
      data-status={status}
      className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"
    >
      <strong className="font-bold">{title}</strong> {body}
    </div>
  )
}
