import { expect, test } from '@playwright/test'

// The built app calls its own origin; the API is mocked (no backend, no DB, no cost).
test('home page shows API status and idea length', async ({ page }) => {
  await page.route('**/health', (route) =>
    route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } }),
  )
  await page.route('**/api/config', (route) => route.fulfill({ json: { max_idea_chars: 280 } }))

  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'CrowdComic' })).toBeVisible()
  await expect(page.getByTestId('api-status')).toHaveText('Online')
  await expect(page.getByTestId('max-idea-chars')).toHaveText('Up to 280 characters')
})

test('a paused AI shows the delay banner, and the page still reads', async ({ page }) => {
  await page.route('**/health', (route) =>
    route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } }),
  )
  await page.route('**/api/config', (route) =>
    route.fulfill({ json: { max_idea_chars: 280, ai_status: 'budget_exhausted' } }),
  )
  await page.goto('/')
  const banner = page.getByTestId('ai-status-banner')
  await expect(banner).toContainText("Today's drawing budget is used up.")
  await expect(banner).toContainText('Reading still works')
  await expect(page.getByRole('heading', { name: 'CrowdComic' })).toBeVisible()
})

test('unknown routes render the SPA not-found page', async ({ page }) => {
  await page.route(/\/(health|api\/)/, (route) => route.abort())
  await page.goto('/some/deep/link')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
})

test('API calls stay on the site origin', async ({ page, baseURL }) => {
  const origins = new Set<string>()
  await page.route(/\/(health|api\/)/, (route) => {
    const url = new URL(route.request().url())
    origins.add(url.origin)
    return route.fulfill({
      json:
        url.pathname === '/health'
          ? { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' }
          : { max_idea_chars: 280 },
    })
  })
  await page.goto('/')
  await expect(page.getByTestId('max-idea-chars')).toHaveText('Up to 280 characters')
  expect([...origins]).toEqual([new URL(baseURL!).origin])
})
