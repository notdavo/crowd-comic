import { env } from '../env'

export interface Health {
  status: 'ok'
  db: 'ok' | 'unavailable' | 'not_configured'
  ai_mode: 'fake' | 'real'
  version: string
}

/** Whether new pages are being made right now (V6). Reading works in every state. */
export type AiStatus = 'ok' | 'paused' | 'budget_exhausted'

export interface PublicConfig {
  max_idea_chars: number
  ai_status: AiStatus
}

export interface ServerTime {
  /** ISO 8601, UTC. */
  now: string
}

/** The signed-in user's own profile (GET /api/me). */
export interface Me {
  id: string
  email: string | null
  display_name: string | null
  role: 'user' | 'admin'
  created_at: string
}

/**
 * The caller's own idea for a round (V5): the one in play, else their latest rejected one (V7).
 * `needs_review`: received and being checked. `rejected`: turned down by moderation, `reason` says
 * why. `attempts_left`: how many more ideas may still be sent this round after rejections.
 */
export interface Submission {
  id: string
  round_id: string
  body: string
  status: 'accepted' | 'needs_review' | 'rejected'
  created_at: string
  reason: string | null
  attempts_left: number
  /** After the round closes: rank of the group this idea joined (1 = the crowd's choice). */
  cluster_rank?: number | null
}

export class ApiError extends Error {
  readonly status: number
  /** Machine-readable reason when the API gives one, e.g. 'already_submitted' or 'has_url'. */
  readonly code: string | null
  constructor(status: number, message: string, code: string | null = null) {
    super(message)
    this.status = status
    this.code = code
  }
}

interface RequestOptions {
  signal?: AbortSignal
  /** Supabase access token: sent as a bearer token. */
  token?: string
  method?: 'GET' | 'PATCH' | 'POST'
  body?: unknown
}

async function request<T>(path: string, { signal, token, method = 'GET', body }: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`${env.apiUrl}${path}`, {
    signal,
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let detail = res.statusText
    let code: string | null = null
    try {
      const parsed = ((await res.json()) as { detail?: unknown }).detail
      if (typeof parsed === 'string') detail = parsed
      else if (parsed && typeof parsed === 'object' && 'message' in parsed && typeof parsed.message === 'string') {
        detail = parsed.message // { code, message } from the idea endpoints
        if ('code' in parsed && typeof parsed.code === 'string') code = parsed.code
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail, code)
  }
  return (await res.json()) as T
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>('/health', { signal }),
  config: (signal?: AbortSignal) => request<PublicConfig>('/api/config', { signal }),
  time: (signal?: AbortSignal) => request<ServerTime>('/api/time', { signal }),
  me: (token: string, signal?: AbortSignal) => request<Me>('/api/me', { signal, token }),
  updateMe: (token: string, displayName: string) =>
    request<Me>('/api/me', { token, method: 'PATCH', body: { display_name: displayName } }),
  /** The signed-in user's idea for the round, or null if they haven't sent one. */
  myIdea: (token: string, roundId: string, signal?: AbortSignal) =>
    request<Submission | null>(`/api/rounds/${encodeURIComponent(roundId)}/submissions/me`, { signal, token }),
  submitIdea: (token: string, roundId: string, body: string) =>
    request<Submission>(`/api/rounds/${encodeURIComponent(roundId)}/submissions`, {
      token,
      method: 'POST',
      body: { body },
    }),
}
