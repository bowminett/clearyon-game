import { describe, expect, it } from 'vitest'
import { computeStreak } from './streak'

describe('computeStreak', () => {
  it('counts consecutive days ending today', () => {
    const played = ['2026-12-30', '2026-12-31', '2027-01-01']
    expect(computeStreak(played, '2027-01-01')).toEqual({ current: 3, best: 3 })
  })

  it('a missed day resets the current streak but keeps the best', () => {
    const played = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-05']
    expect(computeStreak(played, '2026-12-05')).toEqual({ current: 1, best: 3 })
  })

  it('is zero before you play today', () => {
    expect(computeStreak(['2026-12-04'], '2026-12-05')).toEqual({ current: 0, best: 1 })
  })
})
