import { useEffect, useRef, useState } from 'react'
import type { Page, TranscriptLine } from './api'

function lineText(l: TranscriptLine): string {
  switch (l.kind) {
    case 'narration':
      return l.text
    case 'sfx':
      return `Sound: ${l.text}`
    default:
      return `${l.speaker ?? 'Someone'} ${l.kind === 'thought' ? 'thinks' : 'says'}: ${l.text}`
  }
}

/** The page as text: each panel's picture and every word lettered in it. */
function Transcript({ page }: { page: Page }) {
  return (
    <ol className="flex flex-col gap-2 text-sm text-stone-800" data-testid="page-transcript">
      {page.transcript.map((p) => (
        <li key={p.panel}>
          <p className="font-semibold">Panel {p.panel}</p>
          <p className="text-stone-600 italic">{p.description}</p>
          {p.lines.length > 0 && (
            <ul className="mt-1 flex flex-col gap-0.5">
              {p.lines.map((l, i) => (
                <li key={i} className={l.kind === 'narration' ? 'rounded-sm bg-amber-50 px-1' : undefined}>
                  {lineText(l)}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  )
}

/**
 * A lettered page: one tall image with the text drawn in by the artist. Tapping it opens the
 * page full size in a scrollable viewer (on a phone the text is too small at screen width), and
 * the whole page is also available as text, which is what screen readers get.
 */
export function LetteredPage({ page }: { page: Page }) {
  const art = page.panels[0]
  const dialog = useRef<HTMLDialogElement>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const d = dialog.current
    if (!d) return
    if (open && !d.open) d.showModal?.()
    if (!open && d.open) d.close?.()
  }, [open])

  if (!art) return null
  const label = `Page ${page.page_number}${page.caption ? `, “${page.caption}”` : ''}`

  return (
    <div className="flex flex-col gap-3">
      {failed ? (
        <div role="img" aria-label={art.alt_text} className="rounded-md border-[3px] border-stone-900 bg-white p-6 text-center text-sm text-stone-500">
          Image unavailable. The page's text is below.
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="group relative mx-auto block w-full max-w-2xl cursor-zoom-in rounded-md focus-visible:outline-2 focus-visible:outline-offset-4"
          aria-label={`${label}: open full size`}
          data-testid="lettered-page"
        >
          <img
            src={art.image_url}
            alt={art.alt_text}
            width={art.width}
            height={art.height}
            loading="eager"
            decoding="async"
            onError={() => setFailed(true)}
            style={{ aspectRatio: `${art.width} / ${art.height}` }}
            className="block h-auto w-full rounded-md border-[3px] border-stone-900 bg-white"
          />
          <span aria-hidden className="absolute right-2 bottom-2 rounded-full bg-stone-900/80 px-3 py-1 text-xs font-semibold text-white md:opacity-0 md:group-hover:opacity-100">
            Tap to zoom
          </span>
        </button>
      )}

      <dialog
        ref={dialog}
        onClose={() => setOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setOpen(false)
        }}
        aria-label={`${label}, full size`}
        className="m-0 h-dvh max-h-none w-dvw max-w-none bg-stone-950/95 p-0 backdrop:bg-stone-950/80"
        data-testid="page-zoom"
      >
        {open && (
          <div className="relative size-full overflow-auto overscroll-contain">
            <button
              type="button"
              onClick={() => setOpen(false)}
              autoFocus
              className="fixed top-3 right-3 z-10 rounded-full bg-white px-4 py-2 text-sm font-bold text-stone-900 shadow-lg focus-visible:outline-2 focus-visible:outline-offset-2"
            >
              Close
            </button>
            {/* Full resolution: wider than a phone screen, so the text is readable; scroll to pan. */}
            <img
              src={art.image_url}
              alt={art.alt_text}
              width={art.width}
              height={art.height}
              style={{ aspectRatio: `${art.width} / ${art.height}` }}
              className="mx-auto block h-auto w-[max(100%,1024px)] max-w-none md:w-auto md:max-w-full" />
          </div>
        )}
      </dialog>

      {page.transcript.length > 0 && (
        <details className="rounded-lg border border-stone-200 bg-white px-3 py-2">
          <summary className="cursor-pointer text-sm font-semibold text-stone-700">Read this page as text</summary>
          <div className="mt-2">
            <Transcript page={page} />
          </div>
        </details>
      )}
    </div>
  )
}
