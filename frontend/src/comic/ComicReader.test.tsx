import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Comic, Page } from './api'
import { ComicReader } from './ComicReader'

vi.mock('./api', () => ({ fetchCurrentComic: vi.fn(), fetchPage: vi.fn() }))
const api = vi.mocked(await import('./api'))

const COMIC: Comic = {
  id: 'c1',
  slug: 'signal-lost',
  title: 'Signal Lost',
  premise: 'Mia and Bolt chase a signal.',
  status: 'active',
  max_pages: 10,
}

const PAGE: Page = {
  id: 'p1',
  page_number: 1,
  caption: 'The broadcast',
  published_at: '2026-12-16T00:00:00Z',
  panels: [1, 2, 3].map((n) => ({
    id: `panel-${n}`,
    panel_index: n,
    image_url: `https://x.supabase.co/storage/v1/object/public/comic-assets/panel-${n}.png`,
    width: 1024,
    height: 1024,
    alt_text: `Alt ${n}`,
    bubbles:
      n === 1
        ? [
            { kind: 'caption', text: 'Night one.' },
            { kind: 'speech', speaker: 'Mia', text: 'Hello?', anchor_x: 0.35 },
          ]
        : n === 2
          ? [{ kind: 'thought', speaker: 'Mia', text: 'It repeated me.', anchor_x: 0.3 }]
          : [],
  })),
}

function renderReader() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ComicReader />
    </QueryClientProvider>,
  )
}

describe('ComicReader', () => {
  beforeEach(() => {
    api.fetchCurrentComic.mockReset()
    api.fetchPage.mockReset()
  })

  it('shows the latest page: three panels with alt text and bubbles', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()

    expect(screen.getByTestId('reader-loading')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Signal Lost' })).toBeInTheDocument()
    const page = await screen.findByTestId('comic-page')
    expect(within(page).getByText(/Page 1 of 10/)).toHaveTextContent('Page 1 of 10 · The broadcast')

    const panels = within(page).getAllByTestId('panel')
    expect(panels).toHaveLength(3)
    expect(within(panels[0]).getByRole('img', { name: 'Alt 1' })).toHaveAttribute('src', PAGE.panels[0].image_url)
    expect(within(panels[0]).getAllByTestId('bubble').map((b) => b.dataset.kind)).toEqual(['caption', 'speech'])
    expect(within(panels[1]).getAllByTestId('bubble').map((b) => b.dataset.kind)).toEqual(['thought'])
    expect(within(panels[2]).queryAllByTestId('bubble')).toHaveLength(0)
    expect(api.fetchPage).toHaveBeenCalledWith('c1', undefined)
  })

  it('gives screen readers a transcript of the bubbles', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()
    const [first, second] = await screen.findAllByTestId('panel')
    expect(within(first).getByText('Mia says: Hello?').closest('figcaption')).toHaveClass('sr-only')
    expect(first.querySelector('svg')).toHaveAttribute('aria-hidden')
    expect(within(second).getByText('Mia thinks: It repeated me.')).toBeInTheDocument()
  })

  it('falls back to the alt text when an image fails to load', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()
    const img = await screen.findByRole('img', { name: 'Alt 2' })
    fireEvent.error(img)
    expect(await screen.findByText(/Image unavailable\. Alt 2/)).toBeInTheDocument()
  })

  it('says so when no comic is running', async () => {
    api.fetchCurrentComic.mockResolvedValue(null)
    renderReader()
    expect(await screen.findByText('No comic is running yet.')).toBeInTheDocument()
    expect(api.fetchPage).not.toHaveBeenCalled()
  })

  it('says so when no page is published', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(null)
    renderReader()
    expect(await screen.findByText('No pages published yet.')).toBeInTheDocument()
  })

  it('shows an error with a retry that refetches', async () => {
    api.fetchCurrentComic.mockRejectedValueOnce(new Error('boom')).mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByTestId('comic-page')).toBeInTheDocument()
  })
})
