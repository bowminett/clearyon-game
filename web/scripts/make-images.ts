// Draws the site's icons and the picture shown when someone shares a link, from the
// game's own sprites. Only needed when the art or wording changes; the results are
// committed in web/public. From web/:  node scripts/make-images.ts
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { deflateSync } from 'node:zlib'
import { DEFENDER_KIT, PALETTE, RUN_A, RUN_B, withoutBall, type Sprite } from '../src/pitch/sprites.ts'

const out = (name: string) => join(import.meta.dirname, '../public', name)
const font = (path: string) =>
  readFileSync(join(import.meta.dirname, '../node_modules/@fontsource', path)).toString('base64')

const GRASS = '#38b764'
const GRASS_DARK = '#2f9e55'

/** A sprite as SVG squares, one unit per art pixel. */
function rects(sprite: Sprite, x: number, y: number, kit: Record<string, string> = {}): string {
  return sprite
    .flatMap((row, ry) =>
      [...row].map((ch, rx) => {
        const colour = kit[ch] ?? PALETTE[ch]
        return colour
          ? `<rect x="${x + rx}" y="${y + ry}" width="1" height="1" fill="${colour}"/>`
          : ''
      }),
    )
    .join('')
}

// --- Icons: the ball carrier from the shorts up, on a 16x16 patch of grass ------------

const ICON = 16
const PLAYER = RUN_A.slice(0, 12)
const LEFT = 2
const TOP = ICON - PLAYER.length

writeFileSync(
  out('favicon.svg'),
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${ICON} ${ICON}" shape-rendering="crispEdges">` +
    `<rect width="${ICON}" height="${ICON}" fill="${GRASS}"/>${rects(PLAYER, LEFT, TOP)}</svg>\n`,
)

function crc32(bytes: Buffer): number {
  let crc = ~0
  for (const b of bytes) {
    crc ^= b
    for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0)
  }
  return ~crc >>> 0
}

function pngChunk(type: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(type), data])
  const size = Buffer.alloc(4)
  size.writeUInt32BE(data.length)
  const crc = Buffer.alloc(4)
  crc.writeUInt32BE(crc32(body))
  return Buffer.concat([size, body, crc])
}

/** The same icon as a PNG, every art pixel a whole number of screen pixels. */
function iconPng(size: number): Buffer {
  const scale = Math.floor(size / ICON)
  const pad = Math.floor((size - ICON * scale) / 2)
  const pixels = Buffer.alloc(size * (1 + size * 3)) // each line starts with a filter byte
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const ax = Math.min(ICON - 1, Math.max(0, Math.floor((x - pad) / scale)))
      const ay = Math.min(ICON - 1, Math.max(0, Math.floor((y - pad) / scale)))
      const colour = PALETTE[PLAYER[ay - TOP]?.[ax - LEFT]] ?? GRASS
      pixels.writeUIntBE(parseInt(colour.slice(1), 16), y * (1 + size * 3) + 1 + x * 3, 3)
    }
  }
  const header = Buffer.alloc(13)
  header.writeUInt32BE(size, 0)
  header.writeUInt32BE(size, 4)
  header.set([8, 2], 8) // 8 bits a channel, RGB
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', header),
    pngChunk('IDAT', deflateSync(pixels, { level: 9 })),
    pngChunk('IEND', Buffer.alloc(0)),
  ])
}

writeFileSync(out('apple-touch-icon.png'), iconPng(180)) // iPhone home screen
writeFileSync(out('icon-192.png'), iconPng(192)) // Android home screen, older browsers
writeFileSync(out('icon-512.png'), iconPng(512)) // Android splash screen

// --- Share image: 1200x630, the size chat apps and social sites expect ----------------

const stripes = Array.from(
  { length: 10 },
  (_, i) => `<rect x="${i * 10}" y="0" width="10" height="21" fill="${i % 2 ? GRASS_DARK : GRASS}"/>`,
).join('')
const lines = [20, 50, 80]
  .map((x) => `<rect x="${x - 0.25}" y="0" width=".5" height="21" fill="#f4f4f4"/>`)
  .join('')

const page = `<!doctype html><meta charset="utf-8"><style>
@font-face { font-family: Title; src: url(data:font/woff2;base64,${font('press-start-2p/files/press-start-2p-latin-400-normal.woff2')}) }
@font-face { font-family: Body; src: url(data:font/woff2;base64,${font('vt323/files/vt323-latin-400-normal.woff2')}) }
body { margin: 0; width: 1200px; height: 630px; overflow: hidden; background: #1a1c2c; color: #f4f4f4; text-align: center }
h1 { margin: 0; padding-top: 62px; font: 104px/1 Title; letter-spacing: 6px; text-shadow: 9px 9px 0 #f28c28, 18px 18px 0 #0d0e16 }
p { margin: 0; font: 62px/1 Body }
.tag { padding-top: 46px }
.how { padding-top: 14px; font-size: 46px; color: #94b0c2 }
svg { position: absolute; left: 0; bottom: 0; width: 1200px; height: 252px; border-top: 12px solid #29366f }
</style>
<h1>CLEARYON</h1>
<p class="tag">Name the rarest NRL player</p>
<p class="how">6 questions a day · 25 seconds each</p>
<svg viewBox="0 0 100 21" shape-rendering="crispEdges">${stripes}${lines}
${rects(withoutBall(RUN_B), 26, 3, DEFENDER_KIT)}${rects(withoutBall(RUN_A), 8, 3, DEFENDER_KIT)}${rects(RUN_A, 62, 3)}</svg>`

const browser = [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
].find((path) => existsSync(path))
if (!browser) throw new Error('Needs Edge or Chrome installed to draw the share image')

const work = mkdtempSync(join(tmpdir(), 'clearyon-share-'))
try {
  writeFileSync(join(work, 'share.html'), page)
  execFileSync(browser, [
    '--headless',
    '--hide-scrollbars',
    '--force-device-scale-factor=1',
    '--window-size=1200,630',
    `--user-data-dir=${join(work, 'profile')}`,
    `--screenshot=${out('share.png')}`,
    pathToFileURL(join(work, 'share.html')).href,
  ])
} finally {
  rmSync(work, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
}
console.log('Wrote favicon.svg, apple-touch-icon.png, icon-192.png, icon-512.png, share.png')
