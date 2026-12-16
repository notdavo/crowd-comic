// Pure layout for speech bubbles drawn on top of a panel, in the panel's own pixel space
// (the SVG viewBox), so they scale crisply with the image at any size.
//
// Rules: bubbles stack from the top (reading order) inside the empty top band the art
// reserves; captions are boxes at the top-left with no tail; speech/thought bubbles centre on
// their speaker's anchor_x and point a tail at it. A later bubble never covers an earlier
// bubble's tail: it moves aside or wraps narrower instead.

export type BubbleKind = 'speech' | 'thought' | 'caption'

export interface Bubble {
  kind: BubbleKind
  text: string
  speaker?: string
  anchor_x?: number
}

export interface PlacedBubble {
  bubble: Bubble
  x: number // box left
  y: number // box top
  w: number
  h: number
  lines: string[]
  /** Tail tip (where the speaker is); null for captions. */
  tip: { x: number; y: number } | null
  /** Where the tail leaves the box bottom (centre x). */
  tailBaseX: number
}

export interface LayoutMetrics {
  fontSize: number
  lineHeight: number
  padX: number
  padY: number
  margin: number
  gap: number
  tailBase: number
}

/** Average glyph width as a fraction of font size: a little generous for comic fonts. */
export const CHAR_WIDTH = 0.56

export function metricsFor(width: number): LayoutMetrics {
  const fontSize = Math.round(width * 0.042)
  return {
    fontSize,
    lineHeight: Math.round(fontSize * 1.2),
    padX: Math.round(fontSize * 0.8),
    padY: Math.round(fontSize * 0.55),
    margin: Math.round(width * 0.03),
    gap: Math.round(fontSize * 0.6),
    tailBase: Math.round(fontSize * 0.45),
  }
}

/** Greedy word wrap to at most `maxChars` per line; words longer than that are split. */
export function wrapText(text: string, maxChars: number): string[] {
  const limit = Math.max(1, Math.floor(maxChars))
  const words = text.trim().split(/\s+/).filter(Boolean)
  const lines: string[] = []
  let line = ''
  for (let word of words) {
    while (word.length > limit) {
      if (line) lines.push(line)
      lines.push(word.slice(0, limit))
      word = word.slice(limit)
      line = ''
    }
    if (!line) line = word
    else if (line.length + 1 + word.length <= limit) line += ' ' + word
    else {
      lines.push(line)
      line = word
    }
  }
  if (line) lines.push(line)
  return lines.length ? lines : ['']
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

interface Interval {
  lo: number
  hi: number
}

/** Free horizontal segments of [lo, hi] after removing `blocked` (each padded by `pad`). */
function freeSegments(lo: number, hi: number, blocked: Interval[], pad: number): Interval[] {
  let segs: Interval[] = [{ lo, hi }]
  for (const b of blocked) {
    const next: Interval[] = []
    for (const s of segs) {
      if (b.hi + pad <= s.lo || b.lo - pad >= s.hi) next.push(s)
      else {
        if (b.lo - pad > s.lo) next.push({ lo: s.lo, hi: b.lo - pad })
        if (b.hi + pad < s.hi) next.push({ lo: b.hi + pad, hi: s.hi })
      }
    }
    segs = next
  }
  return segs
}

export function layoutBubbles(bubbles: Bubble[], width: number, height: number): PlacedBubble[] {
  const m = metricsFor(width)
  const charW = m.fontSize * CHAR_WIDTH
  const maxSpeechW = width * 0.46
  const minUsableW = width * 0.24
  const placed: PlacedBubble[] = []
  const tails: Interval[] = []

  // Top of a new box spanning [x, x + w]: below every earlier box it overlaps horizontally,
  // and a little below the previous bubble so reading order stays top-to-bottom.
  const topFor = (x: number, w: number) => {
    let y = m.margin
    const prev = placed.at(-1)
    if (prev) y = Math.max(y, prev.y + m.lineHeight)
    for (const p of placed) if (x < p.x + p.w + m.gap && x + w + m.gap > p.x) y = Math.max(y, p.y + p.h + m.gap)
    return y
  }

  const boxFor = (text: string, maxW: number) => {
    const lines = wrapText(text, (maxW - 2 * m.padX) / charW)
    const longest = Math.max(...lines.map((l) => l.length))
    return {
      lines,
      w: Math.min(maxW, Math.ceil(longest * charW + 2 * m.padX)),
      h: lines.length * m.lineHeight + 2 * m.padY,
    }
  }

  for (const bubble of bubbles) {
    if (bubble.kind === 'caption') {
      const box = boxFor(bubble.text, width - 2 * m.margin)
      placed.push({ bubble, x: m.margin, y: topFor(m.margin, box.w), ...box, tip: null, tailBaseX: 0 })
      continue
    }

    const anchor = clamp(bubble.anchor_x ?? 0.5, 0, 1) * width
    // Room left after avoiding earlier tails; take the segment nearest the speaker.
    const segs = freeSegments(m.margin, width - m.margin, tails, m.gap).filter(
      (s) => s.hi - s.lo >= minUsableW,
    )
    const dist = (s: Interval) => (anchor < s.lo ? s.lo - anchor : anchor > s.hi ? anchor - s.hi : 0)
    const seg = segs.sort((a, b) => dist(a) - dist(b))[0] ?? { lo: m.margin, hi: width - m.margin }

    const box = boxFor(bubble.text, Math.min(maxSpeechW, seg.hi - seg.lo))
    const x = clamp(anchor - box.w / 2, seg.lo, seg.hi - box.w)
    const inset = Math.min(box.h / 2, m.fontSize) + m.tailBase
    const tailBaseX = clamp(anchor, x + inset, x + box.w - inset)
    placed.push({ bubble, x, y: topFor(x, box.w), ...box, tip: { x: anchor, y: 0 }, tailBaseX })
    tails.push({
      lo: Math.min(tailBaseX, anchor) - m.tailBase,
      hi: Math.max(tailBaseX, anchor) + m.tailBase,
    })
  }

  // Every tail ends just below the whole stack, so none crosses a bubble placed after it.
  const stackBottom = Math.max(m.margin, ...placed.map((p) => p.y + p.h))
  const tipY = Math.min(height * 0.62, stackBottom + Math.max(m.fontSize * 1.6, height * 0.06))
  for (const p of placed) if (p.tip) p.tip.y = Math.max(tipY, p.y + p.h + m.fontSize)
  return placed
}

/** Accept only well-formed bubbles from the database's jsonb column. */
export function parseBubbles(raw: unknown): Bubble[] {
  if (!Array.isArray(raw)) return []
  return raw.flatMap((b): Bubble[] => {
    if (typeof b !== 'object' || b === null) return []
    const { kind, text, speaker, anchor_x } = b as Record<string, unknown>
    if (kind !== 'speech' && kind !== 'thought' && kind !== 'caption') return []
    if (typeof text !== 'string' || !text.trim()) return []
    return [
      {
        kind,
        text,
        ...(typeof speaker === 'string' ? { speaker } : {}),
        ...(typeof anchor_x === 'number' && Number.isFinite(anchor_x) ? { anchor_x } : {}),
      },
    ]
  })
}
