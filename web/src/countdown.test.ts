import { describe, expect, it } from 'vitest'
import { formatCountdown } from './countdown'

describe('formatCountdown', () => {
  it('shows hours, minutes and seconds', () => {
    expect(formatCountdown(3_723_000)).toBe('1:02:03')
  })
  it('stops at zero', () => {
    expect(formatCountdown(-5000)).toBe('0:00:00')
  })
})
