import { expect, test, type Page } from '@playwright/test'

// Main auth path against a mocked Supabase Auth + API: no real accounts, no emails, no cost.
const SUPABASE = 'http://supabase.test'

function b64url(obj: object): string {
  return Buffer.from(JSON.stringify(obj)).toString('base64url')
}

const now = Math.floor(Date.now() / 1000)
const USER = { id: '0b7a3c1e-1111-4222-8333-444455556666', aud: 'authenticated', role: 'authenticated', email: 'ana@example.com' }
// Shaped like a Supabase access token; the mocked API checks it, nothing verifies the signature.
const TOKEN = `${b64url({ alg: 'ES256', typ: 'JWT', kid: 'e2e' })}.${b64url({ sub: USER.id, aud: 'authenticated', role: 'authenticated', exp: now + 3600, iat: now, email: USER.email })}.sig`

async function mockBackend(page: Page) {
  await page.route(/\/(health|api\/)/, (route) => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/me') {
      const ok = route.request().headers()['authorization'] === `Bearer ${TOKEN}`
      return ok
        ? route.fulfill({ json: { id: USER.id, email: USER.email, display_name: 'Ana Ink', role: 'user', created_at: '2026-12-16T00:00:00Z' } })
        : route.fulfill({ status: 401, json: { detail: 'not signed in' } })
    }
    if (url.pathname === '/health') return route.fulfill({ json: { status: 'ok', db: 'ok', ai_mode: 'fake', version: '0.1.0' } })
    return route.fulfill({ json: { max_idea_chars: 280 } })
  })
  // The comic itself isn't under test: empty REST answers.
  await page.route(`${SUPABASE}/rest/v1/**`, (route) => route.fulfill({ json: [] }))
}

test('sign in from a comic page, come back to it, sign out', async ({ page }) => {
  await mockBackend(page)
  let signInBody: unknown = null
  await page.route(`${SUPABASE}/auth/v1/token?grant_type=password`, (route) => {
    signInBody = route.request().postDataJSON()
    return route.fulfill({
      json: { access_token: TOKEN, token_type: 'bearer', expires_in: 3600, expires_at: now + 3600, refresh_token: 'r1', user: USER },
    })
  })
  await page.route(`${SUPABASE}/auth/v1/logout**`, (route) => route.fulfill({ status: 204 }))

  await page.goto('/c/signal-lost/p/1')
  await page.getByRole('link', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/signin\?next=%2Fc%2Fsignal-lost%2Fp%2F1$/)

  await page.getByLabel('Email').fill('ana@example.com')
  await page.getByLabel('Password').fill('correct-horse')
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/1$/)
  await expect(page.getByTestId('user-name')).toHaveText('Ana Ink')
  expect(signInBody).toMatchObject({ email: 'ana@example.com', password: 'correct-horse' })

  await page.reload() // the session survives a reload
  await expect(page.getByTestId('user-name')).toHaveText('Ana Ink')

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('link', { name: 'Sign in' })).toBeVisible()
})

test('sign up asks the new user to confirm their email', async ({ page }) => {
  await mockBackend(page)
  let body: { data?: { display_name?: string } } = {}
  let redirectTo: string | null = null
  await page.route(`${SUPABASE}/auth/v1/signup**`, (route) => {
    body = route.request().postDataJSON()
    redirectTo = new URL(route.request().url()).searchParams.get('redirect_to')
    // Confirmation on: a user but no session.
    return route.fulfill({ json: { ...USER, identities: [{ id: '1' }], confirmation_sent_at: new Date().toISOString() } })
  })

  await page.goto('/signin?mode=signup&next=%2Fc%2Fsignal-lost')
  await page.getByLabel('Display name').fill('Ana Ink')
  await page.getByLabel('Email').fill('ana@example.com')
  await page.getByLabel('Password').fill('correct-horse')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible()
  expect(body.data?.display_name).toBe('Ana Ink')
  expect(redirectTo).toBe('http://localhost:4173/c/signal-lost')
})

test('continue with Google returns to the comic page signed in', async ({ page }) => {
  await mockBackend(page)
  let redirectTo: string | null = null
  // Stand-in for Supabase + Google: the authorize endpoint sends the browser straight back with a
  // session in the fragment (implicit flow), like a real consent would.
  await page.route(`${SUPABASE}/auth/v1/authorize**`, (route) => {
    const url = new URL(route.request().url())
    expect(url.searchParams.get('provider')).toBe('google')
    redirectTo = url.searchParams.get('redirect_to')
    const hash = new URLSearchParams({
      access_token: TOKEN, refresh_token: 'r1', expires_in: '3600', expires_at: String(now + 3600), token_type: 'bearer',
    })
    return route.fulfill({ status: 302, headers: { location: `${redirectTo}#${hash}` } })
  })
  await page.route(`${SUPABASE}/auth/v1/user**`, (route) => route.fulfill({ json: USER }))

  await page.goto('/signin?next=%2Fc%2Fsignal-lost%2Fp%2F1')
  await page.getByRole('button', { name: 'Continue with Google' }).click()

  await expect(page).toHaveURL(/\/c\/signal-lost\/p\/1#?$/) // token removed from the fragment
  await expect(page.getByTestId('user-name')).toHaveText('Ana Ink')
  expect(redirectTo).toBe('http://localhost:4173/c/signal-lost/p/1')
})

test('a cancelled Google sign-in explains itself', async ({ page }) => {
  await mockBackend(page)
  await page.goto('/c/signal-lost/p/1#error=access_denied&error_description=The+user+denied+access')
  await expect(page).toHaveURL(/\/signin\?auth=failed&next=%2Fc%2Fsignal-lost%2Fp%2F1$/)
  await expect(page.getByRole('status')).toHaveText('Sign-in didn’t finish. Please try again.')
})
