// Ranks for a day's total metres (the most possible is 600: six match winners).
export const MAX_METRES = 600

export type Rank = { name: string; from: number }

export const RANKS: Rank[] = [
  { name: 'Train and Trial', from: 0 },
  { name: 'First Grader', from: 100 },
  { name: 'Origin', from: 250 },
  { name: 'Immortal', from: 500 },
]

export function rankFor(metres: number): Rank {
  return [...RANKS].reverse().find((r) => metres >= r.from) ?? RANKS[0]
}

/** How long the results-screen climb up the rank line takes, in ms: longer for more metres. */
export function climbDuration(metres: number): number {
  return metres <= 0 ? 0 : 900 + 4 * Math.min(metres, MAX_METRES)
}

/** Metres shown `ms` into the climb: quick at first, slowing near the total for suspense. */
export function climbAt(ms: number, metres: number): number {
  const duration = climbDuration(metres)
  if (ms >= duration) return metres
  const p = Math.max(0, ms) / duration
  return metres * (1 - (1 - p) ** 3)
}
