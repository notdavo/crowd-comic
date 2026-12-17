import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider, useParams } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Comic, Page, PageSummary } from './api'
import { ComicReader } from './ComicReader'
import { parsePageNumber } from './urls'

vi.mock('./api', () => ({
  fetchCurrentComic: vi.fn(),
  fetchComicBySlug: vi.fn(),
  fetchPage: vi.fn(),
  fetchPageIndex: vi.fn(),
}))
// The round banner has its own tests (src/round); here the comic has no round unless a test says so.
vi.mock('../round/api', () => ({ fetchCurrentRound: vi.fn(), fetchCrowdChoice: vi.fn() }))
const api = vi.mocked(await import('./api'))
const roundApi = vi.mocked(await import('../round/api'))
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
  summary: 'Mia hears a voice; Bolt falls from the sky.',
  published_at: '2026-12-16T00:00:00Z',
  round_id: null,
  from_crowd: false,
  layout: 'panels',
  transcript: [],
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

const pageN = (n: number): Page => ({ ...PAGE, id: `p${n}`, page_number: n, caption: `Caption ${n}` })

const INDEX: PageSummary[] = [1, 2, 3].map((n) => ({
  page_number: n,
  caption: `Caption ${n}`,
  thumb: { image_url: `https://x.supabase.co/thumb-${n}.png`, width: 1024, height: 1024, alt_text: `Thumb ${n}` },
}))

function ReaderRoute() {
  const { slug, n } = useParams()
  return <ComicReader slug={slug} pageNumber={parsePageNumber(n) ?? undefined} />
}

function renderReader(path = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(
    [
      { path: '/', element: <ReaderRoute /> },
      { path: '/c/:slug', element: <ReaderRoute /> },
      { path: '/c/:slug/p/:n', element: <ReaderRoute /> },
    ],
    { initialEntries: [path] },
  )
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return Object.assign(router, { qc })
}

describe('ComicReader', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    api.fetchPageIndex.mockResolvedValue([INDEX[0]])
    roundApi.fetchCurrentRound.mockResolvedValue(null)
  })

  it('says which crowd choice a page was made from', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue({ ...pageN(2), round_id: 'r2', from_crowd: true })
    roundApi.fetchCrowdChoice.mockResolvedValue([
      { rank: 1, label: 'Bolt finds a secret door', unique_user_count: 4, idea_count: 5 },
    ])
    renderReader()
    const origin = await screen.findByTestId('page-origin')
    expect(origin).toHaveTextContent('The crowd chose: Bolt finds a secret door · 4 people suggested it')
    expect(roundApi.fetchCrowdChoice).toHaveBeenCalledWith('r2')
  })

  it("the story's own page of a round has no crowd choice", async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue({ ...pageN(3), round_id: 'r2', from_crowd: false })
    renderReader()
    await screen.findByTestId('comic-page')
    expect(screen.queryByTestId('page-origin')).not.toBeInTheDocument()
  })

  it('a lettered page is one image that zooms, with its text below', async () => {
    const lettered: Page = {
      ...pageN(3),
      layout: 'lettered',
      panels: [
        {
          id: 'pg3',
          panel_index: 1,
          image_url: 'https://x.supabase.co/page.webp',
          width: 1024,
          height: 1536,
          alt_text: 'Comic page 3, in six panels. The full text of the page follows.',
          bubbles: [],
        },
      ],
      transcript: [
        {
          panel: 1,
          description: 'Mia at the door.',
          lines: [
            { kind: 'narration', text: 'Midnight.' },
            { kind: 'speech', speaker: 'Mia', text: 'Who is there?' },
            { kind: 'sfx', text: 'KNOCK' },
          ],
        },
      ],
    }
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(lettered)
    renderReader()
    const open = await screen.findByRole('button', { name: 'Page 3, “Caption 3”: open full size' })
    expect(screen.queryAllByTestId('panel')).toHaveLength(0)
    expect(within(open).getByRole('img')).toHaveAttribute('src', 'https://x.supabase.co/page.webp')
    await userEvent.click(open)
    // jsdom has no modal dialogs, so the viewer counts as hidden there.
    expect(within(screen.getByTestId('page-zoom')).getByRole('button', { name: 'Close', hidden: true })).toBeInTheDocument()
    const text = screen.getByTestId('page-transcript')
    expect(text).toHaveTextContent('Panel 1')
    expect(text).toHaveTextContent('Mia at the door.')
    expect(text).toHaveTextContent('Midnight.')
    expect(text).toHaveTextContent('Mia says: Who is there?')
    expect(text).toHaveTextContent('Sound: KNOCK')
  })

  it('hand-written pages have no crowd choice', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()
    await screen.findByTestId('comic-page')
    expect(screen.queryByTestId('page-origin')).not.toBeInTheDocument()
    expect(roundApi.fetchCrowdChoice).not.toHaveBeenCalled()
  })

  it('shows the new page without a reload once its round is published', async () => {
    const round = (id: string, n: number, phase: 'open' | 'processing', status: string) => ({
      id,
      target_page_number: n,
      page_count: 1,
      opens_at: '2026-12-16T18:00:00Z',
      closes_at: '2099-12-17T18:00:00Z',
      status,
      phase,
    })
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    roundApi.fetchCrowdChoice.mockResolvedValue([])
    roundApi.fetchCurrentRound.mockResolvedValue(round('r2', 2, 'processing', 'illustrating'))
    const { qc } = renderReader()
    expect(await screen.findByText('Drawing the next page…')).toBeInTheDocument()
    expect(screen.getByTestId('page-label')).toHaveTextContent('Page 1 of 10')

    // The tick publishes page 2 and opens the round for page 3; the reader's next poll sees it.
    api.fetchPage.mockResolvedValue({ ...pageN(2), round_id: 'r2', from_crowd: true })
    roundApi.fetchCurrentRound.mockResolvedValue(round('r3', 3, 'open', 'open'))
    await act(() => qc.invalidateQueries({ queryKey: ['round', 'c1'] }))
    expect(await screen.findByText(/Page 2 of 10/)).toBeInTheDocument()
    expect(screen.queryByText('Drawing the next page…')).not.toBeInTheDocument()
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

  it('labels the title and story, and sums up the page under its panels', async () => {
    api.fetchCurrentComic.mockResolvedValue(COMIC)
    api.fetchPage.mockResolvedValue(PAGE)
    renderReader()
    await screen.findByTestId('comic-page')
    expect(screen.getByText('Title')).toBeInTheDocument()
    expect(screen.getByText('The story')).toBeInTheDocument()
    expect(screen.getByTestId('comic-premise')).toHaveTextContent('Mia and Bolt chase a signal.')
    const summary = screen.getByTestId('page-summary')
    expect(summary).toHaveTextContent('Page 1 summary')
    expect(summary).toHaveTextContent('Mia hears a voice; Bolt falls from the sky.')
    // After the panels: read the page, then the recap.
    const panels = screen.getAllByTestId('panel')
    expect(panels.at(-1)!.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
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

  describe('page history', () => {
    beforeEach(() => {
      api.fetchComicBySlug.mockResolvedValue(COMIC)
      api.fetchPageIndex.mockResolvedValue(INDEX)
      api.fetchPage.mockImplementation(async (_id, n) => pageN(n ?? 3))
    })

    it('opens a deep link with prev/next links and a thumbnail index', async () => {
      renderReader('/c/signal-lost/p/2')
      expect(await screen.findByTestId('page-label')).toHaveTextContent('Page 2 of 10 · Caption 2')
      expect(api.fetchComicBySlug).toHaveBeenCalledWith('signal-lost')
      expect(api.fetchPage).toHaveBeenCalledWith('c1', 2)

      expect(await screen.findByRole('link', { name: 'Previous page (1)' })).toHaveAttribute('href', '/c/signal-lost/p/1')
      expect(screen.getByRole('link', { name: 'Next page (3)' })).toHaveAttribute('href', '/c/signal-lost/p/3')

      const index = screen.getByRole('navigation', { name: 'All pages' })
      const thumbs = within(index).getAllByRole('link')
      expect(thumbs.map((a) => a.getAttribute('href'))).toEqual(['/c/signal-lost/p/1', '/c/signal-lost/p/2', '/c/signal-lost/p/3'])
      expect(within(index).getByRole('link', { current: 'page' })).toHaveTextContent('Page 2')
      expect(document.title).toBe('Page 2 · Signal Lost · CrowdComic')
    })

    it('prefetches the neighbouring pages', async () => {
      renderReader('/c/signal-lost/p/2')
      await screen.findByRole('link', { name: 'Next page (3)' })
      await vi.waitFor(() => {
        expect(api.fetchPage).toHaveBeenCalledWith('c1', 1)
        expect(api.fetchPage).toHaveBeenCalledWith('c1', 3)
      })
    })

    it('has no previous link on the first page and no next link on the last', async () => {
      const router = renderReader('/c/signal-lost/p/1')
      await screen.findByRole('link', { name: 'Next page (2)' })
      expect(screen.queryByRole('link', { name: /Previous page/ })).toBeNull()

      await act(() => router.navigate('/c/signal-lost/p/3'))
      await screen.findByRole('link', { name: 'Previous page (2)' })
      expect(screen.queryByRole('link', { name: /Next page/ })).toBeNull()
    })

    it('moves between pages with the arrow keys', async () => {
      const user = userEvent.setup()
      const router = renderReader('/c/signal-lost/p/2')
      await screen.findByRole('link', { name: 'Next page (3)' })

      await user.keyboard('{ArrowRight}')
      expect(router.state.location.pathname).toBe('/c/signal-lost/p/3')
      expect(await screen.findByTestId('page-label')).toHaveTextContent('Page 3 of 10')

      await screen.findByRole('link', { name: 'Previous page (2)' })
      await user.keyboard('{ArrowLeft}')
      expect(router.state.location.pathname).toBe('/c/signal-lost/p/2')

      await user.keyboard('{Alt>}{ArrowLeft}{/Alt}') // browser back: not ours
      expect(router.state.location.pathname).toBe('/c/signal-lost/p/2')
    })

    it('ignores arrow keys while the user is typing', async () => {
      const user = userEvent.setup()
      const router = renderReader('/c/signal-lost/p/2')
      await screen.findByRole('link', { name: 'Next page (3)' })
      const input = document.body.appendChild(document.createElement('input'))
      await user.click(input)
      await user.keyboard('{ArrowRight}')
      expect(router.state.location.pathname).toBe('/c/signal-lost/p/2')
      input.remove()
    })

    it('links a comic page to its permalink from the latest-page view', async () => {
      renderReader('/c/signal-lost')
      expect(await screen.findByTestId('page-label')).toHaveTextContent('Page 3 of 10')
      expect(api.fetchPage).toHaveBeenCalledWith('c1', undefined)
      expect(await screen.findByRole('link', { name: 'Previous page (2)' })).toBeInTheDocument()
      const index = screen.getByRole('navigation', { name: 'All pages' })
      expect(within(index).getByRole('link', { current: 'page' })).toHaveAttribute('href', '/c/signal-lost/p/3')
    })

    it('says so when a deep-linked page is not published', async () => {
      api.fetchPage.mockResolvedValue(null)
      renderReader('/c/signal-lost/p/7')
      expect(await screen.findByText("Page 7 isn't published.")).toBeInTheDocument()
      expect(screen.getByRole('link', { name: 'Go to the latest page' })).toHaveAttribute('href', '/c/signal-lost')
    })

    it('says so when the comic slug is unknown (or hidden by RLS)', async () => {
      api.fetchComicBySlug.mockResolvedValue(null)
      renderReader('/c/nope/p/1')
      expect(await screen.findByText('Comic not found.')).toBeInTheDocument()
      expect(screen.getByRole('link', { name: 'Read the current comic' })).toHaveAttribute('href', '/')
      expect(api.fetchPage).not.toHaveBeenCalled()
    })
  })
})
