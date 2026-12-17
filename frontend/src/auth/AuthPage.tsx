import type { AuthError } from '@supabase/supabase-js'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { useAuth } from './context'
import { safeNext } from './hooks'

type Mode = 'signin' | 'signup' | 'check-email'

export const MIN_PASSWORD = 8

const input =
  'w-full rounded-lg border-2 border-stone-900 bg-white px-3 py-2 focus:outline-none focus-visible:ring-4 focus-visible:ring-amber-300'
const primary =
  'w-full rounded-lg border-2 border-stone-900 bg-amber-300 px-4 py-2 font-bold shadow-[3px_3px_0_0_#1c1917] hover:bg-amber-200 disabled:opacity-60'

const googleBtn =
  'flex w-full items-center justify-center gap-3 rounded-lg border-2 border-stone-900 bg-white px-4 py-2 font-bold shadow-[3px_3px_0_0_#1c1917] hover:bg-stone-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-amber-300 disabled:opacity-60'

/** Google's standard "G" mark (decorative: the button text names the provider). */
function GoogleLogo() {
  return (
    <svg viewBox="0 0 48 48" width="20" height="20" aria-hidden="true" focusable="false">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}

function describe(err: AuthError): string {
  switch (err.code) {
    case 'invalid_credentials':
      return 'Wrong email or password.'
    case 'weak_password':
      return `That password is too weak. Use at least ${MIN_PASSWORD} characters.`
    case 'over_email_send_rate_limit':
    case 'over_request_rate_limit':
      return 'Too many attempts. Please wait a few minutes and try again.'
    case 'email_address_invalid':
      return 'That email address doesn’t look right.'
    case 'signup_disabled':
      return 'Sign-ups are closed right now.'
    default:
      return 'Something went wrong. Please try again.'
  }
}

/** Sign in, create an account, and the "check your inbox" step. `?next=` says where to return. */
export function AuthPage() {
  const { client, loading, session } = useAuth()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const navigate = useNavigate()
  const [mode, setMode] = useState<Mode>(params.get('mode') === 'signup' ? 'signup' : 'signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(
    params.get('link') === 'expired'
      ? 'That link has expired or was already used. Sign in, or ask for a new email.'
      : params.get('auth') === 'failed'
        ? 'Sign-in didn’t finish. Please try again.'
        : null,
  )
  const [busy, setBusy] = useState(false)

  if (!loading && session && mode !== 'check-email') return <Navigate to={next} replace />

  const redirectTo = `${window.location.origin}${next}`

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!client) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      if (mode === 'signin') {
        const { error: err } = await client.signInWithPassword({ email, password })
        if (err?.code === 'email_not_confirmed') setMode('check-email')
        else if (err) setError(describe(err))
        else navigate(next, { replace: true })
      } else {
        const { data, error: err } = await client.signUp({
          email,
          password,
          options: { emailRedirectTo: redirectTo, data: { display_name: displayName.trim() } },
        })
        if (err) setError(describe(err))
        else if (data.session) navigate(next, { replace: true }) // confirmations turned off
        else setMode('check-email')
      }
    } catch {
      setError('Can’t reach the sign-in service. Check your connection and try again.')
    } finally {
      setBusy(false)
    }
  }

  /** Leaves the site for Google; Supabase brings the browser back to `next` with the session. */
  async function google() {
    if (!client) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const { error: err } = await client.signInWithOAuth({ provider: 'google', options: { redirectTo } })
      if (err) {
        setError('Google sign-in isn’t available right now. Please try again or use email.')
        setBusy(false)
      }
    } catch {
      setError('Can’t reach the sign-in service. Check your connection and try again.')
      setBusy(false)
    }
  }

  async function resend() {
    if (!client) return
    setBusy(true)
    setError(null)
    const { error: err } = await client.resend({ type: 'signup', email, options: { emailRedirectTo: redirectTo } })
    setBusy(false)
    if (err) setError(describe(err))
    else setNotice('Sent. It can take a minute to arrive; check your spam folder too.')
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 px-6 py-10">
      <p>
        <Link to={next} className="text-sm text-stone-600 underline">
          ← Back to the comic
        </Link>
      </p>

      {mode === 'check-email' ? (
        <section aria-labelledby="auth-title" className="flex flex-col gap-4">
          <h1 id="auth-title" className="text-3xl font-black tracking-tight">
            Check your inbox
          </h1>
          <p>
            We sent a confirmation link to <strong>{email}</strong>. Open it to finish signing up; it brings you
            straight back here.
          </p>
          <button type="button" onClick={() => void resend()} disabled={busy || !email} className={primary}>
            Send the email again
          </button>
          <button type="button" onClick={() => setMode('signin')} className="text-sm underline">
            I’ve confirmed, sign in
          </button>
        </section>
      ) : (
        <section aria-labelledby="auth-title" className="flex flex-col gap-4">
          <h1 id="auth-title" className="text-3xl font-black tracking-tight">
            {mode === 'signin' ? 'Sign in' : 'Create your account'}
          </h1>
          <p className="text-stone-600">
            {mode === 'signin'
              ? 'Sign in to suggest an idea for the next page.'
              : 'One account per person. You’ll confirm your email before your first idea.'}
          </p>
          {!client && <p role="alert">Sign-in isn’t available right now.</p>}
          <button type="button" onClick={() => void google()} disabled={busy || !client} className={googleBtn}>
            <GoogleLogo />
            Continue with Google
          </button>
          <p className="flex items-center gap-3 text-sm text-stone-500" aria-hidden="true">
            <span className="h-px flex-1 bg-stone-300" />
            or use email
            <span className="h-px flex-1 bg-stone-300" />
          </p>
          <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-3">
            {mode === 'signup' && (
              <label className="flex flex-col gap-1 text-sm font-semibold">
                Display name
                <input
                  className={input}
                  name="display_name"
                  autoComplete="nickname"
                  required
                  minLength={2}
                  maxLength={32}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </label>
            )}
            <label className="flex flex-col gap-1 text-sm font-semibold">
              Email
              <input
                className={input}
                type="email"
                name="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label className="flex flex-col gap-1 text-sm font-semibold">
              Password
              <input
                className={input}
                type="password"
                name="password"
                autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
                required
                minLength={mode === 'signup' ? MIN_PASSWORD : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button type="submit" disabled={busy || !client} className={primary}>
              {busy ? 'One moment…' : mode === 'signin' ? 'Sign in' : 'Create account'}
            </button>
          </form>
          <button
            type="button"
            className="text-sm underline"
            onClick={() => {
              setMode(mode === 'signin' ? 'signup' : 'signin')
              setError(null)
            }}
          >
            {mode === 'signin' ? 'New here? Create an account' : 'Already have an account? Sign in'}
          </button>
          <p className="text-center text-xs text-stone-500">
            See what we keep in the{' '}
            <Link to="/privacy" className="underline">
              privacy policy
            </Link>
            .
          </p>
        </section>
      )}

      {error && (
        <p role="alert" className="rounded-lg border-2 border-rose-700 bg-rose-50 px-3 py-2 text-rose-800">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="rounded-lg border-2 border-stone-900 bg-amber-50 px-3 py-2">
          {notice}
        </p>
      )}
    </main>
  )
}
