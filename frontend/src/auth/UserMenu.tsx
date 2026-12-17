import { useEffect, useState } from 'react'
import { ApiError } from '../lib/api'
import { Link, useLocation } from 'react-router'
import { useAuth } from './context'
import { signInPath, useMe } from './hooks'

const pill = 'rounded-full border-2 border-stone-900 px-3 py-1 text-sm font-semibold'

/** Header corner: "Sign in", or who the API says you are plus "Sign out". */
export function UserMenu() {
  const { client, loading, session } = useAuth()
  const me = useMe()
  const location = useLocation()
  const [signingOut, setSigningOut] = useState(false)

  // The API no longer accepts this session (account deleted, or a stale token): drop it.
  const rejected = me.error instanceof ApiError && me.error.status === 401
  useEffect(() => {
    if (rejected && client) void client.signOut({ scope: 'local' })
  }, [rejected, client])

  if (!client || loading) return null

  if (!session) {
    return (
      <Link to={signInPath(location.pathname)} className={`${pill} bg-amber-300 hover:bg-amber-200`}>
        Sign in
      </Link>
    )
  }

  const name = me.data ? (me.data.display_name ?? me.data.email ?? 'Signed in') : me.isError ? 'Signed in' : '…'

  async function signOut() {
    setSigningOut(true)
    // 'local': forget this browser's session even if the network call fails.
    await client!.signOut({ scope: 'local' })
    setSigningOut(false)
  }

  return (
    <div className="flex items-center gap-3 text-sm">
      <span data-testid="user-name" className="max-w-[16ch] truncate font-semibold" title={name}>
        {name}
      </span>
      <button type="button" onClick={() => void signOut()} disabled={signingOut} className={`${pill} bg-white`}>
        Sign out
      </button>
    </div>
  )
}
