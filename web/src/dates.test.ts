import { expect, it } from 'vitest'
import { formatDate } from './dates'

it('formats API dates as DD/MM/YYYY', () => {
  expect(formatDate('2026-12-13')).toBe('13/12/2026')
  expect(formatDate('2027-01-05')).toBe('05/01/2027')
})
