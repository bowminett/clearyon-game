import { describe, expect, it } from 'vitest'
import type { BandKey, GuessResult } from './api'
import { buildShareText, totalPoints } from './share'

const result = (key: BandKey, points: number): GuessResult => ({
  correct: points > 0,
  timed_out: key === 'time_up',
  rarity: 0,
  band: { key, label: key, points },
  player: key === 'time_up' ? null : { id: 1, name: 'Secret Name' },
  valid_answer_count: 10,
})

describe('buildShareText', () => {
  const questions = [1, 2, 3].map((id) => ({ id, position: id, prompt: `Q${id}` }))
  const results = { 1: result('match_winner', 100), 2: result('time_up', 0) }

  it('summarises bands without revealing answers, then links the site', () => {
    const text = buildShareText('2026-12-13', questions, results)
    expect(text).toBe('Clearyon 13/12 100m\n🏆⬛⬜\nplayclearyon.com')
    expect(text).not.toContain('Secret Name')
  })

  it('totals points across answers', () => {
    expect(totalPoints({ ...results, 3: result('line_break', 60) })).toBe(160)
  })
})
