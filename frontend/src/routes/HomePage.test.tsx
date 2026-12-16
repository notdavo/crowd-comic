import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { HomePage } from './HomePage'

// The comic reader has its own tests; here it just needs to resolve.
vi.mock('../comic/api', () => ({ fetchCurrentComic: async () => null, fetchPage: async () => null }))

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <HomePage />
    </QueryClientProvider>,
  )
}

function mockFetch(routes: Record<string, { status: number; body: unknown }>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = new URL(String(input), 'http://localhost').pathname
    const hit = routes[path]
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
