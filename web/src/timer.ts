import { useEffect, useState } from 'react'

export const QUESTION_SECONDS = 25

export function secondsLeft(startedAt: number, now: number, limit = QUESTION_SECONDS): number {
  return Math.max(0, Math.ceil(limit - (now - startedAt) / 1000))
}

/** Seconds remaining, re-rendering a few times a second while `running`. */
export function useCountdown(startedAt: number, running: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running) return
    const id = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(id)
  }, [running])
  return secondsLeft(startedAt, now)
}
