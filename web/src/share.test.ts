import { describe, expect, it } from 'vitest'
import type { GuessResult } from './api'
import { buildShareText, scoreEmoji } from './share'

const result = (score: number): GuessResult => ({
  correct: score > 0,
  score,
  player: { id: 1, name: 'Secret Name', position: null, years: '2025' },
  valid_answer_count: 10,
})

describe('scoreEmoji', () => {
  it('maps scores to bands', () => {
    expect([undefined, 0, 20, 60, 95].map(scoreEmoji)).toEqual(['⬜', '🟥', '🟨', '🟩', '💎'])
  })
})

describe('buildShareText', () => {
  const questions = [1, 2, 3].map((id) => ({ id, position: id, prompt: `Q${id}` }))

  it('summarises scores without revealing answers', () => {
    const text = buildShareText('2026-12-13', questions, { 1: result(95), 2: result(0) })
    expect(text).toBe('Clearyon 2026-12-13\n💎🟥⬜\nRarity 95/300')
    expect(text).not.toContain('Secret Name')
  })
})
