import { describe, expect, it } from 'vitest'
import {
  easeOut,
  elapsed,
  gainedAt,
  revealDuration,
  runProgress,
  skippedStart,
  tiersPassed,
  WIND_UP,
} from './reveal'

describe('reveal timing', () => {
  it('stands still during the wind-up', () => {
    expect(gainedAt(WIND_UP / 2, 60)).toBe(0)
  })

  it('lands exactly on the points at the end', () => {
    for (const points of [10, 30, 60, 85, 100]) {
      expect(gainedAt(revealDuration(points), points)).toBeCloseTo(points)
      expect(gainedAt(revealDuration(points) + 5, points)).toBeCloseTo(points)
    }
  })

  it('never goes backwards', () => {
    let last = 0
    for (let t = 0; t <= revealDuration(100); t += 0.05) {
      const g = gainedAt(t, 100)
      expect(g).toBeGreaterThanOrEqual(last)
      last = g
    }
  })

  it('covers most ground early and crawls at the end', () => {
    expect(easeOut(0.5)).toBeGreaterThan(0.8)
    expect(easeOut(0.9) - easeOut(0.8)).toBeLessThan(0.03)
  })

  it('gives bigger gains a longer run', () => {
    expect(revealDuration(100)).toBeGreaterThan(revealDuration(10))
    expect(revealDuration(0)).toBeLessThan(revealDuration(10))
  })

  it('a time-up has no run', () => {
    expect(gainedAt(10, 0)).toBe(0)
    expect(runProgress(revealDuration(0), 0)).toBe(1)
  })
})

describe('tiersPassed', () => {
  it('counts the bands reached', () => {
    expect(tiersPassed(0)).toBe(0)
    expect(tiersPassed(9.9)).toBe(0)
    expect(tiersPassed(10)).toBe(1)
    expect(tiersPassed(60)).toBe(3)
    expect(tiersPassed(99.9999999)).toBe(5)
  })
})

describe('skipping', () => {
  it('a skipped start is already finished', () => {
    const now = 50_000
    expect(elapsed(skippedStart(85, now), now)).toBeCloseTo(revealDuration(85))
  })
})
