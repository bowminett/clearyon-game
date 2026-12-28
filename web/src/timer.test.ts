import { describe, expect, it } from 'vitest'
import { questionSeconds, secondsLeft } from './timer'

describe('questionSeconds', () => {
  it('is 25 up to 28 December 2026 and 30 from the 29th on', () => {
    expect(questionSeconds('2026-12-28')).toBe(25)
    expect(questionSeconds('2026-12-29')).toBe(30)
    expect(questionSeconds('2027-01-01')).toBe(30)
  })
})

describe('secondsLeft', () => {
  const start = 1_000_000

  it('starts at the full limit', () => {
    expect(secondsLeft(start, start, 25)).toBe(25)
  })

  it('rounds up so the last second still shows 1', () => {
    expect(secondsLeft(start, start + 24_100, 25)).toBe(1)
  })

  it('never goes below zero, e.g. after a long refresh', () => {
    expect(secondsLeft(start, start + 60_000, 25)).toBe(0)
  })
})
