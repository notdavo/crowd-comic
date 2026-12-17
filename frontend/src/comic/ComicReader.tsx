import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link, useNavigate } from 'react-router'
import { fetchPage, type Comic, type PageSummary } from './api'
import { ComicPanel } from './ComicPanel'
import { LetteredPage } from './LetteredPage'
import { pageKey, useComic, usePage, usePageIndex } from './hooks'
import { comicHref, pageHref } from './urls'
import { IdeaForm } from '../idea/IdeaForm'
import { CrowdChoice, PageOrigin } from '../round/CrowdChoice'
import { useCurrentRound, useRefreshOnPublish } from '../round/hooks'
import { RoundStatus } from '../round/RoundStatus'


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

const linkClass = 'font-medium text-indigo-700 underline underline-offset-2 hover:text-indigo-900'
/** Small caps label above a field of the comic (Title, The story, Page N summary). */
const fieldLabel = 'text-xs font-bold uppercase tracking-wider text-stone-500'
const navBtn =
  'inline-flex min-h-11 items-center gap-1 rounded-md border border-stone-300 bg-white px-4 text-sm font-medium shadow-sm hover:bg-stone-100 focus-visible:outline-2 focus-visible:outline-offset-2'

/** Previous / next links. A missing neighbour renders as a muted placeholder, so the layout holds. */
function PageNav({ slug, prev, next, label }: { slug: string; prev?: number; next?: number; label: string }) {
  const off = `${navBtn} pointer-events-none border-dashed text-stone-500 shadow-none`
  return (
    <nav aria-label="Page navigation" className="flex items-center justify-between gap-3">
      {prev ? (
        <Link to={pageHref(slug, prev)} rel="prev" className={navBtn} aria-label={`Previous page (${prev})`} aria-keyshortcuts="ArrowLeft">
          <span aria-hidden>←</span> Prev
        </Link>
      ) : (
        <span aria-hidden className={off}>← Prev</span>
      )}
      <p aria-live="polite" className="text-center text-sm font-medium text-stone-600" data-testid="page-label">
        {label}
      </p>
      {next ? (
        <Link to={pageHref(slug, next)} rel="next" className={navBtn} aria-label={`Next page (${next})`} aria-keyshortcuts="ArrowRight">
          Next <span aria-hidden>→</span>
        </Link>
      ) : (
        <span aria-hidden className={off}>Next →</span>
      )}
    </nav>
  )
}

/** Thumbnail index of every published page; the open one carries aria-current. */
function PageIndex({ slug, pages, current }: { slug: string; pages: PageSummary[]; current: number }) {
  return (
    <nav aria-label="All pages" className="border-t border-stone-200 pt-4">
      <h3 className="mb-2 text-sm font-semibold text-stone-700">All pages</h3>
      <ol className="flex gap-3 overflow-x-auto pb-2">
        {pages.map((p) => {
          const isCurrent = p.page_number === current
          return (
            <li key={p.page_number} className="shrink-0">
              <Link
                to={pageHref(slug, p.page_number)}
                aria-current={isCurrent ? 'page' : undefined}
                className={`block w-20 rounded-md p-1 text-center text-xs focus-visible:outline-2 focus-visible:outline-offset-2 ${
                  isCurrent ? 'bg-stone-900 font-semibold text-white' : 'text-stone-700 hover:bg-stone-200'
                }`}
                data-testid="page-thumb"
              >
                {p.thumb ? (
                  <img
                    src={p.thumb.image_url}
                    alt=""
                    width={p.thumb.width}
                    height={p.thumb.height}
                    loading="lazy"
                    decoding="async"
                    className="mb-1 aspect-square w-full rounded-sm border border-stone-900 bg-white object-cover"
                  />
                ) : (
                  <span aria-hidden className="mb-1 block aspect-square w-full rounded-sm bg-stone-200" />
                )}
                Page {p.page_number}
              </Link>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/** ← / → move between pages, unless the user is typing or holding a modifier. */
function useArrowKeys(prevHref: string | null, nextHref: string | null) {
  const navigate = useNavigate()
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return
      const t = e.target as HTMLElement | null
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return
      const to = e.key === 'ArrowLeft' ? prevHref : e.key === 'ArrowRight' ? nextHref : null
      if (!to) return
      e.preventDefault()
      void navigate(to)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [prevHref, nextHref, navigate])
}

function neighbours(index: PageSummary[] | undefined, n: number | undefined) {
  if (!index || n === undefined) return {}
  const numbers = index.map((p) => p.page_number)
  return { prev: numbers.filter((x) => x < n).at(-1), next: numbers.find((x) => x > n) }
}

/**
 * Reads one page of a comic. With no `slug` it shows the comic being told now; with no
 * `pageNumber` it shows that comic's latest published page.
 */
export function ComicReader({ slug, pageNumber }: { slug?: string; pageNumber?: number }) {
  const comic = useComic(slug)
  const comicId = comic.data?.id
  const page = usePage(comicId, pageNumber)
  const index = usePageIndex(comicId)
  const qc = useQueryClient()
  const round = useCurrentRound(comicId)
  useRefreshOnPublish(comicId, round.data)

  const c: Comic | null | undefined = comic.data
  const n = pageNumber ?? page.data?.page_number // from the URL on deep links: keys work while loading
  const { prev, next } = neighbours(index.data, n)
  useArrowKeys(c && prev ? pageHref(c.slug, prev) : null, c && next ? pageHref(c.slug, next) : null)

  // The latest page is also page n: cache it under both keys so its permalink opens instantly.
  useEffect(() => {
    if (comicId && pageNumber === undefined && page.data) qc.setQueryData(pageKey(comicId, page.data.page_number), page.data)
  }, [qc, comicId, pageNumber, page.data])

  // Prefetch the neighbours so prev/next feel instant.
  useEffect(() => {
    if (!comicId) return
    for (const x of [prev, next]) {
      if (x) void qc.prefetchQuery({ queryKey: pageKey(comicId, x), queryFn: () => fetchPage(comicId, x) })
    }
  }, [qc, comicId, prev, next])

  useEffect(() => {
    if (c) document.title = n ? `Page ${n} · ${c.title} · CrowdComic` : `${c.title} · CrowdComic`
  }, [c, n])

  if (comic.isPending) return <Skeleton />
  if (comic.isError) return <Notice title="Couldn't load the comic." onRetry={() => comic.refetch()}>Check your connection and try again.</Notice>
  if (!c) {
    return slug ? (
      <Notice title="Comic not found.">
        <Link to="/" className={linkClass}>Read the current comic</Link>
      </Notice>
    ) : (
      <Notice title="No comic is running yet.">The first page is on its way.</Notice>
    )
  }

  return (
    <article aria-labelledby="comic-title" className="flex flex-col gap-4">
      <header className="flex flex-col gap-2">
        <div>
          <p className={fieldLabel} aria-hidden>Title</p>
          <h2 id="comic-title" className="text-2xl font-black tracking-tight">
            <Link to={comicHref(c.slug)} className="hover:underline">{c.title}</Link>
          </h2>
        </div>
        <div>
          <p className={fieldLabel}>The story</p>
          <p className="text-stone-700" data-testid="comic-premise">{c.premise}</p>
        </div>
      </header>
      <RoundStatus comicId={c.id} comicStatus={c.status} />
      {page.isPending ? (
        <Skeleton />
      ) : page.isError ? (
        <Notice title="Couldn't load this page." onRetry={() => page.refetch()} />
      ) : !page.data ? (
        pageNumber === undefined ? (
          <Notice title="No pages published yet.">The first page is on its way.</Notice>
        ) : (
          <Notice title={`Page ${pageNumber} isn't published.`}>
            <Link to={comicHref(c.slug)} className={linkClass}>Go to the latest page</Link>
          </Notice>
        )
      ) : (
        <section aria-label={`Page ${page.data.page_number} of ${c.max_pages}`} data-testid="comic-page" className="flex flex-col gap-3">
          <PageNav
            slug={c.slug}
            prev={prev}
            next={next}
            label={`Page ${page.data.page_number} of ${c.max_pages}${page.data.caption ? ` · ${page.data.caption}` : ''}`}
          />
          {page.data.layout === 'lettered' ? (
            <LetteredPage page={page.data} />
          ) : (
            <div className="grid gap-3 md:grid-cols-3">
              {page.data.panels.map((p, i) => (
                <ComicPanel key={p.id} panel={p} priority={i === 0} />
              ))}
            </div>
          )}
          {page.data.summary && (
            <div className="rounded-lg border-l-4 border-amber-300 bg-amber-50 px-3 py-2" data-testid="page-summary">
              <p className={fieldLabel}>Page {page.data.page_number} summary</p>
              <p className="text-sm text-stone-800">{page.data.summary}</p>
            </div>
          )}
          {page.data.round_id && page.data.from_crowd && <PageOrigin roundId={page.data.round_id} />}
        </section>
      )}
      {/* Read first, then suggest what happens next. */}
      <IdeaForm comicId={c.id} />
      <CrowdChoice comicId={c.id} />
      {index.data && index.data.length > 0 && n !== undefined && <PageIndex slug={c.slug} pages={index.data} current={n} />}
    </article>
  )
}
