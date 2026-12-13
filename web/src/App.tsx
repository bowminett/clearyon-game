import { useEffect, useState } from 'react'
import { api, ApiError, type GuessResult, type Puzzle } from './api'
import { QuestionCard } from './components/QuestionCard'
import { buildShareText, totalScore } from './share'
import { getSessionId, loadResults, saveResults, type Results } from './storage'

export default function App() {
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [results, setResults] = useState<Results>({})
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const sessionId = getSessionId()

  useEffect(() => {
    api
      .todaysPuzzle()
      .then((p) => {
        setPuzzle(p)
        setResults(loadResults(p.date))
      })
      .catch((err: unknown) =>
        setError(err instanceof ApiError && err.status === 404 ? 'No puzzle today yet.' : 'Could not load the puzzle.'),
      )
  }, [])

  if (error) return <main className="status">{error}</main>
  if (!puzzle) return <main className="status">Loading…</main>

  const done = puzzle.questions.every((q) => results[q.id])

  function record(questionId: number, result: GuessResult) {
    const next = { ...results, [questionId]: result }
    setResults(next)
    saveResults(puzzle!.date, next)
  }

  async function share() {
    await navigator.clipboard.writeText(buildShareText(puzzle!.date, puzzle!.questions, results))
    setCopied(true)
  }

  return (
    <main>
      <header>
        <h1>Clearyon</h1>
        <p>Name a player for each question. The more obscure your answer, the higher it scores.</p>
        <p className="date">{puzzle.date}</p>
      </header>
      {puzzle.questions.map((q) => (
        <QuestionCard
          key={q.id}
          question={q}
          result={results[q.id]}
          sessionId={sessionId}
          onResult={(r) => record(q.id, r)}
        />
      ))}
      <footer>
        <p className="total">
          Rarity score <strong>{totalScore(results)}</strong> / {puzzle.questions.length * 100}
        </p>
        {done && (
          <button type="button" className="share" onClick={share}>
            {copied ? 'Copied!' : 'Share result'}
          </button>
        )}
      </footer>
    </main>
  )
}
