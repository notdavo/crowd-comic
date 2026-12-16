import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: 'http://localhost:4173', trace: 'on-first-retry' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    // Same-origin API calls; the tests mock /health and /api/* with page.route.
    command: 'npm run build && npm run preview -- --port 4173 --strictPort',
    // Fake Supabase origin: e2e tests mock its REST + Storage calls with page.route.
    env: { VITE_API_URL: '', VITE_SUPABASE_URL: 'http://supabase.test', VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_e2e' },
    url: 'http://localhost:4173',
    reuseExistingServer: false, // env differs from a dev server's
    timeout: 120_000,
  },
})
