// Working out where players go when you move them between bands on the admin page.
import type { AdminAnswer, BandKey, TierMove } from './api'

// Rarest first, the same order the game ranks them.
export const TIER_KEYS: BandKey[] = [
  'match_winner',
  'try_time',
  'line_break',
  'tackle_break',
  'hit_up',
]

/** One band up (-1) or down (1) for each player. A group stops at try time, because only one
 * player can be the match winner. Players with nowhere to go are left out. */
export function stepMoves(answers: AdminAnswer[], step: -1 | 1): TierMove[] {
  const top = answers.length > 1 ? 1 : 0
  return answers.flatMap((a) => {
    const to = TIER_KEYS.indexOf(a.band.key) + step
    if (to < top || to >= TIER_KEYS.length) return []
    return [{ player_id: a.player.id, band: TIER_KEYS[to] }]
  })
}

/** Everyone into one band (a drop). Nothing if that would make several match winners. */
export function dropMoves(answers: AdminAnswer[], band: BandKey): TierMove[] {
  if (band === 'match_winner' && answers.length > 1) return []
  return answers
    .filter((a) => a.band.key !== band)
    .map((a) => ({ player_id: a.player.id, band }))
}

/** Hand-placed players back to the algorithm's band. */
export function resetMoves(answers: AdminAnswer[]): TierMove[] {
  return answers.filter((a) => a.set_by_hand).map((a) => ({ player_id: a.player.id, band: null }))
}
