import { describe, expect, it } from 'vitest'
import { layoutBubbles, metricsFor, parseBubbles, wrapText, type Bubble } from './bubbleLayout'

const W = 1024
const H = 1024

describe('wrapText', () => {
  it('wraps greedily on word boundaries', () => {
    expect(wrapText('The lighthouse? It has been dark', 16)).toEqual(['The lighthouse?', 'It has been dark'])
  })
  it('splits words longer than a line', () => {
    expect(wrapText('aaaaaaaaaa bb', 4)).toEqual(['aaaa', 'aaaa', 'aa', 'bb'])
  })
  it('collapses whitespace and never returns zero lines', () => {
    expect(wrapText('  hi   there ', 20)).toEqual(['hi there'])
    expect(wrapText('', 10)).toEqual([''])
  })
})

describe('layoutBubbles', () => {
  const inside = (b: { x: number; y: number; w: number; h: number }) =>
    b.x >= 0 && b.y >= 0 && b.x + b.w <= W && b.y + b.h <= H

  it('stacks bubbles top-down in reading order, inside the panel', () => {
    const placed = layoutBubbles(
      [
        { kind: 'caption', text: 'Night one. The radio was supposed to be broken.' },
        { kind: 'speech', speaker: 'Mia', text: 'Hello? Is someone there?', anchor_x: 0.35 },
      ],
      W,
      H,
    )
    expect(placed).toHaveLength(2)
    const [cap, speech] = placed
    expect(cap.tip).toBeNull()
    expect(speech.y).toBeGreaterThan(cap.y + cap.h)
    expect(placed.every(inside)).toBe(true)
  })

  it('points the tail at the speaker, below the bubble', () => {
    const [b] = layoutBubbles([{ kind: 'speech', text: 'Hi', anchor_x: 0.8 }], W, H)
    expect(b.tip!.x).toBeCloseTo(0.8 * W)
    expect(b.tip!.y).toBeGreaterThan(b.y + b.h)
    expect(b.tailBaseX).toBeGreaterThanOrEqual(b.x)
    expect(b.tailBaseX).toBeLessThanOrEqual(b.x + b.w)
  })

  it('clamps bubbles near the edges into the panel', () => {
    const placed = layoutBubbles(
      [
        { kind: 'speech', text: 'Far left speaker says a long line here', anchor_x: 0 },
        { kind: 'thought', text: 'Far right', anchor_x: 1 },
      ],
      W,
      H,
    )
    expect(placed.every(inside)).toBe(true)
  })

  it("keeps a later bubble off an earlier bubble's tail", () => {
    const placed = layoutBubbles(
      [
        { kind: 'speech', speaker: 'Bolt', text: 'Signal source: that way.', anchor_x: 0.41 },
        { kind: 'speech', speaker: 'Mia', text: "The lighthouse? It's been dark for twenty years.", anchor_x: 0.22 },
      ],
      W,
      H,
    )
    const [first, second] = placed
    const tailLo = Math.min(first.tailBaseX, first.tip!.x) - metricsFor(W).tailBase
    const tailHi = Math.max(first.tailBaseX, first.tip!.x) + metricsFor(W).tailBase
    const overlaps = second.x < tailHi && second.x + second.w > tailLo
    expect(overlaps).toBe(false)
    expect(second.tip!.y).toBe(first.tip!.y) // tails end together below the stack
    expect(first.tip!.y).toBeGreaterThan(second.y + second.h)
  })

  it('staggers bubbles that sit side by side instead of stacking them', () => {
    const [left, right] = layoutBubbles(
      [
        { kind: 'speech', text: 'Signal source: that way.', anchor_x: 0.2 },
        { kind: 'speech', text: "The lighthouse? It's been dark for twenty years.", anchor_x: 0.75 },
      ],
      W,
      H,
    )
    expect(right.x).toBeGreaterThan(left.x + left.w)
    expect(right.y).toBeGreaterThan(left.y) // still reads second
    expect(right.y).toBeLessThan(left.y + left.h)
  })

  it('stays in the top band of the panel', () => {
    const placed = layoutBubbles([{ kind: 'speech', text: 'Short', anchor_x: 0.5 }], W, H)
    expect(placed[0].tip!.y).toBeLessThanOrEqual(H * 0.62)
  })
})

describe('parseBubbles', () => {
  it('keeps valid bubbles and drops malformed ones', () => {
    const raw: unknown = [
      { kind: 'speech', text: 'ok', speaker: 'Mia', anchor_x: 0.3 },
      { kind: 'caption', text: 'cap' },
      { kind: 'shout', text: 'no' },
      { kind: 'speech', text: '   ' },
      { kind: 'speech', text: 'bad anchor', anchor_x: 'x' },
      null,
      'nope',
    ]
    expect(parseBubbles(raw)).toEqual<Bubble[]>([
      { kind: 'speech', text: 'ok', speaker: 'Mia', anchor_x: 0.3 },
      { kind: 'caption', text: 'cap' },
      { kind: 'speech', text: 'bad anchor' },
    ])
  })
  it('returns [] for non-arrays', () => {
    expect(parseBubbles({ kind: 'speech' })).toEqual([])
    expect(parseBubbles(null)).toEqual([])
  })
})
