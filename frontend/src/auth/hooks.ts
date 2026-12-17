import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from '../lib/api'
import { useAuth } from './context'

export const meKey = (userId: string | undefined) => ['me', userId] as const

/** The signed-in user's profile from GET /api/me, so the API is the one saying who you are. */
export function useMe() {
  const { session } = useAuth()
  const token = session?.access_token
  return useQuery({
    queryKey: meKey(session?.user.id),
    queryFn: ({ signal }) => api.me(token!, signal),
    enabled: !!token,
    staleTime: 5 * 60_000,
    // 401/403 won't fix themselves on retry.
    retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 1,
  })
}

/**
 * Where to go after signing in. Only same-site paths are allowed, so a crafted `?next=` can't
 * send people to another site.
 */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.includes('\\')) return '/'
  return next
}

export function signInPath(next: string): string {
  return next === '/' ? '/signin' : `/signin?next=${encodeURIComponent(next)}`
}
