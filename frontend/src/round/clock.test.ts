import { describe, expect, it } from 'vitest'
import { describeRemaining, formatRemaining, isoDuration, measureOffset, sampleFrom } from './clock'

describe('sampleFrom', () => {
  it('assumes the server read its clock at the midpoint of the round trip', () => {
    // Client is 5 s behind: sent at 1000, received at 1200, server said 6100.
    expect(sampleFrom(1000, 6100, 1200)).toEqual({ offsetMs: 5000, rttMs: 200 })
    expect(sampleFrom(10_000, 7_050, 10_100)).toEqual({ offsetMs: -3000, rttMs: 100 })
  })
})

/** A fake clock and server: each fetch advances local time by the next rtt; server = local + skew. */
function fakeNetwork(skewMs: number, rtts: number[]) {
  let local = 1_000_000
  let calls = 0
  const now = () => local
  const fetchNow = async () => {
    const rtt = rtts[calls++] ?? 50
    local += rtt / 2
    const server = local + skewMs
    local += rtt / 2
    return server
  }
  return { now, fetchNow, calls: () => calls }
}

describe('measureOffset', () => {
  it('uses one fast sample', async () => {
    const net = fakeNetwork(42_000, [80])
    expect(await measureOffset(net.fetchNow, net.now)).toEqual({ offsetMs: 42_000, rttMs: 80 })
    expect(net.calls()).toBe(1)
  })

  it('retries after a slow (cold start) sample and keeps the faster one', async () => {
    const net = fakeNetwork(-90_000, [30_000, 120])
    expect(await measureOffset(net.fetchNow, net.now)).toEqual({ offsetMs: -90_000, rttMs: 120 })
    expect(net.calls()).toBe(2)
  })

  it('keeps the slow sample if the retry fails', async () => {
    let n = 0
    let t = 0
    const now = () => t
    const fetchNow = async () => {
      if (n++ > 0) throw new Error('offline')
      t += 4000
      return 2000 + 7000
    }
    expect(await measureOffset(fetchNow, now)).toEqual({ offsetMs: 7000, rttMs: 4000 })
  })

  it('propagates a failing first sample (the hook then falls back to 0)', async () => {
    await expect(measureOffset(() => Promise.reject(new Error('down')))).rejects.toThrow('down')
  })
})

describe('formatting', () => {
  const s = 1000
  const m = 60 * s
  const h = 60 * m
  it.each([
    [0, '00:00', 'less than a minute', 'PT0H0M0S'],
    [-5 * s, '00:00', 'less than a minute', 'PT0H0M0S'],
    [59_999, '00:59', 'less than a minute', 'PT0H0M59S'],
    [3 * m + 12 * s, '03:12', '3 minutes', 'PT0H3M12S'],
    [h + m, '01:01:00', '1 hour 1 minute', 'PT1H1M0S'],
    [5 * h + 3 * m + 12 * s, '05:03:12', '5 hours 3 minutes', 'PT5H3M12S'],
    [26 * h + 4 * s, '1d 02:00:04', '1 day 2 hours', 'P1DT2H0M4S'],
  ])('%i ms → %s / %s / %s', (ms, short, spoken, iso) => {
    expect(formatRemaining(ms)).toBe(short)
    expect(describeRemaining(ms)).toBe(spoken)
    expect(isoDuration(ms)).toBe(iso)
  })
})
