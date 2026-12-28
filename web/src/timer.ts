import { useEffect, useState } from 'react'

/**
 * Seconds per question for a day's set. Decided by the set's date, not by when the update
 * goes live, so everyone ranked on the same day gets the same clock. To change it again,
 * add a newer date rather than editing these.
 */
export function questionSeconds(puzzleDate: string): number {
  return puzzleDate >= '2026-12-29' ? 35 : 25
}

export function secondsLeft(startedAt: number, now: number, limit: number): number {
  return Math.max(0, Math.ceil(limit - (now - startedAt) / 1000))
}

/** Seconds remaining, re-rendering a few times a second while `running`. */
export function useCountdown(startedAt: number, running: boolean, limit: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running) return
    const id = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(id)
  }, [running])
  return secondsLeft(startedAt, now, limit)
}
