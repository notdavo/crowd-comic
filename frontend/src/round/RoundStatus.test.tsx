import { notifyManager, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Round } from './api'
import { roundPollInterval, PROCESSING_POLL_MS } from './hooks'
import { RECHECK_AFTER_CLOSE_MS, RoundStatus } from './RoundStatus'
import { processingText } from './processing'

// TanStack Query notifies observers through the real setTimeout it captured at import, which
// fake timers never flush. Microtasks are flushed by advanceTimersByTimeAsync.
notifyManager.setScheduler(queueMicrotask)

vi.mock('./api', () => ({ fetchCurrentRound: vi.fn() }))
vi.mock('../lib/api', () => ({ api: { time: vi.fn() } }))
const roundApi = vi.mocked(await import('./api'))
const { api } = await import('../lib/api')
const time = vi.mocked(api.time)

const NOW = Date.parse('2026-12-16T17:00:00Z')

const round = (over: Partial<Round> = {}): Round => ({
  id: 'r1',
  target_page_number: 2,
  page_count: 1,
  opens_at: '2026-12-16T00:00:00Z',
  closes_at: '2026-12-16T18:00:00Z',
  status: 'open',
  phase: 'open',
  ...over,
})

function renderStatus(comicStatus: 'active' | 'completed' = 'active') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <RoundStatus comicId="c1" comicStatus={comicStatus} />
    </QueryClientProvider>,
  )
}

/** Let the mocked queries resolve under fake timers. */
const settle = async () => {
  for (let i = 0; i < 5; i++) await act(() => vi.advanceTimersByTimeAsync(0))
}

describe('RoundStatus', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(NOW)
    vi.resetAllMocks()
    time.mockResolvedValue({ now: new Date(NOW).toISOString() })
  })
  afterEach(() => vi.useRealTimers())

  it('open: counts down to closes_at, corrected by the server clock', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round())
    time.mockResolvedValue({ now: new Date(NOW + 5 * 60_000).toISOString() }) // server 5 min ahead
    renderStatus()
    await settle()
    expect(screen.getByTestId('round-status')).toHaveAttribute('data-phase', 'open')
    expect(screen.getByText('Ideas for page 2 close in')).toBeInTheDocument()
    await settle()
    expect(time).toHaveBeenCalled()
    await settle()
    expect(screen.getByRole('timer')).toHaveTextContent('55:00')
    expect(roundApi.fetchCurrentRound).toHaveBeenCalledWith('c1')
  })

  it('open: falls back to the local clock when /api/time fails', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round())
    time.mockRejectedValue(new Error('down'))
    renderStatus()
    await act(() => vi.advanceTimersByTimeAsync(2000)) // the one retry
    expect(screen.getByRole('timer')).toHaveTextContent('59:58')
  })

  it('switches to processing when the countdown ends, then re-reads the round', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round({ closes_at: new Date(NOW + 2000).toISOString() }))
    renderStatus()
    await settle()
    expect(screen.getByRole('timer')).toHaveTextContent('00:02')
    await act(() => vi.advanceTimersByTimeAsync(2100))
    expect(screen.getByTestId('round-status')).toHaveAttribute('data-phase', 'processing')
    expect(screen.getByRole('status')).toHaveTextContent('Round closed. Page 2 is being made.')

    roundApi.fetchCurrentRound.mockResolvedValue(round({ status: 'scripting', phase: 'processing' }))
    expect(roundApi.fetchCurrentRound).toHaveBeenCalledTimes(1)
    await act(() => vi.advanceTimersByTimeAsync(RECHECK_AFTER_CLOSE_MS))
    expect(roundApi.fetchCurrentRound).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('status')).toHaveTextContent('Writing page 2…')
  })

  it('processing: says the next page is being drawn', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round({ status: 'illustrating', phase: 'processing' }))
    renderStatus()
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent('Drawing the next page…')
    expect(screen.queryByRole('timer')).not.toBeInTheDocument()
    expect(time).not.toHaveBeenCalled() // no countdown, no clock request
  })

  it('processing while waiting for budget: says the page is delayed', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round({ status: 'waiting_budget', phase: 'processing' }))
    renderStatus()
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent('Page 2 is delayed.')
  })

  it('completed: says so for a finished comic', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(round({ target_page_number: 10, status: 'published', phase: 'completed' }))
    renderStatus('completed')
    await settle()
    expect(screen.getByTestId('round-status')).toHaveTextContent('This comic is complete.')
  })

  it.each([
    ['no round yet', null],
    ['a published round between rounds', round({ status: 'published', phase: 'completed' })],
  ])('renders nothing for %s', async (_, r) => {
    roundApi.fetchCurrentRound.mockResolvedValue(r)
    renderStatus()
    await settle()
    expect(screen.queryByTestId('round-status')).not.toBeInTheDocument()
  })

  it('renders nothing when the round fails to load (the page stays readable)', async () => {
    roundApi.fetchCurrentRound.mockRejectedValue(new Error('boom'))
    renderStatus()
    await settle()
    expect(screen.queryByTestId('round-status')).not.toBeInTheDocument()
  })
})

describe('roundPollInterval', () => {
  it('polls only while the page is being made or the round is overdue', () => {
    const now = NOW
    expect(roundPollInterval(undefined, now)).toBe(false)
    expect(roundPollInterval(null, now)).toBe(false)
    expect(roundPollInterval(round(), now)).toBe(false)
    expect(roundPollInterval(round({ closes_at: new Date(now - 1).toISOString() }), now)).toBe(PROCESSING_POLL_MS)
    expect(roundPollInterval(round({ phase: 'processing', status: 'scripting' }), now)).toBe(PROCESSING_POLL_MS)
    expect(roundPollInterval(round({ phase: 'completed', status: 'published' }), now)).toBe(false)
  })
})

describe('processingText', () => {
  it.each([
    ['closed', 'Round closed. Page 4 is being made.'],
    ['clustering', 'Round closed. Page 4 is being made.'],
    ['scripting', 'Writing page 4…'],
    ['illustrating', 'Drawing the next page…'],
    ['publishing', 'Page 4 is almost here…'],
    ['waiting_budget', 'Page 4 is delayed.'],
    ['failed', 'Page 4 is taking longer than usual.'],
  ])('%s', (status, title) => {
    expect(processingText(status, 4)[0]).toBe(title)
  })

  it.each([
    ['closed', 'Round closed. Pages 4–5 are being made.'],
    ['scripting', 'Writing pages 4–5…'],
    ['illustrating', 'Drawing the next pages…'],
    ['publishing', 'Pages 4–5 are almost here…'],
    ['waiting_budget', 'Pages 4–5 are delayed.'],
  ])('two pages: %s', (status, title) => {
    expect(processingText(status, 4, 2)[0]).toBe(title)
  })
})
