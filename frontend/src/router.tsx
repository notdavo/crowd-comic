import { createBrowserRouter, type RouteObject } from 'react-router'
import { AuthPage } from './auth/AuthPage'
import { AuthRoot } from './auth/AuthRoot'
import { HomePage } from './routes/HomePage'
import { NotFound } from './routes/NotFound'
import { PrivacyPage } from './routes/PrivacyPage'

// Vercel rewrites every unknown path to index.html (vercel.json), so deep links load the SPA.
export const routes: RouteObject[] = [
  {
    element: <AuthRoot />,
    children: [
      { path: '/', element: <HomePage /> },
      { path: '/c/:slug', element: <HomePage /> },
      { path: '/c/:slug/p/:n', element: <HomePage /> },
      { path: '/signin', element: <AuthPage /> },
      { path: '/privacy', element: <PrivacyPage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
