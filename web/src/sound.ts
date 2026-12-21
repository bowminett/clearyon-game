// Tiny 8-bit sound effects made with the Web Audio API: square and triangle
// waves, no audio files. Browsers only allow sound after the player has clicked
// or typed something, which they always have by the time an answer is revealed.

import type { BandKey } from './api'

const MUTED_KEY = 'clearyon:muted'

let ctx: AudioContext | null = null

export function isMuted(): boolean {
  return localStorage.getItem(MUTED_KEY) === '1'
}

export function setMuted(muted: boolean) {
  localStorage.setItem(MUTED_KEY, muted ? '1' : '0')
}

function audio(): AudioContext | null {
  if (isMuted() || typeof AudioContext === 'undefined') return null
  ctx ??= new AudioContext()
  if (ctx.state === 'suspended') void ctx.resume()
  return ctx
}

/** One note. `at` is seconds from now. */
function note(
  freq: number,
  duration: number,
  { at = 0, type = 'square', volume = 0.06, slideTo }: {
    at?: number
    type?: OscillatorType
    volume?: number
    slideTo?: number
  } = {},
) {
  const a = audio()
  if (!a) return
  const start = a.currentTime + at
  const osc = a.createOscillator()
  const gain = a.createGain()
  osc.type = type
  osc.frequency.setValueAtTime(freq, start)
  if (slideTo) osc.frequency.exponentialRampToValueAtTime(slideTo, start + duration)
  gain.gain.setValueAtTime(volume, start)
  gain.gain.exponentialRampToValueAtTime(0.0001, start + duration)
  osc.connect(gain).connect(a.destination)
  osc.start(start)
  osc.stop(start + duration + 0.02)
}

/** Short burst of noise: tackles and thuds. */
function thud(volume = 0.25, duration = 0.18) {
  noise({ volume, duration, filter: 'lowpass', from: 700 })
}

/** Fading white noise through a filter; `to` sweeps the filter for a swish. */
function noise({
  volume,
  duration,
  filter: type,
  from,
  to,
}: {
  volume: number
  duration: number
  filter: BiquadFilterType
  from: number
  to?: number
}) {
  const a = audio()
  if (!a) return
  const buffer = a.createBuffer(1, Math.floor(a.sampleRate * duration), a.sampleRate)
  const data = buffer.getChannelData(0)
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 3
  const src = a.createBufferSource()
  const filter = a.createBiquadFilter()
  const gain = a.createGain()
  src.buffer = buffer
  filter.type = type
  filter.frequency.setValueAtTime(from, a.currentTime)
  if (to) filter.frequency.exponentialRampToValueAtTime(to, a.currentTime + duration)
  gain.gain.value = volume
  src.connect(filter).connect(gain).connect(a.destination)
  src.start()
}

// Notes (Hz) of a C major scale across two octaves.
const C4 = 262, E4 = 330, G4 = 392, A4 = 440, C5 = 523, E5 = 659, G5 = 784, C6 = 1047

export const sfx = {
  /** Drumroll-ish rumble during the wind-up. */
  windUp() {
    for (let i = 0; i < 6; i++) note(110 + i * 8, 0.06, { at: i * 0.07, volume: 0.04 })
  },
  /** Every couple of metres: pitch rises the further he gets. */
  tick(metres: number) {
    note(220 + metres * 7, 0.035, { volume: 0.025 })
  },
  /** Passing a band: a quick rising arpeggio, higher for each band. */
  tier(index: number) {
    const base = [C4, E4, G4, A4, C5][index] ?? C5
    note(base, 0.08, { volume: 0.07 })
    note(base * 1.25, 0.08, { at: 0.07, volume: 0.07 })
    note(base * 1.5, 0.14, { at: 0.14, volume: 0.07 })
  },
  /** The final result. */
  reveal(band: BandKey) {
    switch (band) {
      case 'match_winner':
        ;[C5, E5, G5, C6].forEach((f, i) => note(f, 0.16, { at: i * 0.11, volume: 0.08 }))
        note(C6, 0.6, { at: 0.48, volume: 0.08 })
        note(G4, 0.6, { at: 0.48, type: 'triangle', volume: 0.12 })
        break
      case 'try_time':
        ;[G4, C5, E5].forEach((f, i) => note(f, 0.14, { at: i * 0.1, volume: 0.08 }))
        note(G5, 0.45, { at: 0.3, volume: 0.08 })
        break
      case 'line_break':
        note(E5, 0.1, { volume: 0.07 })
        note(G5, 0.3, { at: 0.1, volume: 0.07 })
        break
      case 'tackle_break':
      case 'hit_up':
        thud()
        note(band === 'hit_up' ? C4 : G4, 0.2, { at: 0.05, volume: 0.05 })
        break
      case 'time_up':
        note(330, 0.5, { slideTo: 110, volume: 0.06 })
        break
    }
  },
  /** Moving on to the next question: a quick swish and a rising blip. */
  next() {
    noise({ volume: 0.12, duration: 0.22, filter: 'bandpass', from: 600, to: 3000 })
    note(392, 0.06, { volume: 0.04 })
    note(784, 0.09, { at: 0.06, volume: 0.04 })
  },
  /** Full time: two short blasts and a long one on the ref's whistle. */
  fullTime() {
    ;[0, 0.22, 0.44].forEach((at, i) =>
      note(2100, i === 2 ? 0.55 : 0.14, { at, type: 'triangle', volume: 0.05, slideTo: 2000 }),
    )
  },
  /** Not part of the run: a wrong answer. */
  invalid() {
    note(160, 0.15, { volume: 0.06 })
    note(120, 0.2, { at: 0.12, volume: 0.06 })
  },
}
