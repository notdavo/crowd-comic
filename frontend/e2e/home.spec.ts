import { expect, test } from '@playwright/test'

// The built app runs against a mocked API (no backend, no DB, no cost).
test('home page shows API status and idea length', async ({ page }) => {
  await page.route('http://api.test/health', (route) =>
    route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } }),
  )
  await page.route('http://api.test/api/config', (route) => route.fulfill({ json: { max_idea_chars: 280 } }))

  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'CrowdComic' })).toBeVisible()
  await expect(page.getByTestId('api-status')).toHaveText('Online')
  await expect(page.getByTestId('max-idea-chars')).toHaveText('Up to 280 characters')
})

test('unknown routes render the SPA not-found page', async ({ page }) => {
  await page.route('http://api.test/**', (route) => route.abort())
  await page.goto('/some/deep/link')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
})
