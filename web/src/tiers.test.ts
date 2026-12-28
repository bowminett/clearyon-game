import { expect, test } from 'vitest'
import type { AdminAnswer, BandKey } from './api'
import { dropMoves, resetMoves, stepMoves } from './tiers'

const answer = (id: number, key: BandKey, set_by_hand = false) =>
  ({ player: { id }, band: { key }, set_by_hand }) as AdminAnswer

test('a group moves one band together', () => {
  const group = [answer(1, 'tackle_break'), answer(2, 'tackle_break')]
  expect(stepMoves(group, -1)).toEqual([
    { player_id: 1, band: 'line_break' },
    { player_id: 2, band: 'line_break' },
  ])
  expect(stepMoves(group, 1).map((m) => m.band)).toEqual(['hit_up', 'hit_up'])
})

test('one player can become match winner, a group cannot', () => {
  const a = answer(1, 'try_time')
  const b = answer(2, 'try_time')
  expect(stepMoves([a], -1)).toEqual([{ player_id: 1, band: 'match_winner' }])
  expect(stepMoves([a, b], -1)).toEqual([])
  expect(dropMoves([a, b], 'match_winner')).toEqual([])
})

test('players at the end stay put while the rest move', () => {
  const group = [answer(1, 'hit_up'), answer(2, 'tackle_break')]
  expect(stepMoves(group, 1)).toEqual([{ player_id: 2, band: 'hit_up' }])
})

test('drop skips players already there, reset skips ones never moved', () => {
  const group = [answer(1, 'line_break', true), answer(2, 'hit_up')]
  expect(dropMoves(group, 'line_break')).toEqual([{ player_id: 2, band: 'line_break' }])
  expect(resetMoves(group)).toEqual([{ player_id: 1, band: null }])
})
