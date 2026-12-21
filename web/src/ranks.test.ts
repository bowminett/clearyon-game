import { expect, it } from 'vitest'
import { rankFor } from './ranks'

it('maps metres to ranks', () => {
  expect(rankFor(0).name).toBe('Train and trial')
  expect(rankFor(99).name).toBe('Train and trial')
  expect(rankFor(100).name).toBe('First grader')
  expect(rankFor(250).name).toBe('Origin')
  expect(rankFor(499).name).toBe('Origin')
  expect(rankFor(500).name).toBe('Immortal')
  expect(rankFor(600).name).toBe('Immortal')
})
