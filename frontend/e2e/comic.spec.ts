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

/** PostgREST returns an object for `Accept: application/vnd.pgrst.object+json`, else an array. */
function rest(route: Route, row: unknown) {
  const wantsObject = (route.request().headers()['accept'] ?? '').includes('vnd.pgrst.object')
  return route.fulfill({ json: wantsObject ? row : row ? [row] : [] })
}

async function mockBackend(page: Page, opts: { comic?: unknown; page?: unknown } = {}) {
  const selects: string[] = []
  await page.route(/\/(health|api\/)/, (r) => r.abort())
  await page.route(`${SUPABASE}/rest/v1/**`, (route) => {
    const url = new URL(route.request().url())
    selects.push(url.searchParams.get('select') ?? '')
    if (url.pathname.endsWith('/comics')) return rest(route, 'comic' in opts ? opts.comic : COMIC)
    if (url.pathname.endsWith('/pages')) return rest(route, 'page' in opts ? opts.page : PAGE)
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
