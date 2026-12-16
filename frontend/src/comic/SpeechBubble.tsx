import { metricsFor, type PlacedBubble } from './bubbleLayout'

const INK = '#111111'
export const BUBBLE_FONT = "'Comic Neue', 'Comic Sans MS', 'Chalkboard SE', ui-rounded, system-ui, sans-serif"

interface Props {
  placed: PlacedBubble
  /** Panel width in viewBox units (drives font size and stroke). */
  panelWidth: number
}

/** One bubble in panel pixel space. Render inside an <svg viewBox="0 0 W H">. */
export function SpeechBubble({ placed, panelWidth }: Props) {
  const { bubble, x, y, w, h, lines, tip, tailBaseX } = placed
  const m = metricsFor(panelWidth)
  const stroke = Math.max(2, Math.round(panelWidth * 0.004))
  const caption = bubble.kind === 'caption'
  const thought = bubble.kind === 'thought'
  const rx = caption ? stroke : thought ? h / 2 : Math.min(h / 2, m.fontSize)
  const bottom = y + h

  const tail =
    tip && !thought
      ? `M ${tailBaseX - m.tailBase} ${bottom - stroke} L ${tip.x} ${tip.y} L ${tailBaseX + m.tailBase} ${bottom - stroke} Z`
      : null
  // Thought trail: three shrinking puffs from the bubble toward the speaker.
  const puffs =
    tip && thought
      ? [0.3, 0.62, 0.9].map((t, i) => ({
          cx: tailBaseX + (tip.x - tailBaseX) * t,
          cy: bottom + (tip.y - bottom) * t,
          r: m.fontSize * (0.42 - i * 0.1),
        }))
      : []

  return (
    <g data-kind={bubble.kind} data-testid="bubble">
      {tail && <path d={tail} fill="white" stroke={INK} strokeWidth={stroke} strokeLinejoin="round" />}
      {puffs.map((p, i) => (
        <circle key={i} cx={p.cx} cy={p.cy} r={p.r} fill="white" stroke={INK} strokeWidth={stroke} />
      ))}
      <rect
        x={x}
        y={y}
        width={w}
        height={h}
        rx={rx}
        fill={caption ? '#fdf3c7' : 'white'}
        stroke={INK}
        strokeWidth={stroke}
      />
      {/* Cover the box border where the tail joins it, so tail and box read as one shape. */}
      {tail && (
        <rect
          x={tailBaseX - m.tailBase + stroke}
          y={bottom - stroke * 1.5}
          width={2 * (m.tailBase - stroke)}
          height={stroke * 2}
          fill="white"
        />
      )}
      <text
        x={x + w / 2}
        y={y + m.padY}
        textAnchor="middle"
        dominantBaseline="hanging"
        fontFamily={BUBBLE_FONT}
        fontSize={m.fontSize}
        fontStyle={caption ? 'italic' : undefined}
        fill={INK}
      >
        {lines.map((line, i) => (
          <tspan key={i} x={x + w / 2} dy={i === 0 ? 0 : m.lineHeight}>
            {line}
          </tspan>
        ))}
      </text>
    </g>
  )
}
