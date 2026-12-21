import { expect, it } from 'vitest'
import { climbAt, climbDuration, rankFor } from './ranks'

it('maps metres to ranks', () => {
  expect(rankFor(0).name).toBe('Train and Trial')
  expect(rankFor(99).name).toBe('Train and Trial')
  expect(rankFor(100).name).toBe('First Grader')
  expect(rankFor(250).name).toBe('Origin')
  expect(rankFor(499).name).toBe('Origin')
  expect(rankFor(500).name).toBe('Immortal')
  expect(rankFor(600).name).toBe('Immortal')
})

it('climbs from zero to the total, slowing down near the end', () => {
  const total = 340
  const end = climbDuration(total)
  expect(climbAt(0, total)).toBe(0)
  expect(climbAt(end, total)).toBe(total)
  expect(climbAt(end + 1000, total)).toBe(total)
  const steps = Array.from({ length: 11 }, (_, i) => climbAt((end * i) / 10, total))
  for (let i = 1; i < steps.length; i++) expect(steps[i]).toBeGreaterThanOrEqual(steps[i - 1])
  // More ground covered in the first tenth than the last.
  expect(steps[1] - steps[0]).toBeGreaterThan(steps[10] - steps[9])
})

it('has nothing to climb for zero metres', () => {
  expect(climbDuration(0)).toBe(0)
  expect(climbAt(0, 0)).toBe(0)
})
