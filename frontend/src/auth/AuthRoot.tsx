import { useEffect, useRef } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router'
import { AuthProvider } from './AuthProvider'

/**
 * A failed sign-in redirect lands back on the site with `error=...&error_code=...` (in the fragment,
 * or the query for some OAuth errors) instead of a session: an expired or reused email link
 * (`otp_expired`), or a cancelled/failed Google sign-in. Send the reader to the sign-in page with a
 * clear message, keeping the page they were heading to.
 */
function AuthErrorRedirect() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const checked = useRef(false)
  useEffect(() => {
    // Only the URL the browser first came back with carries the error.
    if (checked.current) return
    checked.current = true
    const hash = new URLSearchParams(window.location.hash.slice(1))
    const query = new URLSearchParams(window.location.search)
    const params = hash.get('error') || hash.get('error_code') ? hash : query
    const code = params.get('error_code')
    if (!code && !params.get('error')) return
    const reason = code === 'otp_expired' ? 'link=expired' : 'auth=failed'
    const next = pathname === '/signin' ? (query.get('next') ?? '/') : pathname
    const tail = next === '/' ? '' : `&next=${encodeURIComponent(next)}`
    navigate(`/signin?${reason}${tail}`, { replace: true })
  }, [navigate, pathname])
  return null
}

/** Root layout: every route sees the auth session. */
export function AuthRoot() {
  return (
    <AuthProvider>
      <AuthErrorRedirect />
      <Outlet />
    </AuthProvider>
  )
}
