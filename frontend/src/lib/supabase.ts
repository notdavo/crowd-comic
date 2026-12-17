import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { env } from '../env'
import type { Database } from './database.types'

// Reads go straight to Supabase under RLS; sign-in uses Supabase Auth. Publishable key only.
let client: SupabaseClient<Database> | null = null

export function isSupabaseConfigured(): boolean {
  return !!env.supabaseUrl && !!env.supabasePublishableKey
}

export function getSupabase(): SupabaseClient<Database> {
  if (!env.supabaseUrl || !env.supabasePublishableKey) {
    throw new Error('Supabase is not configured: set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY')
  }
  client ??= createClient<Database>(env.supabaseUrl, env.supabasePublishableKey, {
    // Session in localStorage, refreshed before expiry. The email confirmation link lands back on
    // the site with the session in the URL fragment (implicit flow, so it works in any browser).
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: 'implicit' },
  })
  return client
}
