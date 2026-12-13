// 8-bit sprites drawn as text: one character per pixel, looked up in PALETTE.
// Edit the art right here; `.` is transparent. Every row of a sprite must be the same width.

export const PALETTE: Record<string, string> = {
  k: '#1a1c2c', // outline / eye
  h: '#3b2a20', // hair
  s: '#c68a5a', // skin
  j: '#f28c28', // jersey (made-up Clearyon kit, not a real club)
  v: '#29366f', // jersey V
  n: '#29366f', // shorts
  o: '#f28c28', // socks
  l: '#111111', // boots
  b: '#8b4a1c', // ball
  B: '#f4f4f4', // ball stitching
}

export type Sprite = readonly string[]

const HEAD = [
  '....hhhh....',
  '...hhhhhh...',
  '...hsssss...',
  '...ssskss...',
  '....ssss....',
  '...vjjjv....',
  '..jjvvjjbb..',
  '..jjjjjbBbb.',
  '..sjjjjjbb..',
  '...jjjjj....',
]

export const RUN_A: Sprite = [
  ...HEAD,
  '...nnnnn....',
  '..nnn.nnn...',
  '..ss...ss...',
  '.oo.....oo..',
  '.oo......oo.',
  'll.......lll',
]

export const RUN_B: Sprite = [
  ...HEAD,
  '...nnnnn....',
  '...nnnnn....',
  '....ss.s....',
  '....oo.oo...',
  '....oo.oo...',
  '...lll.lll..',
]

export const STAND: Sprite = [
  ...HEAD,
  '...nnnnn....',
  '...nn.nn....',
  '...ss.ss....',
  '...oo.oo....',
  '...oo.oo....',
  '..lll.lll...',
]

/** Same sprite with the ball removed (after dropping it). */
export function withoutBall(sprite: Sprite): Sprite {
  return sprite.map((row) => row.replace(/[bB]/g, '.'))
}

export const BALL: Sprite = ['.bbb.', 'bbBbb', '.bbb.']

/** The opposition: same art, different kit (made up, not a real club). */
export const DEFENDER_KIT: Record<string, string> = {
  h: '#1a1c2c',
  s: '#8f563b',
  j: '#b13e53',
  v: '#f4f4f4',
  n: '#1a1c2c',
  o: '#b13e53',
}

type DrawOptions = {
  /** Colours to swap in over PALETTE (a different kit). */
  kit?: Record<string, string>
  /** Mirror left-right, to face the other way. */
  flip?: boolean
}

/** Draw a sprite with its top-left at (x, y); each art pixel becomes `scale` CSS px. */
export function drawSprite(
  ctx: CanvasRenderingContext2D,
  sprite: Sprite,
  x: number,
  y: number,
  scale: number,
  { kit, flip = false }: DrawOptions = {},
) {
  sprite.forEach((row, ry) => {
    for (let rx = 0; rx < row.length; rx++) {
      const ch = row[flip ? row.length - 1 - rx : rx]
      const colour = kit?.[ch] ?? PALETTE[ch]
      if (!colour) continue
      ctx.fillStyle = colour
      ctx.fillRect(Math.round(x + rx * scale), Math.round(y + ry * scale), scale, scale)
    }
  })
}
