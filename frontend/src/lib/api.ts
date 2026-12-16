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

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${env.apiUrl}${path}`, { signal, headers: { Accept: 'application/json' } })
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = ((await res.json()) as { detail?: string }).detail ?? detail
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail)
  }
  return (await res.json()) as T
}

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>('/health', signal),
  config: (signal?: AbortSignal) => getJson<PublicConfig>('/api/config', signal),
  time: (signal?: AbortSignal) => getJson<ServerTime>('/api/time', signal),
}
