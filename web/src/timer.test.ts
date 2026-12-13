import { describe, expect, it } from 'vitest'
import { secondsLeft } from './timer'

describe('secondsLeft', () => {
  const start = 1_000_000

  it('starts at the full limit', () => {
    expect(secondsLeft(start, start)).toBe(25)
  })

  it('rounds up so the last second still shows 1', () => {
    expect(secondsLeft(start, start + 24_100)).toBe(1)
  })

  it('never goes below zero, e.g. after a long refresh', () => {
    expect(secondsLeft(start, start + 60_000)).toBe(0)
  })
})
