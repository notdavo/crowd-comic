import { env } from '../env'

export interface Health {
  status: 'ok'
  db: 'ok' | 'unavailable' | 'not_configured'
  ai_mode: 'fake' | 'real'
  version: string
}

export interface PublicConfig {
  max_idea_chars: number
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

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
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
    try {
      const parsed = ((await res.json()) as { detail?: unknown }).detail
      if (typeof parsed === 'string') detail = parsed
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail)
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
}
