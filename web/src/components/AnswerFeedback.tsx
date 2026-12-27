import { useEffect, useRef, useState } from 'react'
import type { GuessResult } from '../api'
import { elapsed, gainedAt, revealDuration, tiersPassed, TIERS, WIND_UP } from '../pitch/reveal'
import { bandEmoji } from '../share'
import { sfx } from '../sound'

type Props = {
  result: GuessResult
  isLast: boolean
  /** performance.now() when the reveal started; moved back to skip it. */
  start: number
  onSkip: () => void
  onRevealed: () => void
  onNext: () => void
}

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/**
 * The answer's result, revealed slowly: the runner goes, the counter ticks up, each
 * band lights as he passes it, and only when he stops does the band slam in.
 * Timing comes from pitch/reveal.ts, the same clock the pitch uses.
 */
export function AnswerFeedback({ result, isLast, start, onSkip, onRevealed, onNext }: Props) {
  const { band, player } = result
  const points = band.points
  const duration = revealDuration(points)
  // Checked once, when the panel appears (a function, so it isn't re-run on every render).
  const [alreadyDone] = useState(
    () => prefersReducedMotion() || elapsed(start, performance.now()) >= duration,
  )
  const [done, setDone] = useState(alreadyDone)
  const [passed, setPassed] = useState(alreadyDone ? tiersPassed(points) : 0)
  const counter = useRef<HTMLSpanElement>(null)
  const next = useRef<HTMLButtonElement>(null)
  const mountedAt = useRef(0)

  useEffect(() => {
    mountedAt.current = performance.now()
    // On phones the keyboard may have scrolled the page: bring the pitch back into view.
    window.scrollTo({ top: 0 })
  }, [])

  useEffect(() => {
    if (done) return
    let raf = 0
    let lastTick = 0
    let lastTiers = 0
    const startedEarly = elapsed(start, performance.now()) < WIND_UP
    if (startedEarly && points > 0) sfx.windUp()

    const loop = (now: number) => {
      const t = elapsed(start, now)
      const gained = gainedAt(t, points)
      if (counter.current) counter.current.textContent = `+${Math.floor(gained)}m`

      if (t >= duration) {
        if (counter.current) counter.current.textContent = `+${points}m`
        setPassed(tiersPassed(points))
        setDone(true)
        onRevealed()
        sfx.reveal(band.key)
        return
      }
      // Rising blips every couple of metres, a chime for each band passed.
      if (Math.floor(gained / 2) > lastTick) {
        lastTick = Math.floor(gained / 2)
        sfx.tick(gained)
      }
      const tiers = tiersPassed(gained)
      if (tiers > lastTiers) {
        lastTiers = tiers
        setPassed(tiers)
        sfx.tier(tiers - 1)
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [start, points, duration, band.key, done, onRevealed])

  useEffect(() => {
    if (alreadyDone) onRevealed()
  }, [alreadyDone, onRevealed])

  // The Next button is there all along (to hold the panel's size); focus it once it shows.
  useEffect(() => {
    if (done) next.current?.focus()
  }, [done])

  const skip = () => {
    // Ignore the Enter that submitted the answer if it's still held down.
    if (performance.now() - mountedAt.current > 250) onSkip()
  }

  const timedOut = result.timed_out
  const detail = timedOut
    ? 'The clock beat you.'
    : `One of ${result.valid_answer_count} valid answers.`

  return (
    <section className={`screen feedback band-${band.key} ${done ? 'revealed' : 'running'}`}>
      <p className="runner-name">{timedOut ? 'Time up' : player?.name}</p>
      <p className="reveal-metres">
        <span ref={counter}>{done ? `+${points}m` : '+0m'}</span>
      </p>
      {/* The ladder and the verdict share one grid cell: the bands light up as he runs,
          the final one flashes, then the verdict takes the ladder's place. Skip and Next
          share the cell below. So the panel is one size from first frame to last. */}
      <div className="reveal-body">
        <ol className="ladder" aria-hidden>
          {TIERS.map((tier, i) => (
            <li
              key={tier.key}
              className={[
                'tier',
                `tier-${tier.key}`,
                i < passed ? 'lit' : '',
                done && i === passed - 1 ? 'final' : '',
              ].join(' ')}
            >
              <span>{tier.label}</span>
              <span>{tier.at}m</span>
            </li>
          ))}
        </ol>
        <div className="verdict" role="status" aria-hidden={!done}>
          {done && (
            <>
              <p className="band-emoji" aria-hidden>
                {bandEmoji(band.key)}
              </p>
              <h2 className="band-label">{band.label}!</h2>
              <p>{detail}</p>
            </>
          )}
        </div>
      </div>
      <div className="reveal-foot">
        <button type="button" className="skip" onClick={skip} autoFocus inert={done}>
          Skip ▸▸
        </button>
        <button
          ref={next}
          type="button"
          className="primary next"
          inert={!done}
          onClick={() => {
            if (isLast) sfx.fullTime()
            else sfx.next()
            onNext()
          }}
        >
          {isLast ? 'Full time: see results' : 'Next tackle'}
        </button>
      </div>
    </section>
  )
}
