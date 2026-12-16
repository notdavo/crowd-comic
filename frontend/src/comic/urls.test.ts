import { describe, expect, it } from 'vitest'
import { pageHref, parsePageNumber } from './urls'

describe('parsePageNumber', () => {
  it.each([
    ['1', 1],
    ['10', 10],
    ['32767', 32767],
  ])('accepts %s', (raw, n) => expect(parsePageNumber(raw)).toBe(n))

  it.each(['0', '-1', '01', '1.5', '1e2', 'abc', '', ' 1', '32768', '999999'])('rejects %j', (raw) =>
    expect(parsePageNumber(raw)).toBeNull(),
  )

  it('is undefined when the segment is absent', () => expect(parsePageNumber(undefined)).toBeUndefined())
})

it('builds page permalinks', () => expect(pageHref('signal-lost', 3)).toBe('/c/signal-lost/p/3'))
