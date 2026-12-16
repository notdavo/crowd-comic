import { Link } from 'react-router'

export function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-4 px-6">
      <h1 className="text-2xl font-bold">Page not found</h1>
      <Link to="/" className="text-indigo-600 underline">
        Back to the comic
      </Link>
    </main>
  )
}
