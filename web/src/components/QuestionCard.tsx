import { useState } from 'react'
import { api, ApiError, type GuessResult, type Player, type Question } from '../api'
import { scoreEmoji } from '../share'
import { PlayerSearch } from './PlayerSearch'

type Props = {
  question: Question
  result: GuessResult | undefined
  sessionId: string
  onResult: (result: GuessResult) => void
}

export function QuestionCard({ question, result, sessionId, onResult }: Props) {
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function guess(player: Player) {
    setSubmitting(true)
    setError(null)
    try {
      onResult(await api.submitGuess(question.id, player.id, sessionId))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong, try again')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className={`card ${result ? (result.correct ? 'correct' : 'wrong') : ''}`}>
      <h2>
        <span className="num">{question.position}</span> {question.prompt}
      </h2>
      {result ? (
        <p className="result">
          {scoreEmoji(result.score)} <strong>{result.player.name}</strong>{' '}
          {result.correct
            ? `· rarity ${result.score}/100 (one of ${result.valid_answer_count} valid answers)`
            : "· doesn't fit · 0"}
        </p>
      ) : (
        <PlayerSearch disabled={submitting} onPick={guess} />
      )}
      {error && <p className="error">{error}</p>}
    </section>
  )
}
