import { describe, expect, it } from 'vitest'
import { lineLabel, linesBetween, metresToX, stepTowards, triesScored } from './motion'

describe('stepTowards', () => {
  it('moves at the given speed', () => {
    expect(stepTowards(0, 60, 0.5, 20)).toBe(10)
  })
  it('lands exactly on the target without overshooting', () => {
    expect(stepTowards(55, 60, 1, 20)).toBe(60)
  })
  it('stays put when already there', () => {
    expect(stepTowards(60, 60, 1)).toBe(60)
  })
})

describe('metresToX', () => {
  it('puts the runner at runnerX and the rest relative to it', () => {
    expect(metresToX(40, 40, 100, 6)).toBe(100)
    expect(metresToX(50, 40, 100, 6)).toBe(160)
  })
})

describe('linesBetween', () => {
  it('lists lines in range, never before the start of the field', () => {
    expect(linesBetween(-25, 32, 10)).toEqual([0, 10, 20, 30])
  })
})

describe('triesScored', () => {
  it('counts each 100 m line crossed', () => {
    expect(triesScored(90, 110)).toBe(1)
    expect(triesScored(10, 95)).toBe(0)
    expect(triesScored(95, 300)).toBe(3)
  })
})

describe('lineLabel', () => {
  it('counts 10..50..10 like a real field, with try lines', () => {
    expect([10, 50, 60, 90, 100, 130].map(lineLabel)).toEqual(['10', '50', '40', '10', 'TRY', '30'])
  })
})
