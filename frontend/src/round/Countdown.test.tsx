import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Countdown } from './Countdown'

const T0 = Date.parse('2026-12-16T17:00:00Z')

describe('Countdown', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(T0)
  })
  afterEach(() => vi.useRealTimers())

  it('ticks down every second and fires onElapsed once at zero', () => {
    const onElapsed = vi.fn()
    render(<Countdown closesAtMs={T0 + 3000} offsetMs={0} onElapsed={onElapsed} />)
    const timer = screen.getByRole('timer')
    expect(timer).toHaveTextContent('00:03')
    expect(timer).toHaveAttribute('aria-label', 'less than a minute')
    act(() => vi.advanceTimersByTime(1000))
    expect(timer).toHaveTextContent('00:02')
    act(() => vi.advanceTimersByTime(5000))
    expect(timer).toHaveTextContent('00:00')
    expect(onElapsed).toHaveBeenCalledTimes(1)
    act(() => vi.advanceTimersByTime(5000))
    expect(onElapsed).toHaveBeenCalledTimes(1)
  })

  it('corrects for a client clock that runs behind the server', () => {
    // Server is 10 minutes ahead: 1 h left on the local clock is really 50 min.
    render(<Countdown closesAtMs={T0 + 3_600_000} offsetMs={600_000} />)
    expect(screen.getByRole('timer')).toHaveTextContent('50:00')
    expect(screen.getByRole('timer')).toHaveAttribute('dateTime', 'PT0H50M0S')
  })

  it('shows zero and fires immediately for a past close', () => {
    const onElapsed = vi.fn()
    render(<Countdown closesAtMs={T0 - 1} offsetMs={0} onElapsed={onElapsed} />)
    expect(screen.getByRole('timer')).toHaveTextContent('00:00')
    expect(onElapsed).toHaveBeenCalledTimes(1)
  })

  it('stops ticking when unmounted', () => {
    const { unmount } = render(<Countdown closesAtMs={T0 + 10_000} offsetMs={0} />)
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
