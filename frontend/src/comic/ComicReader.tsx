import { ComicPanel } from './ComicPanel'
import { useActiveComic, usePage } from './hooks'

function Skeleton() {
  return (
    <div aria-busy="true" aria-label="Loading comic" className="grid gap-3 md:grid-cols-3" data-testid="reader-loading">
      {[0, 1, 2].map((i) => (
        <div key={i} className="aspect-square animate-pulse rounded-md bg-stone-200" />
      ))}
    </div>
  )
}

function Notice({ title, children, onRetry }: { title: string; children?: React.ReactNode; onRetry?: () => void }) {
  return (
    <div role="status" className="rounded-xl border border-stone-200 bg-white p-6 text-center shadow-sm">
      <p className="font-semibold">{title}</p>
      {children && <p className="mt-1 text-sm text-stone-600">{children}</p>}
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-4 rounded-md bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2">
          Try again
        </button>
      )}
    </div>
  )
}

/** The current comic's latest published page. */
export function ComicReader() {
  const comic = useActiveComic()
  const page = usePage(comic.data?.id)

  if (comic.isPending) return <Skeleton />
  if (comic.isError) return <Notice title="Couldn't load the comic." onRetry={() => comic.refetch()}>Check your connection and try again.</Notice>
  if (!comic.data) return <Notice title="No comic is running yet.">The first page is on its way.</Notice>

  const c = comic.data
  return (
    <article aria-labelledby="comic-title" className="flex flex-col gap-4">
      <header>
        <h2 id="comic-title" className="text-2xl font-black tracking-tight">{c.title}</h2>
        <p className="mt-1 text-stone-600">{c.premise}</p>
      </header>
      {page.isPending ? (
        <Skeleton />
      ) : page.isError ? (
        <Notice title="Couldn't load this page." onRetry={() => page.refetch()} />
      ) : !page.data ? (
        <Notice title="No pages published yet.">The first page is on its way.</Notice>
      ) : (
        <section aria-label={`Page ${page.data.page_number} of ${c.max_pages}`} data-testid="comic-page">
          <p className="mb-2 text-sm font-medium text-stone-500">
            Page {page.data.page_number} of {c.max_pages}
            {page.data.caption ? ` · ${page.data.caption}` : ''}
          </p>
          <div className="grid gap-3 md:grid-cols-3">
            {page.data.panels.map((p, i) => (
              <ComicPanel key={p.id} panel={p} priority={i === 0} />
            ))}
          </div>
        </section>
      )}
    </article>
  )
}
