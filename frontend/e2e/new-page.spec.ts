import { expect, test, type Route } from '@playwright/test'

// V10 main path against a mocked Supabase + API: while page 2 is being drawn the reader says so;
// once the tick publishes it, the reader's poll picks it up and shows page 2 without a reload,
// with the crowd's choice it came from under it.
const SUPABASE = 'http://supabase.test'

const COMIC = { id: 'c1', slug: 'signal-lost', title: 'Signal Lost', premise: 'Mia and Bolt chase a signal.', status: 'active', max_pages: 10 }
const HOUR = 3_600_000
const DRAWING = {
  id: '9d0c4a52-0000-4000-8000-000000000002',
  target_page_number: 2,
  opens_at: new Date(Date.now() - 25 * HOUR).toISOString(),
  closes_at: new Date(Date.now() - HOUR).toISOString(),
  status: 'illustrating',
  phase: 'processing',
}
const NEXT = {
  id: '9d0c4a52-0000-4000-8000-000000000003',
  target_page_number: 3,
  opens_at: new Date().toISOString(),
  closes_at: new Date(Date.now() + 20 * HOUR).toISOString(),
  status: 'open',
  phase: 'open',
}
const panel = (page: number, n: number) => ({
  id: `p${page}-${n}`,
  panel_index: n,
  image_path: `comics/signal-lost/pages/00${page}/panel-${n}.webp`,
  width: 1024,
  height: 1024,
  alt_text: `Page ${page} panel ${n}`,
  bubbles: [{ kind: 'speech', speaker: 'Mia', text: `Line ${page}.${n}`, anchor_x: 0.25 }],
})
const PAGE_1 = { id: 'p1', page_number: 1, caption: 'The broadcast', summary: 'Mia meets Bolt.', published_at: '2026-12-16T00:00:00Z', round_id: null, panels: [1, 2, 3].map((n) => panel(1, n)) }
const PAGE_2 = { id: 'p2', page_number: 2, caption: 'The hidden door', summary: 'Bolt finds a door.', published_at: '2026-12-17T19:00:00Z', round_id: DRAWING.id, rounds: { target_page_number: 2 }, panels: [1, 2, 3].map((n) => panel(2, n)) }
const CHOICE = [{ rank: 1, label: 'Bolt finds a hidden door', unique_user_count: 12, idea_count: 14 }]

function rest(route: Route, row: unknown) {
  const wantsObject = (route.request().headers()['accept'] ?? '').includes('vnd.pgrst.object')
  return route.fulfill({ json: wantsObject ? row : row ? [row] : [] })
}

test('the next page appears without a reload once it is published', async ({ page }) => {
  await page.clock.install()
  let published = false
  await page.route(/\/(health|api\/)/, (route) => {
    const { pathname } = new URL(route.request().url())
    if (pathname === '/health') return route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } })
    if (pathname === '/api/config') return route.fulfill({ json: { max_idea_chars: 280, ai_status: 'ok' } })
    if (pathname === '/api/time') return route.fulfill({ json: { now: new Date().toISOString() } })
    return route.fulfill({ status: 404, json: { detail: 'not found' } })
  })
  await page.route(`${SUPABASE}/rest/v1/**`, (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/comics')) return rest(route, COMIC)
    if (url.pathname.endsWith('/public_rounds')) return rest(route, published ? NEXT : DRAWING)
    if (url.pathname.endsWith('/clusters')) return route.fulfill({ json: CHOICE })
    if (url.pathname.endsWith('/pages')) {
      const pages = published ? [PAGE_1, PAGE_2] : [PAGE_1]
      const isIndex = !(url.searchParams.get('select') ?? '').includes('bubbles')
      return isIndex ? route.fulfill({ json: pages }) : rest(route, pages.at(-1))
    }
    return route.fulfill({ json: [] })
  })
  await page.route(`${SUPABASE}/storage/v1/object/public/comic-assets/**`, (route) =>
    route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>' }),
  )
  await page.route(`${SUPABASE}/auth/v1/**`, (route) => route.fulfill({ status: 401, json: {} }))

  await page.goto('/')
  await expect(page.getByRole('status').filter({ hasText: 'Drawing the next page…' })).toBeVisible()
  await expect(page.getByTestId('page-label')).toHaveText('Page 1 of 10 · The broadcast')

  // The tick publishes page 2 and opens the round for page 3; the reader polls every minute.
  published = true
  await page.clock.fastForward('01:05')
  await expect(page.getByTestId('page-label')).toHaveText('Page 2 of 10 · The hidden door')
  await expect(page.getByRole('img', { name: 'Page 2 panel 1' })).toBeVisible()
  await expect(page.getByTestId('page-origin')).toHaveText('The crowd chose: Bolt finds a hidden door · 12 people suggested it')
  await expect(page.getByTestId('round-status')).toHaveAttribute('data-phase', 'open')
  await expect(page.getByText('Ideas for page 3 close in')).toBeVisible()
})
