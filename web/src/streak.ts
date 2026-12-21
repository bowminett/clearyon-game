// Daily streak: how many days in a row you've played, ending today.
import { previousDay } from './dates'

export type Streak = { current: number; best: number }

export function computeStreak(played: string[], today: string): Streak {
  const days = new Set(played)
  let current = 0
  for (let d = today; days.has(d); d = previousDay(d)) current++

  let best = 0
  for (const day of days) {
    if (days.has(previousDay(day))) continue // not the start of a run
    let run = 0
    for (let d = day; days.has(d); d = nextDay(d)) run++
    best = Math.max(best, run)
  }
  return { current, best }
}

function nextDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + 1)
  return d.toISOString().slice(0, 10)
}
