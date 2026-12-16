import { useEffect, useRef, useState } from 'react'
import { describeRemaining, formatRemaining, isoDuration } from './clock'

/** Ms left until `closesAtMs` on the server's clock (`Date.now() + offsetMs`), never negative. */
function remaining(closesAtMs: number, offsetMs: number) {
  return Math.max(0, closesAtMs - (Date.now() + offsetMs))
}

/**
 * Live countdown to `closesAtMs`, corrected by `offsetMs` (server minus client clock). Ticks once
 * a second and calls `onElapsed` once when it reaches zero. The visible digits are hidden from
 * screen readers, which get a per-minute label instead of a per-second announcement.
 */
export function Countdown({
  closesAtMs,
  offsetMs,
  onElapsed,
}: {
  closesAtMs: number
  offsetMs: number
  onElapsed?: () => void
}) {
  const [left, setLeft] = useState(() => remaining(closesAtMs, offsetMs))
  const elapsedRef = useRef(onElapsed)
  useEffect(() => {
    elapsedRef.current = onElapsed
  })

  useEffect(() => {
    let fired = false
    const tick = () => {
      const ms = remaining(closesAtMs, offsetMs)
      setLeft(ms)
      if (ms === 0 && !fired) {
        fired = true
        elapsedRef.current?.()
      }
      return ms
    }
    if (tick() === 0) return
    // Align ticks to the second boundary of the corrected clock so digits change together.
    let id: ReturnType<typeof setTimeout>
    const schedule = () => {
      const ms = remaining(closesAtMs, offsetMs)
      id = setTimeout(() => {
        if (tick() > 0) schedule()
      }, (ms % 1000) + 5)
    }
    schedule()
    return () => clearTimeout(id)
  }, [closesAtMs, offsetMs])

  return (
    <time
      dateTime={isoDuration(left)}
      role="timer"
      aria-label={describeRemaining(left)}
      className="font-mono text-2xl font-black tabular-nums tracking-tight"
      data-testid="countdown"
    >
      <span aria-hidden>{formatRemaining(left)}</span>
    </time>
  )
}
