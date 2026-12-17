import { useEffect } from 'react'
import { Outlet, useNavigate } from 'react-router'
import { AuthProvider } from './AuthProvider'

/**
 * An expired or reused email link lands back on the site with `#error=...&error_code=...`
 * instead of a session. Send the reader to the sign-in page with a clear message.
 */
function LinkErrorRedirect() {
  const navigate = useNavigate()
  useEffect(() => {
    const hash = new URLSearchParams(window.location.hash.slice(1))
    if (!hash.get('error_code') && !hash.get('error')) return
    navigate('/signin?link=expired', { replace: true })
  }, [navigate])
  return null
}

/** Root layout: every route sees the auth session. */
export function AuthRoot() {
  return (
    <AuthProvider>
      <LinkErrorRedirect />
      <Outlet />
    </AuthProvider>
  )
}
