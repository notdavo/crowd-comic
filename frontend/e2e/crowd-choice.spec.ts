import { expect, test, type Route } from '@playwright/test'

// V9 main path against a mocked Supabase + API: after the round closes and the tick groups the
// ideas, a visitor sees what the crowd chose under the page, with supporters and runner-ups.
const SUPABASE = 'http://supabase.test'

const COMIC = { id: 'c1', slug: 'signal-lost', title: 'Signal Lost', premise: 'Mia and Bolt chase a signal.', status: 'active', max_pages: 10 }
const ROUND = {
  id: '9d0c4a52-0000-4000-8000-000000000002',
  target_page_number: 2,
  opens_at: new Date(Date.now() - 25 * 3_600_000).toISOString(),
  closes_at: new Date(Date.now() - 3_600_000).toISOString(),
  status: 'scripting',
  phase: 'processing',
}
const PAGE = { id: 'p1', page_number: 1, caption: 'The broadcast', published_at: '2026-12-16T00:00:00Z', panels: [] }
const CLUSTERS = [
  { rank: 1, label: 'Bolt and Mia find a hidden door', unique_user_count: 12, idea_count: 12 },
  { rank: 2, label: 'A storm darkens the lighthouse', unique_user_count: 5, idea_count: 5 },
  { rank: 3, label: 'Bolt learns to bake bread', unique_user_count: 1, idea_count: 1 },
]

function rest(route: Route, row: unknown) {
  const wantsObject = (route.request().headers()['accept'] ?? '').includes('vnd.pgrst.object')
  return route.fulfill({ json: wantsObject ? row : row ? [row] : [] })
}

test('a visitor sees the crowd’s choice once the round is grouped', async ({ page }) => {
  const clusterQueries: URLSearchParams[] = []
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
    if (url.pathname.endsWith('/public_rounds')) return rest(route, ROUND)
    if (url.pathname.endsWith('/clusters')) {
      clusterQueries.push(url.searchParams)
      return route.fulfill({ json: CLUSTERS })
    }
    if (url.pathname.endsWith('/pages')) {
      const isIndex = !(url.searchParams.get('select') ?? '').includes('bubbles')
      return isIndex ? route.fulfill({ json: [PAGE] }) : rest(route, PAGE)
    }
    return route.fulfill({ json: [] })
  })
  await page.route(`${SUPABASE}/auth/v1/**`, (route) => route.fulfill({ status: 401, json: {} }))

  await page.goto('/')
  const choice = page.getByRole('region', { name: "The crowd's choice" })
  await expect(choice).toBeVisible()
  await expect(choice.getByTestId('crowd-choice-label')).toHaveText('Bolt and Mia find a hidden door')
  await expect(choice.getByTestId('crowd-choice-count')).toHaveText('12 people suggested this. It happens on page 2.')
  await expect(choice.getByTestId('crowd-runner-ups')).toContainText('A storm darkens the lighthouse · 5 people')
  await expect(page.getByTestId('round-status')).toHaveAttribute('data-phase', 'processing')
  // The idea box is gone once the round is closed.
  await expect(page.getByRole('textbox')).toHaveCount(0)
  expect(clusterQueries[0].get('round_id')).toBe(`eq.${ROUND.id}`)
  expect(clusterQueries[0].get('select')).toBe('rank,label,unique_user_count,idea_count')
})
