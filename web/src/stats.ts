// Small sums for the admin stats panel.

/** Whole-number gridlines from 0 to at least `max`, at most five of them: 7 -> [0, 2, 4, 6, 8]. */
export function axisTicks(max: number): number[] {
  const steps = [1, 2, 5]
  let step = 1
  for (let i = 0; step * 4 < max; i++) step = steps[i % 3] * 10 ** Math.floor(i / 3)
  const ticks = [0]
  while (ticks[ticks.length - 1] < Math.max(max, 1)) ticks.push(ticks.length * step)
  return ticks
}

/** "84%", or "–" when there's nothing to divide by yet. */
export function percent(part: number, whole: number): string {
  return whole === 0 ? '–' : `${Math.round((100 * part) / whole)}%`
}
