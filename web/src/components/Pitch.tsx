import { useEffect, useRef, useState } from 'react'
import type { BandKey } from '../api'
import { drawFrame, PITCH_HEIGHT, PX_PER_METRE, type Particle } from '../pitch/draw'
import { stepTowards, triesScored, TRY_EVERY } from '../pitch/motion'
import { elapsed, gainedAt, revealDuration, runProgress, WIND_UP } from '../pitch/reveal'

/** The latest answer, so the pitch plays its reveal exactly once. */
export type PitchEvent = { id: number; band: BandKey; points: number; start: number }

type Props = { metres: number; event: PitchEvent | null }

/** Small gains end with a defender bringing him down. */
const TACKLED: readonly BandKey[] = ['hit_up', 'tackle_break']
/** Metres between the runner and a defender who's touching him. */
const CONTACT = 44 / PX_PER_METRE
const CONFETTI = ['#ffcd75', '#f28c28', '#f4f4f4', '#41a6f6', '#b13e53', '#38b764']
const GOLD = ['#ffcd75', '#ffcd75', '#f4f4f4', '#f28c28']

type MovingParticle = Particle & { vx: number; vy: number; life: number; gravity: number }

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
const rand = (lo: number, hi: number) => lo + Math.random() * (hi - lo)

function burst(
  at: number,
  height: number,
  count: number,
  colours: readonly string[],
  { spread = 6, up = [80, 260], gravity = 420, life = 1.2, size = [3, 5] } = {},
): MovingParticle[] {
  return Array.from({ length: count }, () => ({
    metres: at + rand(-1, 1),
    height: height + rand(-6, 6),
    vx: rand(-spread, spread),
    vy: rand(up[0], up[1]),
    gravity,
    life: rand(life * 0.6, life),
    colour: colours[Math.floor(Math.random() * colours.length)],
    size: Math.round(rand(size[0], size[1])),
  }))
}

/**
 * Side-on pitch where the runner carries the ball forward by the metres earned.
 * The animation state lives in a ref and a requestAnimationFrame loop, not React
 * state: re-rendering React 60 times a second would be wasteful.
 */
export function Pitch({ metres, event }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const counter = useRef<HTMLSpanElement>(null)
  const sim = useRef({
    metres, // start where the player already is: nothing replays on page load
    target: metres,
    base: metres,
    reveal: null as PitchEvent | null,
    finished: true,
    seenEvent: event?.id ?? null,
    runClock: 0,
    hopUntil: 0,
    hopHeight: 10,
    fumbleUntil: 0,
    looseBall: null as { from: number; t: number } | null,
    defender: null as { metres: number; moving: boolean } | null,
    particles: [] as MovingParticle[],
    shakeUntil: 0,
    shakeAmp: 0,
    flashAt: 0,
    flashPeak: 0,
  })
  const [tryBanner, setTryBanner] = useState(false)

  // A new answer: line up the reveal. The same answer again means it was skipped.
  useEffect(() => {
    const s = sim.current
    s.target = metres
    if (!event) return
    if (event.id === s.seenEvent) {
      if (s.reveal) s.reveal.start = event.start
      return
    }
    s.seenEvent = event.id
    s.reveal = { ...event }
    s.base = metres - event.points
    s.metres = s.base
    s.finished = false
    s.defender = null
    if (event.band === 'time_up') {
      // Out of time: he spills the ball.
      s.fumbleUntil = performance.now() + 2200
      s.looseBall = { from: s.metres, t: 0 }
    }
    if (prefersReducedMotion()) {
      s.metres = metres
      s.finished = true
    }
  }, [metres, event])

  useEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx) return
    let width = 0
    let raf = 0
    let last = performance.now()
    let bannerTimer: ReturnType<typeof setTimeout> | undefined

    const resize = () => {
      const dpr = window.devicePixelRatio || 1
      width = el.clientWidth
      el.width = Math.round(width * dpr)
      el.height = Math.round(PITCH_HEIGHT * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.imageSmoothingEnabled = false
    }
    const observer = new ResizeObserver(resize)
    observer.observe(el)
    resize()

    const shake = (now: number, amp: number, ms: number) => {
      const s = sim.current
      s.shakeAmp = amp
      s.shakeUntil = now + ms
    }

    /** The moment he stops: the payoff for each band. */
    const finish = (band: BandKey, now: number) => {
      const s = sim.current
      const stop = s.metres
      switch (band) {
        case 'hit_up':
        case 'tackle_break':
          s.defender = { metres: stop + CONTACT, moving: false }
          s.particles.push(
            ...burst(stop + CONTACT - 1, 44, band === 'hit_up' ? 12 : 18, ['#f4f4f4', '#ffcd75'], {
              up: [60, 200],
              life: 0.6,
            }),
          )
          shake(now, band === 'hit_up' ? 5 : 4, 280)
          break
        case 'line_break':
          s.particles.push(
            ...burst(stop + 1, 2, 18, ['#38b764', '#2f9e55', '#f4f4f4'], {
              spread: 4,
              up: [40, 150],
              life: 0.7,
              size: [2, 4],
            }),
          )
          shake(now, 2, 200)
          break
        case 'try_time':
          s.flashAt = now
          s.flashPeak = 0.55
          s.hopUntil = now + 900
          s.hopHeight = 10
          s.particles.push(...burst(stop + 4, 70, 45, CONFETTI, { spread: 14, gravity: 260, life: 1.8 }))
          shake(now, 3, 250)
          break
        case 'match_winner':
          s.flashAt = now
          s.flashPeak = 0.9
          s.hopUntil = now + 1500
          s.hopHeight = 16
          s.particles.push(
            ...burst(stop + 4, 80, 90, GOLD, { spread: 20, up: [120, 340], gravity: 240, life: 2.4 }),
            ...burst(stop + 4, 80, 30, CONFETTI, { spread: 16, gravity: 260, life: 2 }),
          )
          shake(now, 6, 450)
          break
        case 'time_up':
          break
      }
    }

    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000) // clamp after a background tab
      last = now
      const s = sim.current
      const before = s.metres
      let crouch = false

      if (s.reveal && !s.finished) {
        const { start, points, band } = s.reveal
        const t = elapsed(start, now)
        s.metres = s.base + gainedAt(t, points)
        crouch = points > 0 && t < WIND_UP
        if (TACKLED.includes(band)) {
          // The defender closes in over the second half of the run, arriving as he stops.
          const p = runProgress(t, points)
          s.defender =
            p > 0.5 ? { metres: s.base + points + CONTACT + ((1 - p) / 0.5) * 24, moving: true } : null
        }
        if (t >= revealDuration(points)) {
          s.finished = true
          s.metres = s.base + points
          finish(band, now)
        }
      } else {
        s.metres = stepTowards(s.metres, s.target, dt)
      }

      const moving = s.metres !== before
      const speed = dt > 0 ? Math.abs(s.metres - before) / dt : 0
      s.runClock = moving ? s.runClock + dt : 0

      if (triesScored(before, s.metres) > 0) {
        setTryBanner(true)
        clearTimeout(bannerTimer)
        bannerTimer = setTimeout(() => setTryBanner(false), 1600)
      }

      s.particles = s.particles.filter((p) => {
        p.life -= dt
        p.metres += p.vx * dt
        p.vy -= p.gravity * dt
        p.height += p.vy * dt
        return p.life > 0 && p.height > -4
      })

      let ball = null
      if (s.looseBall) {
        // Time up: the ball pops forward out of his hands and bounces.
        s.looseBall.t += dt
        const t = Math.min(1, s.looseBall.t / 0.9)
        ball = {
          metres: s.looseBall.from + 7 * t,
          height: Math.abs(Math.sin(t * Math.PI * 2)) * 24 * (1 - t),
        }
        if (now > s.fumbleUntil) s.looseBall = null
      }

      const hopLeft = s.hopUntil - now
      drawFrame(ctx, {
        width,
        runnerMetres: s.metres,
        pose: moving ? 'run' : now < s.fumbleUntil ? 'fumble' : 'stand',
        // Legs turn over faster the quicker he's going.
        runPhase: Math.floor(s.runClock / Math.max(0.06, 0.13 - speed / 600)),
        hop: hopLeft > 0 ? Math.abs(Math.sin((hopLeft / 300) * Math.PI)) * s.hopHeight : 0,
        ball,
        crouch,
        speed,
        time: now / 1000,
        defender: s.defender,
        particles: s.particles,
        shake: now < s.shakeUntil ? s.shakeAmp * ((s.shakeUntil - now) / 300) : 0,
        flash: Math.max(0, s.flashPeak * (1 - (now - s.flashAt) / 380)),
      })
      if (counter.current) counter.current.textContent = `${Math.round(s.metres)}m`
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    // The line numbers use the pixel font; make sure it has loaded.
    void document.fonts.load('8px "Press Start 2P"')

    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(bannerTimer)
      observer.disconnect()
    }
  }, [])

  const tries = Math.floor(metres / TRY_EVERY)
  return (
    <div className="pitch">
      <canvas ref={canvas} style={{ height: PITCH_HEIGHT }} aria-hidden />
      <span className="pitch-metres" ref={counter} aria-label="Metres gained">
        {metres}m
      </span>
      {tryBanner && <span className="pitch-banner">TRY!</span>}
      <span className="sr-only" aria-live="polite">
        {tries === 0 ? '' : `${tries} ${tries === 1 ? 'try' : 'tries'}`}
      </span>
    </div>
  )
}
