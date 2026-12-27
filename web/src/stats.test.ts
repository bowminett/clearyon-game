import { describe, expect, it } from 'vitest'
import { axisTicks, percent } from './stats'

describe('axisTicks', () => {
  it('uses whole, round steps that cover the tallest bar', () => {
    expect(axisTicks(0)).toEqual([0, 1])
    expect(axisTicks(3)).toEqual([0, 1, 2, 3])
    expect(axisTicks(7)).toEqual([0, 2, 4, 6, 8])
    expect(axisTicks(130)).toEqual([0, 50, 100, 150])
  })
})

describe('percent', () => {
  it('rounds, and shows a dash before there is any data', () => {
    expect(percent(16, 19)).toBe('84%')
    expect(percent(0, 0)).toBe('–')
  })
})
