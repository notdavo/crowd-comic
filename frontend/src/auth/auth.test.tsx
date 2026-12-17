import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '../router'
import { safeNext, signInPath } from './hooks'

// A stand-in for supabase-js auth: state lives here, tests drive it.
const fake = vi.hoisted(() => {
  type Listener = (event: string, session: unknown) => void
  const state = {
    session: null as unknown,
    listeners: new Set<Listener>(),
    emit(event: string, session: unknown) {
      state.session = session
      state.listeners.forEach((l) => l(event, session))
    },
  }
  return state
})

const auth = {
  getSession: vi.fn(async () => ({ data: { session: fake.session }, error: null })),
  onAuthStateChange: vi.fn((cb: (event: AuthChangeEvent, session: Session | null) => void) => {
    const l = cb as (event: string, session: unknown) => void
    fake.listeners.add(l)
    return { data: { subscription: { unsubscribe: () => fake.listeners.delete(l) } } }
  }),
  signInWithPassword: vi.fn(),
  signInWithOAuth: vi.fn(),
  signUp: vi.fn(),
  signOut: vi.fn(async () => {
    fake.emit('SIGNED_OUT', null)
    return { error: null }
  }),
  resend: vi.fn(async () => ({ data: {}, error: null })),
}

vi.mock('../lib/supabase', () => ({
  isSupabaseConfigured: () => true,
  getSupabase: () => ({ auth }),
}))

vi.mock('../comic/api', () => ({
  fetchCurrentComic: async () => null,
  fetchComicBySlug: async () => null,
  fetchPage: async () => null,
  fetchPageIndex: async () => [],
}))

function session(token = 'tok-1'): Session {
  return { access_token: token, user: { id: 'u1', email: 'ana@example.com' } } as unknown as Session
}

const ME = {
  id: 'u1',
  email: 'ana@example.com',
  display_name: 'Ana Ink',
  role: 'user',
  created_at: '2026-12-16T00:00:00Z',
}

/** /api/me answers per the bearer token; everything else the page asks for is harmless. */
function mockApi(meStatus = 200) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://localhost').pathname
    if (path === '/api/me') {
      const authz = new Headers(init?.headers).get('Authorization')
      if (authz !== 'Bearer tok-1') return new Response(JSON.stringify({ detail: 'nope' }), { status: 401 })
      return new Response(JSON.stringify(meStatus === 200 ? ME : { detail: 'x' }), { status: meStatus })
    }
    if (path === '/health') return new Response(JSON.stringify({ status: 'ok', db: 'ok', ai_mode: 'fake', version: '0' }))
    if (path === '/api/config') return new Response(JSON.stringify({ max_idea_chars: 280 }))
    throw new TypeError('offline')
  })
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => {
  fake.session = null
  fake.listeners.clear()
  auth.signInWithPassword.mockReset()
  auth.signUp.mockReset()
  auth.signInWithOAuth.mockReset()
})

describe('safeNext', () => {
  it.each([
    ['/c/x/p/2', '/c/x/p/2'],
    [null, '/'],
    ['https://evil.example', '/'],
    ['//evil.example', '/'],
    ['/\\evil.example', '/'],
    ['c/x', '/'],
  ])('%s -> %s', (given, want) => expect(safeNext(given)).toBe(want))

  it('builds the sign-in link', () => {
    expect(signInPath('/')).toBe('/signin')
    expect(signInPath('/c/a/p/2')).toBe('/signin?next=%2Fc%2Fa%2Fp%2F2')
  })
})

describe('header', () => {
  it('offers sign-in that returns to the current page', async () => {
    mockApi()
    renderAt('/c/signal-lost/p/2')
    const link = await screen.findByRole('link', { name: 'Sign in' })
    expect(link).toHaveAttribute('href', '/signin?next=%2Fc%2Fsignal-lost%2Fp%2F2')
  })

  it('shows the display name from /api/me and signs out', async () => {
    const fetchSpy = mockApi()
    fake.session = session()
    renderAt('/')
    expect(await screen.findByTestId('user-name')).toHaveTextContent('Ana Ink')
    const meCall = fetchSpy.mock.calls.find(([u]) => String(u).endsWith('/api/me'))
    expect(new Headers(meCall?.[1]?.headers).get('Authorization')).toBe('Bearer tok-1')

    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' })
    expect(await screen.findByRole('link', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('drops a session the API rejects', async () => {
    mockApi()
    fake.session = session('stale')
    renderAt('/')
    expect(await screen.findByRole('link', { name: 'Sign in' })).toBeInTheDocument()
    expect(auth.signOut).toHaveBeenCalled()
  })
})

describe('sign-in page', () => {
  async function fill(fields: Record<string, string>) {
    for (const [label, value] of Object.entries(fields)) {
      await userEvent.type(screen.getByLabelText(label), value)
    }
  }

  it('signs in and returns to the comic page', async () => {
    mockApi()
    auth.signInWithPassword.mockImplementation(async () => {
      fake.emit('SIGNED_IN', session())
      return { data: { session: session() }, error: null }
    })
    const router = renderAt('/signin?next=%2Fc%2Fsignal-lost%2Fp%2F2')
    await fill({ Email: 'ana@example.com', Password: 'correct-horse' })
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/c/signal-lost/p/2'))
    expect(auth.signInWithPassword).toHaveBeenCalledWith({ email: 'ana@example.com', password: 'correct-horse' })
    expect(await screen.findByTestId('user-name')).toHaveTextContent('Ana Ink')
  })

  it('never redirects off-site', async () => {
    mockApi()
    fake.session = session()
    const router = renderAt('/signin?next=https%3A%2F%2Fevil.example')
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('explains wrong credentials', async () => {
    mockApi()
    auth.signInWithPassword.mockResolvedValue({ data: {}, error: { code: 'invalid_credentials' } })
    renderAt('/signin')
    await fill({ Email: 'ana@example.com', Password: 'nope-nope' })
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password.')
  })

  it('sends an unconfirmed user to the confirm step, which can resend', async () => {
    mockApi()
    auth.signInWithPassword.mockResolvedValue({ data: {}, error: { code: 'email_not_confirmed' } })
    renderAt('/signin')
    await fill({ Email: 'ana@example.com', Password: 'correct-horse' })
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Check your inbox' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Send the email again' }))
    expect(auth.resend).toHaveBeenCalledWith({
      type: 'signup',
      email: 'ana@example.com',
      options: { emailRedirectTo: `${window.location.origin}/` },
    })
    expect(await screen.findByRole('status')).toHaveTextContent('Sent.')
  })

  it('signs up with a display name and asks to confirm the email', async () => {
    mockApi()
    auth.signUp.mockResolvedValue({ data: { user: { id: 'u1' }, session: null }, error: null })
    renderAt('/signin?mode=signup&next=%2Fc%2Fsignal-lost')
    expect(screen.getByRole('heading', { name: 'Create your account' })).toBeInTheDocument()
    await fill({ 'Display name': ' Ana Ink ', Email: 'ana@example.com', Password: 'correct-horse' })
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('heading', { name: 'Check your inbox' })).toBeInTheDocument()
    expect(auth.signUp).toHaveBeenCalledWith({
      email: 'ana@example.com',
      password: 'correct-horse',
      options: { emailRedirectTo: `${window.location.origin}/c/signal-lost`, data: { display_name: 'Ana Ink' } },
    })
  })

  it('shows a message for an expired email link', async () => {
    mockApi()
    renderAt('/signin?link=expired')
    expect(await screen.findByRole('status')).toHaveTextContent('expired')
  })

  it('continues with Google and asks to come back to the comic page', async () => {
    mockApi()
    auth.signInWithOAuth.mockResolvedValue({ data: { provider: 'google', url: 'https://x' }, error: null })
    renderAt('/signin?next=%2Fc%2Fsignal-lost%2Fp%2F2')
    await userEvent.click(screen.getByRole('button', { name: 'Continue with Google' }))
    expect(auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/c/signal-lost/p/2` },
    })
    // The browser is leaving for Google: no second click while it goes.
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeDisabled()
  })

  it('never sends Google off-site', async () => {
    mockApi()
    auth.signInWithOAuth.mockResolvedValue({ data: { provider: 'google', url: 'https://x' }, error: null })
    renderAt('/signin?next=https%3A%2F%2Fevil.example')
    await userEvent.click(screen.getByRole('button', { name: 'Continue with Google' }))
    expect(auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/` },
    })
  })

  it('explains when Google sign-in cannot start', async () => {
    mockApi()
    auth.signInWithOAuth.mockResolvedValue({ data: { provider: 'google', url: null }, error: { code: 'x' } })
    renderAt('/signin')
    await userEvent.click(screen.getByRole('button', { name: 'Continue with Google' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Google sign-in isn’t available')
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeEnabled()
  })
})

describe('coming back from a failed sign-in', () => {
  afterEach(() => window.history.replaceState(null, '', '/'))

  it('a cancelled Google sign-in returns to the sign-in page, keeping the comic page', async () => {
    mockApi()
    window.history.replaceState(null, '', '/c/signal-lost/p/2#error=access_denied&error_description=denied')
    const router = renderAt('/c/signal-lost/p/2')
    await waitFor(() => expect(router.state.location.pathname).toBe('/signin'))
    expect(router.state.location.search).toBe('?auth=failed&next=%2Fc%2Fsignal-lost%2Fp%2F2')
    expect(await screen.findByRole('status')).toHaveTextContent('Sign-in didn’t finish')
  })

  it('reads OAuth errors from the query too', async () => {
    mockApi()
    window.history.replaceState(null, '', '/?error=server_error&error_code=unexpected_failure')
    const router = renderAt('/')
    await waitFor(() => expect(router.state.location.search).toBe('?auth=failed'))
  })

  it('an expired email link still says so', async () => {
    mockApi()
    window.history.replaceState(null, '', '/#error=access_denied&error_code=otp_expired')
    const router = renderAt('/')
    await waitFor(() => expect(router.state.location.search).toBe('?link=expired'))
  })
})

describe('privacy page', () => {
  it('is linked from sign-in and says what Google shares', async () => {
    mockApi()
    renderAt('/signin')
    await userEvent.click(screen.getByRole('link', { name: 'privacy policy' }))
    expect(await screen.findByRole('heading', { name: 'Privacy' })).toBeInTheDocument()
    expect(screen.getByText(/We never see your Google password/)).toBeInTheDocument()
  })
})
