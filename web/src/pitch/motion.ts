// Pure maths for the pitch: where things are and how the runner moves.
// No canvas or React here, so it's simple to unit test.

/** Run speed in metres per second of animation (a real winger does about 10). */
export const RUN_SPEED = 28

/** Distance between try lines: crossing a multiple of this scores a try. */
export const TRY_EVERY = 100

/** Move `current` towards `target` by at most speed * dt; never overshoots. */
export function stepTowards(current: number, target: number, dtSeconds: number, speed = RUN_SPEED) {
  const step = speed * dtSeconds
  if (Math.abs(target - current) <= step) return target
  return current + Math.sign(target - current) * step
}

/** Screen x (CSS px) of a point `metres` along the field when the camera follows the runner. */
export function metresToX(metres: number, runnerMetres: number, runnerX: number, pxPerMetre: number) {
  return runnerX + (metres - runnerMetres) * pxPerMetre
}

/** Field lines (every `spacing` m) that fall inside [fromM, toM]. */
export function linesBetween(fromM: number, toM: number, spacing: number): number[] {
  const lines: number[] = []
  for (let m = Math.ceil(fromM / spacing) * spacing; m <= toM; m += spacing) {
    if (m >= 0) lines.push(m)
  }
  return lines
}

/** How many try lines the runner crosses going from `from` to `to` metres. */
export function triesScored(from: number, to: number): number {
  return Math.max(0, Math.floor(to / TRY_EVERY) - Math.floor(from / TRY_EVERY))
}

/** The number painted on the grass for a line: counts up to 50 then back down, like a real field. */
export function lineLabel(metres: number): string {
  const within = metres % TRY_EVERY
  if (within === 0) return 'TRY'
  return String(within <= 50 ? within : TRY_EVERY - within)
}
