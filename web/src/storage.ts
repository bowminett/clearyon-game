// Browser storage: an anonymous session id, and each day's answers so a refresh
// doesn't lose progress.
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
