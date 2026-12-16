import { useMemo, useState } from 'react'
import type { Panel } from './api'
import { layoutBubbles } from './bubbleLayout'
import { SpeechBubble } from './SpeechBubble'

/** One panel: the image, an SVG bubble overlay in the image's pixel space, and a text
 * transcript for screen readers (the SVG itself is decorative). */
export function ComicPanel({ panel, priority = false }: { panel: Panel; priority?: boolean }) {
  const { width, height, bubbles } = panel
  const placed = useMemo(() => layoutBubbles(bubbles, width, height), [bubbles, width, height])
  const [failed, setFailed] = useState(false)

  return (
    <figure
      className="relative overflow-hidden rounded-md border-[3px] border-stone-900 bg-white"
      style={{ aspectRatio: `${width} / ${height}` }}
      data-testid="panel"
    >
      {failed ? (
        <div role="img" aria-label={panel.alt_text} className="flex size-full items-center justify-center p-6 text-center text-sm text-stone-500">
          Image unavailable. {panel.alt_text}
        </div>
      ) : (
        <img
          src={panel.image_url}
          alt={panel.alt_text}
          width={width}
          height={height}
          loading={priority ? 'eager' : 'lazy'}
          decoding="async"
          onError={() => setFailed(true)}
          className="block size-full object-cover"
        />
      )}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="pointer-events-none absolute inset-0 size-full"
        aria-hidden
      >
        {placed.map((p, i) => (
          <SpeechBubble key={i} placed={p} panelWidth={width} />
        ))}
      </svg>
      {bubbles.length > 0 && (
        <figcaption className="sr-only">
          {bubbles.map((b, i) => (
            <span key={i}>
              {b.kind === 'caption' ? b.text : `${b.speaker ?? 'Someone'} ${b.kind === 'thought' ? 'thinks' : 'says'}: ${b.text}`}{' '}
            </span>
          ))}
        </figcaption>
      )}
    </figure>
  )
}
