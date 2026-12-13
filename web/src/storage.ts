// Browser storage: an anonymous session id, each day's answers (so a refresh doesn't
// lose progress) and when each question was first shown (so a refresh doesn't reset
// the timer).
import type { GuessResult } from './api'

export type Results = Record<number, GuessResult> // keyed by question id

export function getSessionId(): string {
  let id = localStorage.getItem('clearyon:session')
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem('clearyon:session', id)
  }
  return id
}

export function loadResults(date: string): Results {
  return JSON.parse(localStorage.getItem(`clearyon:results:${date}`) ?? '{}') as Results
}

export function saveResults(date: string, results: Results): void {
  localStorage.setItem(`clearyon:results:${date}`, JSON.stringify(results))
}

/** When this question was first shown; recorded on the first call. */
export function questionStartedAt(questionId: number): number {
  const key = `clearyon:started:${questionId}`
  const saved = localStorage.getItem(key)
  if (saved) return Number(saved)
  const now = Date.now()
  localStorage.setItem(key, String(now))
  return now
}
