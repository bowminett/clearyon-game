// Timing of the answer reveal: how far the runner has got `t` seconds after an answer.
// Pure maths, shared by the pitch (runner) and the feedback panel (counter and
// band ladder) so they stay in step. Skipping just moves the start time back.

import type { BandKey } from '../api'

/** Seconds he stands crouched before he goes. */
export const WIND_UP = 0.5

/** The bands in the order the runner passes them, with the metres each needs. */
export const TIERS: readonly { key: BandKey; label: string; at: number }[] = [
  { key: 'hit_up', label: 'Hit-up', at: 10 },
  { key: 'tackle_break', label: 'Tackle break', at: 30 },
  { key: 'line_break', label: 'Line break', at: 60 },
  { key: 'try_time', label: 'Try time', at: 85 },
  { key: 'match_winner', label: 'Match winner', at: 100 },
]

/** Total length of the reveal in seconds: bigger gains get a longer, tenser run. */
export function revealDuration(points: number): number {
  if (points <= 0) return 0.6
  return WIND_UP + 1.1 + 2.6 * Math.min(points, 100) / 100
}

/**
 * Fast start, slow finish: covers most of the ground early, then crawls over the
 * last few metres, which is where the suspense is (will he reach the next band?).
 */
export function easeOut(x: number): number {
  const c = Math.min(1, Math.max(0, x))
  return 1 - (1 - c) ** 2.5
}

/** Metres gained `t` seconds into the reveal. */
export function gainedAt(t: number, points: number): number {
  if (points <= 0 || t <= WIND_UP) return 0
  const run = revealDuration(points) - WIND_UP
  return points * easeOut((t - WIND_UP) / run)
}

/** 0..1 through the running part (after the wind-up). */
export function runProgress(t: number, points: number): number {
  if (points <= 0) return t >= revealDuration(points) ? 1 : 0
  const run = revealDuration(points) - WIND_UP
  return Math.min(1, Math.max(0, (t - WIND_UP) / run))
}

/** How many bands the runner has passed after `metres`. */
export function tiersPassed(metres: number): number {
  // A hair of slack so floating point (99.9999...) still counts as 100.
  return TIERS.filter((tier) => metres >= tier.at - 1e-6).length
}

/** Seconds since `start` (a performance.now() timestamp). */
export function elapsed(start: number, now: number): number {
  return Math.max(0, (now - start) / 1000)
}

/** A start time that makes the reveal already finished: used to skip it. */
export function skippedStart(points: number, now: number): number {
  return now - revealDuration(points) * 1000
}
