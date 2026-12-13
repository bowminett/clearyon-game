import { describe, expect, it } from 'vitest'
import { BALL, PALETTE, RUN_A, RUN_B, STAND, withoutBall } from './sprites'

describe.each([
  ['RUN_A', RUN_A],
  ['RUN_B', RUN_B],
  ['STAND', STAND],
  ['BALL', BALL],
])('%s', (_name, sprite) => {
  it('has rows of equal width', () => {
    expect(new Set(sprite.map((r) => r.length)).size).toBe(1)
  })
  it('only uses palette colours', () => {
    const used = new Set(sprite.join('').replace(/\./g, ''))
    for (const c of used) expect(PALETTE).toHaveProperty(c)
  })
})

it('withoutBall removes every ball pixel', () => {
  expect(withoutBall(STAND).join('')).not.toMatch(/[bB]/)
})
