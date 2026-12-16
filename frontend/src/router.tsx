import { createBrowserRouter, type RouteObject } from 'react-router'
import { HomePage } from './routes/HomePage'
import { NotFound } from './routes/NotFound'

// Vercel rewrites every unknown path to index.html (vercel.json), so deep links load the SPA.
export const routes: RouteObject[] = [
  { path: '/', element: <HomePage /> },
  { path: '/c/:slug', element: <HomePage /> },
  { path: '/c/:slug/p/:n', element: <HomePage /> },
  { path: '*', element: <NotFound /> },
]

export const router = createBrowserRouter(routes)
