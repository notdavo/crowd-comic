import type { Session } from '@supabase/supabase-js'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { getSupabase, isSupabaseConfigured } from '../lib/supabase'
import { AuthContext, type AuthClient } from './context'

function defaultClient(): AuthClient | null {
  return isSupabaseConfigured() ? getSupabase().auth : null
}

/** Tracks the Supabase session (restored from storage, refreshed, or from an email link). */
export function AuthProvider({ children, client: given }: { children: ReactNode; client?: AuthClient | null }) {
  const [client] = useState(() => (given === undefined ? defaultClient() : given))
  const [session, setSession] = useState<Session | null>(null)
  const [loading, setLoading] = useState(client !== null)
  const qc = useQueryClient()

  useEffect(() => {
    if (!client) return
    let active = true
    void client.getSession().then(({ data }) => {
      if (!active) return
      setSession(data.session)
      setLoading(false)
    })
    const { data } = client.onAuthStateChange((event, next) => {
      setSession(next)
      setLoading(false)
      if (event === 'SIGNED_OUT') qc.removeQueries({ queryKey: ['me'] })
    })
    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [client, qc])

  const value = useMemo(() => ({ client, loading, session }), [client, loading, session])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
