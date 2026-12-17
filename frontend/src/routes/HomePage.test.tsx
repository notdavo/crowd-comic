import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { routes } from '../router'

// The comic reader has its own tests; here it just needs to resolve.
vi.mock('../comic/api', () => ({
  fetchCurrentComic: async () => null,
  fetchComicBySlug: async () => null,
  fetchPage: async () => null,
  fetchPageIndex: async () => [],
}))

function renderPage(path = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

function mockFetch(table: Record<string, { status: number; body: unknown }>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = new URL(String(input), 'http://localhost').pathname
    const hit = table[path]
    if (!hit) throw new TypeError('Failed to fetch')
    return new Response(JSON.stringify(hit.body), { status: hit.status })
  })
}

describe('HomePage', () => {
  it('shows API status and the idea length from /api/config', async () => {
    mockFetch({
      '/health': { status: 200, body: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } },
      '/api/config': { status: 200, body: { max_idea_chars: 280 } },
    })
    renderPage()
    expect(await screen.findByText('Online')).toBeInTheDocument()
    expect(await screen.findByText('Up to 280 characters')).toBeInTheDocument()
  })

  it('shows no AI banner while page making works', async () => {
    mockFetch({
      '/health': { status: 200, body: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } },
      '/api/config': { status: 200, body: { max_idea_chars: 280, ai_status: 'ok' } },
    })
    renderPage()
    expect(await screen.findByText('Up to 280 characters')).toBeInTheDocument()
    expect(screen.queryByTestId('ai-status-banner')).not.toBeInTheDocument()
  })

  it.each([
    ['paused', 'Page making is paused.'],
    ['budget_exhausted', "Today's drawing budget is used up."],
  ])('explains a delayed next page when AI is %s', async (status, title) => {
    mockFetch({
      '/health': { status: 200, body: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } },
      '/api/config': { status: 200, body: { max_idea_chars: 280, ai_status: status } },
    })
    renderPage()
    const banner = await screen.findByTestId('ai-status-banner')
    expect(banner).toHaveAttribute('role', 'status')
    expect(banner).toHaveAttribute('data-status', status)
    expect(banner).toHaveTextContent(title)
    expect(banner).toHaveTextContent('Reading still works')
  })

  it('reports a degraded database', async () => {
    mockFetch({
      '/health': { status: 200, body: { status: 'ok', db: 'unavailable', ai_mode: 'fake', version: '0.1.0' } },
      '/api/config': { status: 503, body: { detail: 'database unavailable' } },
    })
    renderPage()
    expect(await screen.findByText('Online, database unavailable')).toBeInTheDocument()
    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
  })

  it('reports an unreachable API', async () => {
    mockFetch({})
    renderPage()
    expect(await screen.findByText('Unreachable')).toBeInTheDocument()
  })
})

describe('reader routes', () => {
  it.each(['/c/signal-lost/p/0', '/c/signal-lost/p/01', '/c/signal-lost/p/abc', '/c/signal-lost/p/99999'])(
    'treats %s as not found',
    async (path) => {
      vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('offline'))
      renderPage(path)
      expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    },
  )

  it('looks a deep-linked comic up by its slug', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('offline'))
    renderPage('/c/no-such-comic/p/2')
    expect(await screen.findByText('Comic not found.')).toBeInTheDocument()
  })
})
