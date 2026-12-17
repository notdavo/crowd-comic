import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../auth/context'
import { api, ApiError, type Submission } from '../lib/api'

export const myIdeaKey = (roundId: string | undefined, userId: string | undefined) =>
  ['myIdea', roundId, userId] as const

/** The signed-in user's idea for the round (null: none yet). Disabled for visitors. */
export function useMyIdea(roundId: string | undefined) {
  const { session } = useAuth()
  const token = session?.access_token
  return useQuery({
    queryKey: myIdeaKey(roundId, session?.user.id),
    queryFn: ({ signal }) => api.myIdea(token!, roundId!, signal),
    enabled: !!token && !!roundId,
    staleTime: 60_000,
    retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 1,
  })
}

/** Codes after which "mine" changed on the server: re-read it. */
const REFRESH_ON = new Set(['already_submitted', 'moderation_rejected', 'no_attempts_left'])

/** Send the idea. On success, or when the API says the user's idea on file changed, re-read "mine". */
export function useSubmitIdea(roundId: string) {
  const { session } = useAuth()
  const qc = useQueryClient()
  const key = myIdeaKey(roundId, session?.user.id)
  return useMutation({
    mutationFn: (body: string) => api.submitIdea(session!.access_token, roundId, body),
    onSuccess: (saved: Submission) => qc.setQueryData(key, saved),
    onError: (err) => {
      if (err instanceof ApiError && err.code && REFRESH_ON.has(err.code)) void qc.invalidateQueries({ queryKey: key })
    },
  })
}
