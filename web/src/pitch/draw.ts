// Draws one frame of the pitch. Everything is in CSS pixels; Pitch.tsx handles
// high-DPI scaling. Side-on view: crowd at the top, grass below, runner in front.

import { lineLabel, linesBetween, metresToX, TRY_EVERY } from './motion'
import {
  BALL,
  DEFENDER_KIT,
  drawSprite,
  RUN_A,
  RUN_B,
  STAND,
  withoutBall,
  type Sprite,
} from './sprites'

export const PITCH_HEIGHT = 160
const SCALE = 4 // CSS px per art pixel
export const PX_PER_METRE = 6
const STANDS_BOTTOM = 50
const GRASS_TOP = 56
const FEET_Y = 136
const CROWD = ['#f28c28', '#29366f', '#f4f4f4', '#b13e53', '#ffcd75', '#41a6f6', '#5d275d']

export type Pose = 'run' | 'stand' | 'fumble'

export type Frame = {
  width: number
  runnerMetres: number
  pose: Pose
  runPhase: number // flips between the two run frames
  hop: number // px above the ground (celebrations)
  ball: { metres: number; height: number } | null // a loose ball (dropped when time runs out)
  crouch: boolean // set and ready, before he goes
  speed: number // metres per second, for speed lines
  time: number // seconds, animates the speed lines
  defender: { metres: number; moving: boolean } | null
  particles: readonly Particle[]
  shake: number // px of camera shake
  flash: number // 0..1 white flash over everything
}

/** A pixel of dust, confetti or impact spark. `height` is px above the ground. */
export type Particle = { metres: number; height: number; colour: string; size: number }

// Stable pseudo-random colour per crowd seat, so the crowd doesn't flicker as it scrolls.
function seatColour(i: number, row: number): string | null {
  const h = Math.sin(i * 12.9898 + row * 78.233) * 43758.5453
  const r = h - Math.floor(h)
  return r < 0.15 ? null : CROWD[Math.floor(r * CROWD.length)]
}

export function drawFrame(ctx: CanvasRenderingContext2D, f: Frame) {
  const { width } = f
  // Clear first: a shaking camera would otherwise leave the last frame at the edges.
  ctx.fillStyle = '#1a1c2c'
  ctx.fillRect(0, 0, width, PITCH_HEIGHT)
  ctx.save()
  if (f.shake > 0) {
    ctx.translate((Math.random() * 2 - 1) * f.shake, (Math.random() * 2 - 1) * f.shake * 0.6)
  }
  const runnerX = Math.round(width * 0.3)
  const toX = (m: number) => metresToX(m, f.runnerMetres, runnerX, PX_PER_METRE)
  const visibleFrom = f.runnerMetres - runnerX / PX_PER_METRE - 5
  const visibleTo = f.runnerMetres + (width - runnerX) / PX_PER_METRE + 5

  // Stands with a crowd that scrolls slower than the grass (parallax).
  ctx.fillStyle = '#1a1c2c'
  ctx.fillRect(0, 0, width, GRASS_TOP)
  const seat = 6
  const crowdOffset = (f.runnerMetres * PX_PER_METRE * 0.4) % seat
  const firstSeat = Math.floor((f.runnerMetres * PX_PER_METRE * 0.4) / seat)
  for (let row = 0; row < 6; row++) {
    for (let col = -1; col <= width / seat + 1; col++) {
      const colour = seatColour(firstSeat + col, row)
      if (!colour) continue
      ctx.fillStyle = colour
      ctx.fillRect(col * seat - crowdOffset, 6 + row * seat + (row % 2), 3, 3)
    }
  }
  ctx.fillStyle = '#29366f' // advertising hoarding
  ctx.fillRect(0, STANDS_BOTTOM, width, GRASS_TOP - STANDS_BOTTOM)

  // Mowed grass stripes every 5 m.
  for (const m of linesBetween(visibleFrom - 5, visibleTo, 5)) {
    ctx.fillStyle = (m / 5) % 2 === 0 ? '#38b764' : '#2f9e55'
    ctx.fillRect(Math.floor(toX(m)), GRASS_TOP, 5 * PX_PER_METRE + 1, PITCH_HEIGHT - GRASS_TOP)
  }

  // Lines every 10 m, numbers on the grass, goal posts on try lines.
  ctx.font = '8px "Press Start 2P", monospace'
  ctx.textAlign = 'center'
  for (const m of linesBetween(visibleFrom, visibleTo, 10)) {
    const x = Math.round(toX(m))
    const tryLine = m % TRY_EVERY === 0
    ctx.fillStyle = '#f4f4f4'
    ctx.fillRect(x - 1, GRASS_TOP, tryLine ? 4 : 2, PITCH_HEIGHT - GRASS_TOP)
    ctx.fillText(lineLabel(m), x, PITCH_HEIGHT - 6)
    if (tryLine && m > 0) drawPosts(ctx, x)
  }

  // Loose ball (behind the runner so he can't hide it).
  if (f.ball) {
    const bx = toX(f.ball.metres)
    drawSprite(ctx, BALL, bx, FEET_Y - BALL.length * SCALE - f.ball.height, SCALE)
  }

  // Speed lines streaming behind him when he's flying.
  if (f.speed > 8) {
    ctx.fillStyle = `rgba(244,244,244,${Math.min(0.7, f.speed / 60)})`
    const count = Math.min(7, Math.floor(f.speed / 5))
    for (let i = 0; i < count; i++) {
      const y = GRASS_TOP + 14 + ((i * 37) % 64)
      const len = 10 + f.speed * 1.5
      const x = runnerX - 8 - ((f.time * 700 + i * 53) % 140)
      ctx.fillRect(Math.round(x - len), y, Math.round(len), 2)
    }
  }

  // The defender coming the other way.
  if (f.defender) {
    const dx = toX(f.defender.metres)
    const frame = f.defender.moving ? (f.runPhase % 2 === 0 ? RUN_B : RUN_A) : STAND
    ctx.fillStyle = 'rgba(0,0,0,0.25)'
    ctx.fillRect(dx + SCALE, FEET_Y - 1, 10 * SCALE, SCALE)
    drawSprite(ctx, withoutBall(frame), dx, FEET_Y - 16 * SCALE, SCALE, {
      kit: DEFENDER_KIT,
      flip: true,
    })
  }

  // Shadow, then runner.
  ctx.fillStyle = 'rgba(0,0,0,0.25)'
  ctx.fillRect(runnerX + SCALE, FEET_Y - 1, 10 * SCALE, SCALE)
  const crouch = f.crouch ? SCALE : 0
  drawSprite(ctx, spriteFor(f), runnerX, FEET_Y - 16 * SCALE - f.hop + crouch, SCALE)

  // Dust, sparks and confetti in front of everything.
  for (const p of f.particles) {
    ctx.fillStyle = p.colour
    ctx.fillRect(Math.round(toX(p.metres)), Math.round(FEET_Y - p.height), p.size, p.size)
  }
  ctx.restore()

  if (f.flash > 0) {
    ctx.fillStyle = `rgba(255,255,255,${f.flash})`
    ctx.fillRect(0, 0, width, PITCH_HEIGHT)
  }
}

function spriteFor(f: Frame): Sprite {
  if (f.pose === 'fumble') return withoutBall(STAND)
  if (f.pose === 'stand') return STAND
  return f.runPhase % 2 === 0 ? RUN_A : RUN_B
}

function drawPosts(ctx: CanvasRenderingContext2D, x: number) {
  ctx.fillStyle = '#f4f4f4'
  ctx.fillRect(x, 4, 3, FEET_Y - 4) // near upright
  ctx.fillRect(x + 14, 0, 3, FEET_Y - 10) // far upright (perspective)
  ctx.fillRect(x, FEET_Y - 54, 17, 3) // crossbar
  ctx.fillStyle = '#b13e53' // post padding
  ctx.fillRect(x - 1, FEET_Y - 22, 5, 22)
}
