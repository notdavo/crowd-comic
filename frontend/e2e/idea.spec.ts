import { expect, test, type Page, type Route } from '@playwright/test'

// V5 main path against a mocked Supabase + API: a visitor sees the locked idea box, signs in,
// sends one idea and sees it on file; a reload keeps it. No real accounts, DB or cost.
const SUPABASE = 'http://supabase.test'

function b64url(obj: object): string {
  return Buffer.from(JSON.stringify(obj)).toString('base64url')
}

const now = Math.floor(Date.now() / 1000)
const USER = { id: '0b7a3c1e-1111-4222-8333-444455556666', aud: 'authenticated', role: 'authenticated', email: 'ana@example.com' }
const TOKEN = `${b64url({ alg: 'ES256', typ: 'JWT', kid: 'e2e' })}.${b64url({ sub: USER.id, aud: 'authenticated', role: 'authenticated', exp: now + 3600, iat: now, email: USER.email })}.sig`

const COMIC = { id: 'c1', slug: 'signal-lost', title: 'Signal Lost', premise: 'Mia and Bolt chase a signal.', status: 'active', max_pages: 10 }
const ROUND = {
  id: '9d0c4a52-0000-4000-8000-000000000002',
  target_page_number: 2,
  opens_at: new Date(Date.now() - 3_600_000).toISOString(),
  closes_at: new Date(Date.now() + 6 * 3_600_000).toISOString(),
  status: 'open',
  phase: 'open',
}

const PAGE = { id: 'p1', page_number: 1, caption: 'The broadcast', published_at: '2026-12-16T00:00:00Z', panels: [] }

function rest(route: Route, row: unknown) {
  const wantsObject = (route.request().headers()['accept'] ?? '').includes('vnd.pgrst.object')
  return route.fulfill({ json: wantsObject ? row : row ? [row] : [] })
}

async function mockBackend(page: Page) {
  type Saved = { id: string; round_id: string; body: string; status: string; created_at: string; reason: string | null; attempts_left: number }
  let saved: Saved | null = null
  const rejected: Saved[] = []
  const posts: unknown[] = []
  await page.route(/\/(health|api\/)/, async (route) => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    const authed = req.headers()['authorization'] === `Bearer ${TOKEN}`
    if (pathname === '/health') return route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } })
    if (pathname === '/api/config') return route.fulfill({ json: { max_idea_chars: 280 } })
    if (pathname === '/api/time') return route.fulfill({ json: { now: new Date().toISOString() } })
    if (pathname === '/api/me') {
      return authed
        ? route.fulfill({ json: { id: USER.id, email: USER.email, display_name: 'Ana Ink', role: 'user', created_at: '2026-12-16T00:00:00Z' } })
        : route.fulfill({ status: 401, json: { detail: 'not signed in' } })
    }
    if (pathname === `/api/rounds/${ROUND.id}/submissions/me`) {
      return authed
        ? route.fulfill({ json: saved ?? rejected.at(-1) ?? null })
        : route.fulfill({ status: 401, json: { detail: 'not signed in' } })
    }
    if (pathname === `/api/rounds/${ROUND.id}/submissions` && req.method() === 'POST') {
      if (!authed) return route.fulfill({ status: 401, json: { detail: 'not signed in' } })
      posts.push(req.postDataJSON())
      if (saved) return route.fulfill({ status: 409, json: { detail: { code: 'already_submitted', message: 'Already sent.' } } })
      const body = (req.postDataJSON() as { body: string }).body.replace(/\s+/g, ' ').trim()
      const created_at = new Date().toISOString()
      const attempts_left = 3 - rejected.length
      if (body.includes('fake-reject')) {
        // V7: moderation turns it down with a reason; the slot stays free (D6).
        const reason = 'it attacks people for who they are'
        rejected.push({ id: `r${rejected.length}`, round_id: ROUND.id, body, status: 'rejected', created_at, reason, attempts_left: attempts_left - 1 })
        const message = `This idea can't be used: ${reason}. Try a different one (${attempts_left - 1} tries left this round).`
        return route.fulfill({ status: 422, json: { detail: { code: 'moderation_rejected', message, attempts_left: attempts_left - 1 } } })
      }
      saved = { id: 's1', round_id: ROUND.id, body, status: 'accepted', created_at, reason: null, attempts_left }
      return route.fulfill({ status: 201, json: saved })
    }
    return route.fulfill({ status: 404, json: { detail: 'not found' } })
  })
  await page.route(`${SUPABASE}/rest/v1/**`, (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/comics')) return rest(route, COMIC)
    if (url.pathname.endsWith('/public_rounds')) return rest(route, ROUND)
    if (url.pathname.endsWith('/pages')) {
      const isIndex = !(url.searchParams.get('select') ?? '').includes('bubbles')
      return isIndex ? route.fulfill({ json: [PAGE] }) : rest(route, PAGE)
    }
    return route.fulfill({ json: [] })
  })
  await page.route(`${SUPABASE}/auth/v1/token?grant_type=password`, (route) =>
    route.fulfill({
      json: { access_token: TOKEN, token_type: 'bearer', expires_in: 3600, expires_at: now + 3600, refresh_token: 'r1', user: USER },
    }),
  )
  return posts
}

test('a visitor signs in from the locked box and sends one idea', async ({ page }) => {
  const posts = await mockBackend(page)
  await page.goto('/c/signal-lost')

  const box = page.getByTestId('idea-form')
  await expect(box).toHaveAttribute('data-state', 'locked')
  // Read first, then suggest: the box comes after the comic page.
  const comicBox = await page.getByTestId('comic-page').boundingBox()
  const ideaBox = await box.boundingBox()
  expect(ideaBox!.y).toBeGreaterThan(comicBox!.y + comicBox!.height - 1)
  await box.getByRole('link', { name: 'Sign in to suggest an idea' }).click()
  await expect(page).toHaveURL(/\/signin\?next=%2Fc%2Fsignal-lost$/)

  await page.getByLabel('Email').fill('ana@example.com')
  await page.getByLabel('Password').fill('correct-horse')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/c\/signal-lost$/)

  const field = page.getByRole('textbox', { name: 'What should happen on page 2?' })
  await field.fill('Bolt finds   the signal inside the lighthouse')
  await expect(page.getByTestId('idea-count')).toHaveText('43/280')
  await page.getByRole('button', { name: 'Send my idea' }).click()

  await expect(page.getByTestId('my-idea')).toHaveText('Bolt finds the signal inside the lighthouse')
  expect(posts).toEqual([{ body: 'Bolt finds   the signal inside the lighthouse' }])

  await page.reload() // the idea on file is read back from the API
  await expect(page.getByTestId('my-idea')).toHaveText('Bolt finds the signal inside the lighthouse')
  await expect(page.getByRole('button', { name: 'Send my idea' })).toHaveCount(0)
})

test('a rejected idea explains why and the person sends a different one', async ({ page }) => {
  const posts = await mockBackend(page)
  await page.goto('/signin?next=%2Fc%2Fsignal-lost')
  await page.getByLabel('Email').fill('ana@example.com')
  await page.getByLabel('Password').fill('correct-horse')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/c\/signal-lost$/)

  const field = page.getByRole('textbox', { name: 'What should happen on page 2?' })
  await field.fill('A fake-reject idea for the page')
  await page.getByRole('button', { name: 'Send my idea' }).click()
  await expect(page.getByRole('alert')).toContainText('attacks people for who they are')
  await expect(page.getByRole('alert')).toContainText('2 tries left this round')
  await expect(field).toHaveValue('A fake-reject idea for the page')

  await page.reload() // the rejection is on file: its reason shows above a fresh form
  await expect(page.getByTestId('rejection')).toContainText('2 tries left this round')
  await field.fill('Bolt finds the signal inside the lighthouse')
  await page.getByRole('button', { name: 'Send my idea' }).click()
  await expect(page.getByTestId('my-idea')).toHaveText('Bolt finds the signal inside the lighthouse')
  expect(posts).toHaveLength(2)
})
