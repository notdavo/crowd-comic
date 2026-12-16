import { describe, expect, it } from 'vitest'
import { parseEnv } from './env'

describe('parseEnv', () => {
  it('defaults the API URL and strips trailing slashes', () => {
    expect(parseEnv({}).apiUrl).toBe('http://localhost:8000')
    expect(parseEnv({ VITE_API_URL: 'https://api.example.com/' }).apiUrl).toBe('https://api.example.com')
  })

  it('treats missing Supabase settings as not configured', () => {
    const env = parseEnv({ VITE_SUPABASE_URL: '', VITE_SUPABASE_PUBLISHABLE_KEY: '' })
    expect(env.supabaseUrl).toBeNull()
    expect(env.supabasePublishableKey).toBeNull()
  })

  it('rejects malformed URLs', () => {
    expect(() => parseEnv({ VITE_API_URL: 'not a url' })).toThrow(/VITE_API_URL/)
  })
})
