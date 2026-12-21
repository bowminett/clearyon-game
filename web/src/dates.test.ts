import { expect, it } from 'vitest'
import { formatDate, formatShortDate, previousDay } from './dates'

it('formats API dates as DD/MM/YYYY', () => {
  expect(formatDate('2026-12-13')).toBe('13/12/2026')
  expect(formatDate('2027-01-05')).toBe('05/01/2027')
})

it('formats share dates as DD/MM', () => {
  expect(formatShortDate('2026-12-13')).toBe('13/12')
})

it('steps back a day across months and years', () => {
  expect(previousDay('2027-01-01')).toBe('2026-12-31')
  expect(previousDay('2026-03-01')).toBe('2026-02-28')
})
