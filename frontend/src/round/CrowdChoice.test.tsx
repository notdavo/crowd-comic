import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthClient } from '../auth/context'
import type { CrowdGroup, Round } from './api'
import { CrowdChoice } from './CrowdChoice'

vi.mock('./api', () => ({ fetchCurrentRound: vi.fn(), fetchCrowdChoice: vi.fn() }))
const roundApi = vi.mocked(await import('./api'))

const PROCESSING: Round = {
  id: 'r1',
  target_page_number: 2,
  page_count: 1,
  opens_at: '2026-12-15T18:00:00Z',
  closes_at: '2026-12-16T18:00:00Z',
  status: 'scripting',
  phase: 'processing',
}

const GROUPS: CrowdGroup[] = [
  { rank: 1, label: 'Bolt and Mia find a hidden door', unique_user_count: 12, idea_count: 12 },
  { rank: 2, label: 'A storm darkens the lighthouse', unique_user_count: 5, idea_count: 5 },
  { rank: 3, label: 'Bolt learns to bake bread', unique_user_count: 1, idea_count: 1 },
]

const session = { access_token: 'tok-1', user: { id: 'u1' } } as unknown as Session
let clusterRank: number | null

function mockFetch() {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = new URL(String(input), 'http://localhost').pathname
    if (path === '/api/rounds/r1/submissions/me') {
      const mine = { id: 's1', round_id: 'r1', body: 'x', status: 'accepted', created_at: '', reason: null }
      return new Response(JSON.stringify({ ...mine, attempts_left: 3, cluster_rank: clusterRank }))
    }
    throw new TypeError(`unexpected ${path}`)
  })
}

function renderChoice(signedIn = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={{ client: {} as AuthClient, loading: false, session: signedIn ? session : null }}>
        <CrowdChoice comicId="c1" />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

describe('CrowdChoice', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    clusterRank = null
    mockFetch()
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows the winner, its supporters and the runner-ups', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(PROCESSING)
    roundApi.fetchCrowdChoice.mockResolvedValue(GROUPS)
    renderChoice()
    expect(await screen.findByTestId('crowd-choice-label')).toHaveTextContent('Bolt and Mia find a hidden door')
    expect(screen.getByTestId('crowd-choice-count')).toHaveTextContent('12 people suggested this. It happens on page 2.')
    const runnerUps = screen.getByTestId('crowd-runner-ups')
    expect(runnerUps).toHaveTextContent('A storm darkens the lighthouse · 5 people')
    expect(runnerUps).toHaveTextContent('Bolt learns to bake bread · 1 person')
    expect(screen.queryByText(/vote/i)).toBeNull()
    expect(roundApi.fetchCrowdChoice).toHaveBeenCalledWith('r1')
  })

  it('says where a two-page round puts the idea', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue({ ...PROCESSING, target_page_number: 3, page_count: 2 })
    roundApi.fetchCrowdChoice.mockResolvedValue(GROUPS)
    renderChoice()
    expect(await screen.findByTestId('crowd-choice-count')).toHaveTextContent(
      '12 people suggested this. It happens on page 3, and the story moves on in page 4.',
    )
    expect(screen.queryByTestId('your-idea-won')).toBeNull() // visitors: no "your idea"
  })

  it('tells a signed-in user their idea was in the winning group', async () => {
    clusterRank = 1
    roundApi.fetchCurrentRound.mockResolvedValue(PROCESSING)
    roundApi.fetchCrowdChoice.mockResolvedValue(GROUPS)
    renderChoice(true)
    expect(await screen.findByTestId('your-idea-won')).toHaveTextContent('Your idea was in the winning group!')
  })

  it('names the runner-up group a signed-in user joined', async () => {
    clusterRank = 2
    roundApi.fetchCurrentRound.mockResolvedValue(PROCESSING)
    roundApi.fetchCrowdChoice.mockResolvedValue(GROUPS)
    renderChoice(true)
    expect(await screen.findByTestId('your-idea-group')).toHaveTextContent('Your idea was in “A storm darkens the lighthouse”.')
  })

  it('a single group has no runner-ups and says "person"', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue(PROCESSING)
    roundApi.fetchCrowdChoice.mockResolvedValue([{ ...GROUPS[0], unique_user_count: 1, idea_count: 1 }])
    renderChoice()
    expect(await screen.findByTestId('crowd-choice-count')).toHaveTextContent('1 person suggested this.')
    expect(screen.queryByTestId('crowd-runner-ups')).toBeNull()
  })

  it('renders nothing while the round is open or before the ideas are grouped', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue({ ...PROCESSING, status: 'open', phase: 'open' })
    const { container, unmount } = renderChoice()
    await new Promise((r) => setTimeout(r, 20))
    expect(container).toBeEmptyDOMElement()
    expect(roundApi.fetchCrowdChoice).not.toHaveBeenCalled()
    unmount()

    roundApi.fetchCurrentRound.mockResolvedValue({ ...PROCESSING, status: 'reviewing' })
    roundApi.fetchCrowdChoice.mockResolvedValue([])
    const second = renderChoice()
    await new Promise((r) => setTimeout(r, 20))
    expect(second.container).toBeEmptyDOMElement()
  })
})
