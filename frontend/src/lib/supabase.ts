import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { env } from '../env'

// Reads go straight to Supabase (RLS public-read) from later slices on. Publishable key only.
let client: SupabaseClient | null = null

export function getSupabase(): SupabaseClient {
  if (!env.supabaseUrl || !env.supabasePublishableKey) {
    throw new Error('Supabase is not configured: set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY')
  }
  client ??= createClient(env.supabaseUrl, env.supabasePublishableKey)
  return client
}
