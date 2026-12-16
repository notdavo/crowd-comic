import { createBrowserRouter } from 'react-router'
import { HomePage } from './routes/HomePage'
import { NotFound } from './routes/NotFound'

export const router = createBrowserRouter([
  { path: '/', element: <HomePage /> },
  { path: '*', element: <NotFound /> },
])
