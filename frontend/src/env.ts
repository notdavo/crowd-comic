// Typed, validated access to VITE_* variables. Only public values belong here: they ship in the bundle.

export interface AppEnv {
  /** API origin; '' = same origin (Vercel rewrites / Vite dev proxy forward to the backend). */
  apiUrl: string
  supabaseUrl: string | null
  supabasePublishableKey: string | null
}

function url(name: string, value: string | undefined): string | null {
  if (!value) return null
  try {
    return new URL(value).toString().replace(/\/$/, '')
  } catch {
    throw new Error(`${name} is not a valid URL: ${value}`)
  }
}

type RawEnv = Pick<ImportMetaEnv, 'VITE_API_URL' | 'VITE_SUPABASE_URL' | 'VITE_SUPABASE_PUBLISHABLE_KEY'>

export function parseEnv(raw: RawEnv): AppEnv {
  return {
    apiUrl: url('VITE_API_URL', raw.VITE_API_URL) ?? '',
    supabaseUrl: url('VITE_SUPABASE_URL', raw.VITE_SUPABASE_URL),
    supabasePublishableKey: raw.VITE_SUPABASE_PUBLISHABLE_KEY || null,
  }
}

export const env = parseEnv(import.meta.env)
