// Spoiler-free share text: bands only, never player names.
import type { BandKey, Question } from './api'
import { formatShortDate } from './dates'
import type { Results } from './storage'

const BAND_EMOJI: Record<BandKey, string> = {
  match_winner: '🏆',
  try_time: '🏉',
  line_break: '🟩',
  tackle_break: '🟨',
  hit_up: '🟧',
  time_up: '⬛',
}

// The live site. Most chat apps turn a bare domain into a link, so a shared score
// brings people straight to the game.
export const SITE = 'playclearyon.com'

export function bandEmoji(key: BandKey | undefined): string {
  return key ? BAND_EMOJI[key] : '⬜'
}

export function totalPoints(results: Results): number {
  return Object.values(results).reduce((sum, r) => sum + r.band.points, 0)
}

export function buildShareText(date: string, questions: Question[], results: Results): string {
  const squares = questions.map((q) => bandEmoji(results[q.id]?.band.key)).join('')
  return `Clearyon ${formatShortDate(date)} ${totalPoints(results)}m\n${squares}\n${SITE}`
}
