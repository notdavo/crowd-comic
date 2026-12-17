import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthClient } from '../auth/context'
import type { Round } from '../round/api'
import { IdeaForm } from './IdeaForm'
import { ideaLength } from './length'

vi.mock('../round/api', () => ({ fetchCurrentRound: vi.fn() }))
const roundApi = vi.mocked(await import('../round/api'))

const ROUND: Round = {
  id: 'r1',
  target_page_number: 2,
  page_count: 1,
  opens_at: '2026-12-16T00:00:00Z',
  closes_at: new Date(Date.now() + 3_600_000).toISOString(),
  status: 'open',
  phase: 'open',
}
const MINE = {
  id: 's1',
  round_id: 'r1',
  body: 'Mia opens the hatch',
  status: 'accepted',
  created_at: '2026-12-16T01:00:00Z',
  reason: null,
  attempts_left: 3,
}
const HATE = 'it attacks people for who they are'
const REJECTED = { ...MINE, id: 's0', body: 'A rejected idea', status: 'rejected', reason: HATE, attempts_left: 2 }
const session = { access_token: 'tok-1', user: { id: 'u1' } } as unknown as Session

type Reply = { status?: number; json: unknown }
let mineReply: Reply
let submitReply: Reply
let posted: unknown[]

function mockFetch() {
  posted = []
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://localhost').pathname
    const respond = ({ status = 200, json }: Reply) => new Response(JSON.stringify(json), { status })
    if (path === '/api/config') return respond({ json: { max_idea_chars: 40 } })
    if (path === '/api/time') return respond({ json: { now: new Date().toISOString() } })
    if (path === '/api/rounds/r1/submissions/me') {
      expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer tok-1')
      return respond(mineReply)
    }
    if (path === '/api/rounds/r1/submissions' && init?.method === 'POST') {
      posted.push(JSON.parse(String(init.body)))
      return respond(submitReply)
    }
    throw new TypeError(`unexpected ${path}`)
  })
}

function renderForm(signedIn: boolean) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter([{ path: '*', element: <IdeaForm comicId="c1" /> }], {
    initialEntries: ['/c/signal-lost/p/1'],
  })
  const client = {} as AuthClient
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={{ client, loading: false, session: signedIn ? session : null }}>
        <RouterProvider router={router} />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

describe('IdeaForm', () => {
  beforeEach(() => {
    roundApi.fetchCurrentRound.mockResolvedValue(ROUND)
    mineReply = { json: null }
    submitReply = { status: 201, json: MINE }
    mockFetch()
  })
  afterEach(() => vi.restoreAllMocks())

  it('visitors see a locked box that links to sign in and back', async () => {
    renderForm(false)
    const link = await screen.findByRole('link', { name: 'Sign in to suggest an idea' })
    expect(link).toHaveAttribute('href', '/signin?next=%2Fc%2Fsignal-lost%2Fp%2F1')
    expect(screen.getByRole('textbox', { name: 'Your idea' })).toBeDisabled()
    expect(screen.getByTestId('idea-form')).toHaveAttribute('data-state', 'locked')
  })

  it('counts characters live and only allows a sendable idea', async () => {
    const user = userEvent.setup()
    renderForm(true)
    const field = await screen.findByRole('textbox', { name: 'What should happen on page 2?' })
    const send = screen.getByRole('button', { name: 'Send my idea' })
    await screen.findByText('0/40')
    expect(send).toBeDisabled()

    await user.type(field, 'Mia  opens')
    expect(screen.getByTestId('idea-count')).toHaveTextContent('9/40') // spaces collapse
    expect(send).toBeDisabled()

    await user.type(field, ' the hatch')
    expect(send).toBeEnabled()

    await user.type(field, ' and the whole sky turns green')
    expect(screen.getByText(/over the limit/)).toBeInTheDocument()
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(send).toBeDisabled()
  })

  it('sends the idea and then shows it', async () => {
    const user = userEvent.setup()
    renderForm(true)
    await user.type(await screen.findByRole('textbox'), 'Mia opens the hatch')
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByTestId('my-idea')).toHaveTextContent('Mia opens the hatch')
    expect(screen.getByText('Your idea for page 2 is in')).toBeInTheDocument()
    expect(posted).toEqual([{ body: 'Mia opens the hatch' }])
  })

  it('shows an idea that was already sent (another tab, another device)', async () => {
    mineReply = { json: MINE }
    renderForm(true)
    expect(await screen.findByTestId('my-idea')).toHaveTextContent('Mia opens the hatch')
    expect(screen.queryByRole('button', { name: 'Send my idea' })).not.toBeInTheDocument()
  })

  it('a 409 "already sent" switches to the idea that is on file', async () => {
    const user = userEvent.setup()
    renderForm(true)
    await user.type(await screen.findByRole('textbox'), 'Bolt closes the hatch')
    submitReply = { status: 409, json: { detail: { code: 'already_submitted', message: 'Already sent.' } } }
    mineReply = { json: MINE }
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByTestId('my-idea')).toHaveTextContent('Mia opens the hatch')
  })

  it('shows the server’s reason and clears it on edit', async () => {
    const user = userEvent.setup()
    renderForm(true)
    const field = await screen.findByRole('textbox')
    await user.type(field, 'Read www.example.com now')
    submitReply = { status: 422, json: { detail: { code: 'has_url', message: 'Links aren’t allowed.' } } }
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Links aren’t allowed.')
    await user.type(field, '!')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('explains an unconfirmed email instead of showing the form', async () => {
    mineReply = { status: 403, json: { detail: 'email not confirmed' } }
    renderForm(true)
    expect(await screen.findByRole('alert')).toHaveTextContent('Confirm your email address to suggest ideas.')
  })

  it('a borderline idea shows as received and being checked', async () => {
    const user = userEvent.setup()
    submitReply = { status: 201, json: { ...MINE, status: 'needs_review' } }
    renderForm(true)
    await user.type(await screen.findByRole('textbox'), 'Mia opens the hatch')
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByText('Your idea for page 2 was received')).toBeInTheDocument()
    expect(screen.getByTestId('idea-form')).toHaveAttribute('data-state', 'checking')
    expect(screen.getByText(/being checked and will count once it clears/)).toBeInTheDocument()
  })

  it('a rejected idea explains why, keeps the text, and lets the person try again', async () => {
    const user = userEvent.setup()
    renderForm(true)
    const field = await screen.findByRole('textbox')
    await user.type(field, 'A rejected idea')
    const message = `This idea can’t be used: ${HATE}. Try a different one (2 tries left this round).`
    submitReply = { status: 422, json: { detail: { code: 'moderation_rejected', message, attempts_left: 2 } } }
    mineReply = { json: REJECTED }
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(field).toHaveValue('A rejected idea')

    await user.clear(field) // editing clears the error; the notice from the idea on file remains
    expect(await screen.findByTestId('rejection')).toHaveTextContent(`couldn’t be used: ${HATE}. Try a different one (2 tries left`)
    await user.type(field, 'Mia opens the hatch')
    submitReply = { status: 201, json: { ...MINE, attempts_left: 2 } }
    await user.click(screen.getByRole('button', { name: 'Send my idea' }))
    expect(await screen.findByTestId('my-idea')).toHaveTextContent('Mia opens the hatch')
  })

  it('after a reload, a rejected idea on file shows its reason above the form', async () => {
    mineReply = { json: { ...REJECTED, attempts_left: 1 } }
    renderForm(true)
    expect(await screen.findByTestId('rejection')).toHaveTextContent('(1 try left this round)')
    expect(screen.getByRole('button', { name: 'Send my idea' })).toBeInTheDocument()
  })

  it('with no tries left, says so instead of showing the form', async () => {
    mineReply = { json: { ...REJECTED, attempts_left: 0 } }
    renderForm(true)
    expect(await screen.findByText('No more ideas for page 2')).toBeInTheDocument()
    expect(screen.getByTestId('rejection')).toHaveTextContent(`${HATE}. You can suggest again for the next page.`)
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('hides itself when the round is not open', async () => {
    roundApi.fetchCurrentRound.mockResolvedValue({ ...ROUND, phase: 'processing', status: 'scripting' })
    renderForm(true)
    await waitFor(() => expect(roundApi.fetchCurrentRound).toHaveBeenCalled())
    expect(screen.queryByTestId('idea-form')).not.toBeInTheDocument()
  })
})

describe('ideaLength', () => {
  it('counts like the API: NFKC, collapsed spaces, code points', () => {
    expect(ideaLength('  a \n\n b  ')).toBe(3)
    expect(ideaLength('ｓｅｃｒｅｔ')).toBe(6)
    expect(ideaLength('🚀🚀')).toBe(2)
  })
})
