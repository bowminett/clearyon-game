// Ranks for a day's total metres (the most possible is 600: six match winners).
export const MAX_METRES = 600

export type Rank = { name: string; from: number }

export const RANKS: Rank[] = [
  { name: 'Train and trial', from: 0 },
  { name: 'First grader', from: 100 },
  { name: 'Origin', from: 250 },
  { name: 'Immortal', from: 500 },
]

export function rankFor(metres: number): Rank {
  return [...RANKS].reverse().find((r) => metres >= r.from) ?? RANKS[0]
}
