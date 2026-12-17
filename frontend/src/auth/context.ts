import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { createContext, useContext } from 'react'

/** The parts of supabase-js auth the app uses. Tests pass a fake. */
export type AuthClient = Pick<
  SupabaseClient['auth'],
  'getSession' | 'onAuthStateChange' | 'signInWithPassword' | 'signInWithOAuth' | 'signUp' | 'signOut' | 'resend'
>

export interface AuthState {
  /** null when auth isn't configured (no Supabase URL/key). */
  client: AuthClient | null
  /** true while the stored session is being read. */
  loading: boolean
  session: Session | null
}

export const AuthContext = createContext<AuthState>({ client: null, loading: false, session: null })

export function useAuth(): AuthState {
  return useContext(AuthContext)
}
