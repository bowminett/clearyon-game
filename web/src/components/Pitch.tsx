import { useEffect, useRef, useState } from 'react'
import type { BandKey } from '../api'
import { drawFrame, PITCH_HEIGHT } from '../pitch/draw'
import { stepTowards, triesScored, TRY_EVERY } from '../pitch/motion'

/** The latest answer, so the pitch reacts to it exactly once. */
export type PitchEvent = { id: number; band: BandKey }

type Props = { metres: number; event: PitchEvent | null }

const CELEBRATE: readonly BandKey[] = ['try_time', 'match_winner']
const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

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
    band: null as BandKey | null,
    celebrated: true,
    runClock: 0,
    hopUntil: 0,
    fumbleUntil: 0,
    looseBall: null as { from: number; t: number } | null,
    seenEvent: event?.id ?? null,
  })
  const [tryBanner, setTryBanner] = useState(false)

  // A new answer: set where to run to and how to react.
  useEffect(() => {
    const s = sim.current
    s.target = metres
    if (!event || event.id === s.seenEvent) return
    s.seenEvent = event.id
    s.band = event.band
    s.celebrated = false
    if (event.band === 'time_up') {
      // Out of time: he spills the ball.
      s.fumbleUntil = performance.now() + 2200
      s.looseBall = { from: s.metres, t: 0 }
    }
    if (prefersReducedMotion()) s.metres = metres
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

    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000) // clamp after a background tab
      last = now
      const s = sim.current

      const before = s.metres
      s.metres = stepTowards(s.metres, s.target, dt)
      const moving = s.metres !== before
      s.runClock = moving ? s.runClock + dt : 0

      if (triesScored(before, s.metres) > 0) {
        setTryBanner(true)
        clearTimeout(bannerTimer)
        bannerTimer = setTimeout(() => setTryBanner(false), 1600)
      }
      // Big answers get a little celebration hop once the run finishes.
      if (!moving && !s.celebrated) {
        s.celebrated = true
        if (s.band && CELEBRATE.includes(s.band)) s.hopUntil = now + 900
      }

      let ball = null
      if (s.looseBall) {
        // Knock-on: the ball pops forward out of his hands and bounces.
        s.looseBall.t += dt
        const t = Math.min(1, s.looseBall.t / 0.9)
        ball = {
          metres: s.looseBall.from + 7 * t,
          height: Math.abs(Math.sin(t * Math.PI * 2)) * 24 * (1 - t),
        }
        if (now > s.fumbleUntil) s.looseBall = null
      }

      drawFrame(ctx, {
        width,
        runnerMetres: s.metres,
        pose: moving ? 'run' : now < s.fumbleUntil ? 'fumble' : 'stand',
        runPhase: Math.floor(s.runClock / 0.11),
        hop: now < s.hopUntil ? Math.abs(Math.sin(((s.hopUntil - now) / 300) * Math.PI)) * 10 : 0,
        ball,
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

  return (
    <div className="pitch">
      <canvas ref={canvas} style={{ height: PITCH_HEIGHT }} aria-hidden />
      <span className="pitch-metres" ref={counter} aria-label="Metres gained">
        {metres}m
      </span>
      {tryBanner && <span className="pitch-banner">TRY!</span>}
      <span className="sr-only" aria-live="polite">
        {Math.floor(metres / TRY_EVERY) > 0 ? `${Math.floor(metres / TRY_EVERY)} tries` : ''}
      </span>
    </div>
  )
}
