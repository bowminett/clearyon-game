// Spoiler-free share text: scores only, never player names.
import type { Question } from './api'
import type { Results } from './storage'

export function scoreEmoji(score: number | undefined): string {
  if (score === undefined) return '⬜'
  if (score === 0) return '🟥'
  if (score < 50) return '🟨'
  if (score < 90) return '🟩'
  return '💎'
}

export function totalScore(results: Results): number {
  return Object.values(results).reduce((sum, r) => sum + r.score, 0)
}

export function buildShareText(date: string, questions: Question[], results: Results): string {
  const squares = questions.map((q) => scoreEmoji(results[q.id]?.score)).join('')
  return `Clearyon ${date}\n${squares}\nRarity ${totalScore(results)}/${questions.length * 100}`
}
