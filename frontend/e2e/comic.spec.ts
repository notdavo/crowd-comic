import { expect, test, type Page, type Route } from '@playwright/test'

// Reads go straight to Supabase (REST + Storage). The build points at a fake Supabase origin
// (playwright.config.ts) and every call is mocked here: no network, no DB, no cost.
const SUPABASE = 'http://supabase.test'

// 1x1 white PNG; the panel's aspect ratio comes from the row's width/height, not the file.
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==',
  'base64',
)

const COMIC = {
  id: 'c1',
  slug: 'signal-lost',
  title: 'Signal Lost',
  premise: 'Mia and Bolt chase a signal.',
  status: 'active',
  max_pages: 10,
}

const PAGE = {
  id: 'p1',
  page_number: 1,
  caption: 'The broadcast',
  summary: 'Mia hears a voice on her broken radio; Bolt falls from the sky.',
  published_at: '2026-12-16T00:00:00Z',
  panels: [1, 2, 3].map((n) => ({
    id: `panel-${n}`,
    panel_index: n,
    image_path: `comics/signal-lost/pages/001/panel-${n}.png`,
    width: 1024,
    height: 1024,
    alt_text: `Panel ${n} description`,
    bubbles:
      n === 1
        ? [
            { kind: 'caption', text: 'Night one.' },
            { kind: 'speech', speaker: 'Mia', text: 'Hello? Is someone there?', anchor_x: 0.35 },
          ]
        : [{ kind: 'speech', speaker: 'Bolt', text: `Beep ${n}.`, anchor_x: 0.6 }],
  })),
}

/** Pages 1..n of the same comic; each has its own caption so the reader shows which one is open. */
const pagesUpTo = (n: number) =>
  Array.from({ length: n }, (_, i) => ({ ...PAGE, id: `p${i + 1}`, page_number: i + 1, caption: `Caption ${i + 1}` }))

/** PostgREST returns an object for `Accept: application/vnd.pgrst.object+json`, else an array. */
function rest(route: Route, row: unknown) {
  const wantsObject = (route.request().headers()['accept'] ?? '').includes('vnd.pgrst.object')
  return route.fulfill({ json: wantsObject ? row : row ? [row] : [] })
}

async function mockBackend(
  page: Page,
  opts: { comic?: unknown; page?: unknown; pages?: (typeof PAGE)[]; round?: unknown; serverNow?: () => number } = {},
) {
  const selects: string[] = []
  await page.route(/\/(health|api\/)/, (r) => {
    const { pathname } = new URL(r.request().url())
    if (pathname === '/api/time' && opts.serverNow) return r.fulfill({ json: { now: new Date(opts.serverNow()).toISOString() } })
    return r.abort()
  })
  await page.route(`${SUPABASE}/rest/v1/**`, (route) => {
    const url = new URL(route.request().url())
    selects.push(url.searchParams.get('select') ?? '')
    if (url.pathname.endsWith('/comics')) {
      const slug = url.searchParams.get('slug') // eq.<slug> on deep links
      if ('comic' in opts) return rest(route, opts.comic)
      return rest(route, !slug || slug === `eq.${COMIC.slug}` ? COMIC : null)
    }
    if (url.pathname.endsWith('/pages')) {
      if ('page' in opts) return rest(route, opts.page)
      const pages = opts.pages ?? [PAGE]
      const isIndex = !(url.searchParams.get('select') ?? '').includes('bubbles')
      if (isIndex) return route.fulfill({ json: pages }) // the thumbnail index: no bubbles
      const n = url.searchParams.get('page_number') // eq.<n> on deep links, absent for "latest"
      return rest(route, n ? (pages.find((p) => `eq.${p.page_number}` === n) ?? null) : pages.at(-1))
    }
    if (url.pathname.endsWith('/public_rounds') && 'round' in opts) return rest(route, opts.round)
    return route.fulfill({ status: 404, json: {} })
  })
  await page.route(`${SUPABASE}/storage/v1/object/public/comic-assets/**`, (route) =>
    route.fulfill({ body: PNG, contentType: 'image/png' }),
  )
  return selects
}

test('a visitor reads the current page with speech bubbles', async ({ page }) => {
  const selects = await mockBackend(page)
  await page.goto('/')

  await expect(page.getByRole('heading', { name: 'Signal Lost' })).toBeVisible()
  const reader = page.getByTestId('comic-page')
  await expect(reader.getByText('Page 1 of 10 · The broadcast')).toBeVisible()
  await expect(page.getByText('The story', { exact: true })).toBeVisible()
  await expect(reader.getByTestId('page-summary')).toContainText('Page 1 summary')
  await expect(reader.getByTestId('page-summary')).toContainText('Bolt falls from the sky.')

  const panels = reader.getByTestId('panel')
  await expect(panels).toHaveCount(3)
  for (const n of [1, 2, 3]) {
    const img = page.getByRole('img', { name: `Panel ${n} description` })
    await expect(img).toBeVisible()
    await expect(img).toHaveAttribute('src', `${SUPABASE}/storage/v1/object/public/comic-assets/comics/signal-lost/pages/001/panel-${n}.png`)
    await expect(img).toHaveJSProperty('complete', true)
    await expect(img).not.toHaveJSProperty('naturalWidth', 0)
  }
  await expect(panels.nth(0).getByTestId('bubble')).toHaveCount(2)
  await expect(panels.nth(0).locator('svg text').nth(1)).toContainText('Hello?')

  // Column-level grants: the client must always name its columns.
  expect(selects.length).toBeGreaterThanOrEqual(2)
  for (const s of selects) expect(s).not.toContain('*')
})

test('a lettered page fills a phone screen, zooms to full size on tap, and reads as text', async ({ page }) => {
  const lettered = {
    ...PAGE,
    id: 'p3',
    page_number: 3,
    caption: 'The door',
    layout: 'lettered',
    rounds: { target_page_number: 3 },
    transcript: [
      { panel: 1, description: 'Mia at the lighthouse door.', lines: [{ kind: 'narration', text: 'Midnight.' }, { kind: 'speech', speaker: 'Mia', text: 'Who is there?' }] },
    ],
    panels: [
      { id: 'pg3', panel_index: 1, image_path: 'comics/signal-lost/pages/003/page.webp', width: 1024, height: 1536, alt_text: 'Comic page 3, in six panels.', bubbles: [] },
    ],
  }
  await mockBackend(page, { pages: [lettered as unknown as typeof PAGE] })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')

  const open = page.getByRole('button', { name: 'Page 3, “The door”: open full size' })
  await expect(open).toBeVisible()
  await expect(page.getByTestId('panel')).toHaveCount(0)
  const fit = (await open.boundingBox())!
  expect(fit.width).toBeGreaterThan(300)
  expect(fit.height / fit.width).toBeCloseTo(1.5, 1)

  await open.click()
  const viewer = page.getByRole('dialog', { name: 'Page 3, “The door”, full size' })
  await expect(viewer).toBeVisible()
  const big = (await viewer.getByRole('img').boundingBox())!
  expect(big.width).toBeGreaterThanOrEqual(1024) // wider than the phone: the lettering is readable
  await viewer.getByRole('button', { name: 'Close' }).click()
  await expect(viewer).toBeHidden()

  await page.getByText('Read this page as text').click()
  await expect(page.getByTestId('page-transcript')).toContainText('Mia says: Who is there?')
})

test('panels stack on a phone and sit in a row on desktop', async ({ page }) => {
  await mockBackend(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const panels = page.getByTestId('panel')
  await expect(panels).toHaveCount(3)
  const [a, b] = [await panels.nth(0).boundingBox(), await panels.nth(1).boundingBox()]
  expect(b!.y).toBeGreaterThanOrEqual(a!.y + a!.height)

  await page.setViewportSize({ width: 1280, height: 900 })
  const [c, d] = [await panels.nth(0).boundingBox(), await panels.nth(1).boundingBox()]
  expect(d!.y).toBeCloseTo(c!.y, 0)
  expect(d!.x).toBeGreaterThan(c!.x + c!.width - 1)
})

test('shows a friendly message when no comic is running', async ({ page }) => {
  await mockBackend(page, { comic: null })
  await page.goto('/')
  await expect(page.getByText('No comic is running yet.')).toBeVisible()
})

test('shows a retry when Supabase is unreachable', async ({ page }) => {
  await page.route(/\/(health|api\/)/, (r) => r.abort())
  await page.route(`${SUPABASE}/**`, (r) => r.abort())
  await page.goto('/')
  // Query + client retries with backoff run first, so allow time.
  await expect(page.getByText("Couldn't load the comic.")).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

test('a visitor opens a deep link, browses with the keyboard and the thumbnail index', async ({ page }) => {
  await mockBackend(page, { pages: pagesUpTo(3) })
  await page.goto('/c/signal-lost/p/2') // a full page load: the SPA must serve the deep link
  const label = page.getByTestId('page-label')
  await expect(label).toHaveText('Page 2 of 10 · Caption 2')
  await expect(page).toHaveTitle('Page 2 · Signal Lost · CrowdComic')

  await page.keyboard.press('ArrowRight')
  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/3$/)
  await expect(label).toHaveText('Page 3 of 10 · Caption 3')
  await expect(page.getByRole('link', { name: /Next page/ })).toHaveCount(0)

  await page.getByRole('link', { name: 'Previous page (2)' }).click()
  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/2$/)
  await expect(label).toHaveText('Page 2 of 10 · Caption 2')
  await page.keyboard.press('ArrowLeft')
  await expect(label).toHaveText('Page 1 of 10 · Caption 1')

  const index = page.getByRole('navigation', { name: 'All pages' })
  await expect(index.getByRole('link')).toHaveCount(3)
  await index.getByRole('link', { name: 'Page 3' }).click()
  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/3$/)
  await expect(index.locator('[aria-current="page"]')).toHaveText('Page 3')

  await page.goBack() // history works like any site
  await expect(label).toHaveText('Page 1 of 10 · Caption 1')
})

test('the home page shows the latest page and links back to page 1', async ({ page }) => {
  await mockBackend(page, { pages: pagesUpTo(3) })
  await page.goto('/')
  await expect(page.getByTestId('page-label')).toHaveText('Page 3 of 10 · Caption 3')
  await page.getByRole('navigation', { name: 'All pages' }).getByRole('link', { name: 'Page 1' }).click()
  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/1$/)
  await expect(page.getByTestId('page-label')).toHaveText('Page 1 of 10 · Caption 1')
})

test('unknown pages and comics get a friendly not-found', async ({ page }) => {
  await mockBackend(page, { pages: pagesUpTo(2) })
  await page.goto('/c/signal-lost/p/9')
  await expect(page.getByText("Page 9 isn't published.")).toBeVisible()
  await page.getByRole('link', { name: 'Go to the latest page' }).click()
  await expect(page.getByTestId('page-label')).toHaveText('Page 2 of 10 · Caption 2')

  await page.goto('/c/someone-else')
  await expect(page.getByText('Comic not found.')).toBeVisible()
  await page.goto('/c/signal-lost/p/abc')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
})

test('a visitor sees a live countdown to the round close, corrected by the server clock', async ({ page }) => {
  const browserNow = Date.parse('2026-12-16T17:00:00Z')
  const skew = 10 * 60_000 // the visitor's clock is 10 minutes behind the server
  const closesAt = browserNow + 60 * 60_000 // 1 h on the visitor's clock = 50 min for real
  await page.clock.install({ time: browserNow })
  const selects = await mockBackend(page, {
    serverNow: () => browserNow + skew,
    round: {
      id: 'r1',
      target_page_number: 2,
      opens_at: '2026-12-16T00:00:00Z',
      closes_at: new Date(closesAt).toISOString(),
      status: 'open',
      phase: 'open',
    },
  })
  await page.goto('/')

  const status = page.getByTestId('round-status')
  await expect(status).toContainText('Ideas for page 2 close in')
  await expect(page.getByRole('timer')).toHaveText(/^(49|50):\d\d$/)
  expect(selects).toContain('id,target_page_number,page_count,opens_at,closes_at,status,phase')

  // Past the corrected close: the round reads as closed without waiting for the database.
  await page.clock.fastForward('51:00')
  await expect(status).toHaveAttribute('data-phase', 'processing')
  await expect(status.getByRole('status')).toHaveText('Round closed. Page 2 is being made.')
})
