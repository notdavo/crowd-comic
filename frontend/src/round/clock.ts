// Clock-skew correction for the round countdown. The browser's clock can be minutes off; the
// server's (GET /api/time) is the reference. One request gives one sample: the server read its
// clock somewhere between our send (t0) and receive (t1), so the midpoint is the best estimate.

export interface ClockSample {
  /** serverNow - clientNow, in ms. Add it to Date.now() to get the server's time. */
  offsetMs: number
  /** Round trip of the sample, in ms. The error of `offsetMs` is at most half of it. */
  rttMs: number
}

export function sampleFrom(t0: number, serverMs: number, t1: number): ClockSample {
  return { offsetMs: Math.round(serverMs - (t0 + t1) / 2), rttMs: t1 - t0 }
}

/** A slow first sample (a cold free-tier API) is imprecise, so take one more if it's over this. */
export const MAX_GOOD_RTT_MS = 1000

/**
 * Measure the clock offset with `fetchNow` (resolves to the server's time in ms). Takes a second
 * sample when the first round trip was slow and keeps the more precise one.
 */
export async function measureOffset(
  fetchNow: () => Promise<number>,
  now: () => number = Date.now,
): Promise<ClockSample> {
  const take = async () => {
    const t0 = now()
    const server = await fetchNow()
    return sampleFrom(t0, server, now())
  }
  const first = await take()
  if (first.rttMs <= MAX_GOOD_RTT_MS) return first
  const second = await take().catch(() => first)
  return second.rttMs < first.rttMs ? second : first
}

/** Split a duration into whole days / hours / minutes / seconds (negative counts as zero). */
export function splitDuration(ms: number) {
  const total = Math.max(0, Math.floor(ms / 1000))
  return {
    days: Math.floor(total / 86_400),
    hours: Math.floor((total % 86_400) / 3600),
    minutes: Math.floor((total % 3600) / 60),
    seconds: total % 60,
  }
}

const pad = (n: number) => String(n).padStart(2, '0')

/** Compact, fixed-width-ish display: "1d 02:03:04", "05:03:12", "03:12". */
export function formatRemaining(ms: number): string {
  const { days, hours, minutes, seconds } = splitDuration(ms)
  const clock = hours > 0 || days > 0 ? `${pad(hours)}:${pad(minutes)}:${pad(seconds)}` : `${pad(minutes)}:${pad(seconds)}`
  return days > 0 ? `${days}d ${clock}` : clock
}

/** Spoken form for screen readers, to the minute: "5 hours 3 minutes", "less than a minute". */
export function describeRemaining(ms: number): string {
  const { days, hours, minutes } = splitDuration(ms)
  const parts: string[] = []
  const unit = (n: number, word: string) => n > 0 && parts.push(`${n} ${word}${n === 1 ? '' : 's'}`)
  unit(days, 'day')
  unit(hours, 'hour')
  unit(minutes, 'minute')
  return parts.length ? parts.join(' ') : 'less than a minute'
}

/** ISO 8601 duration for <time dateTime>: "PT5H3M12S". */
export function isoDuration(ms: number): string {
  const { days, hours, minutes, seconds } = splitDuration(ms)
  return `P${days ? `${days}D` : ''}T${hours}H${minutes}M${seconds}S`
}
