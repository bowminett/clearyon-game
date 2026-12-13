import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type GuessResult, type Puzzle } from './api'
import { AnswerFeedback } from './components/AnswerFeedback'
import { Pitch } from './components/Pitch'
import { QuestionScreen } from './components/QuestionScreen'
import { ReviewScreen } from './components/ReviewScreen'
import { formatDate } from './dates'
import { totalPoints } from './share'
import { getSessionId, loadResults, saveResults, type Results } from './storage'
import { QUESTION_SECONDS } from './timer'

export default function App() {
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [results, setResults] = useState<Results>({})
  const [error, setError] = useState<string | null>(null)
  const [started, setStarted] = useState(false)
  // The question just answered, whose result is on screen until "Next" is pressed.
  const [feedbackFor, setFeedbackFor] = useState<number | null>(null)
  const [sessionId] = useState(getSessionId)

  useEffect(() => {
    api.todaysPuzzle().then(
      (p) => {
        setPuzzle(p)
        setResults(loadResults(p.date))
      },
      (err: unknown) =>
        setError(
          err instanceof ApiError && err.status === 404
            ? 'No puzzle today yet.'
            : 'Could not load the puzzle.',
        ),
    )
  }, [])

  const record = useCallback(
    (questionId: number, result: GuessResult) => {
      if (!puzzle) return
      setResults((prev) => {
        const next = { ...prev, [questionId]: result }
        saveResults(puzzle.date, next)
        return next
      })
      setFeedbackFor(questionId)
    },
    [puzzle],
  )

  if (error) return <main className="status">{error}</main>
  if (!puzzle) return <main className="status">Loading…</main>

  const answered = puzzle.questions.filter((q) => results[q.id]).length
  const current = puzzle.questions.find((q) => !results[q.id])
  const feedback = feedbackFor !== null ? results[feedbackFor] : undefined

  let screen
  if (feedback) {
    screen = (
      <AnswerFeedback
        result={feedback}
        isLast={!current}
        onNext={() => setFeedbackFor(null)}
      />
    )
  } else if (!current) {
    screen = <ReviewScreen puzzle={puzzle} results={results} sessionId={sessionId} />
  } else if (!started && answered === 0) {
    screen = (
      <section className="screen intro">
        <h2>Today's set</h2>
        <p>
          {puzzle.questions.length} questions, {QUESTION_SECONDS} seconds each. Name a player who
          fits. The rarer your answer, the further you run:
        </p>
        <ul className="bands">
          <li>🟧 Hit-up · 10</li>
          <li>🟨 Tackle break · 30</li>
          <li>🟩 Line break · 60</li>
          <li>🏉 Try time · 85</li>
          <li>🏆 Match winner · 100 (the single rarest answer)</li>
        </ul>
        <button type="button" className="primary" onClick={() => setStarted(true)} autoFocus>
          Kick off
        </button>
      </section>
    )
  } else {
    screen = (
      <QuestionScreen
        key={current.id}
        question={current}
        total={puzzle.questions.length}
        sessionId={sessionId}
        onAnswered={(r) => record(current.id, r)}
      />
    )
  }

  return (
    <main>
      <header>
        <h1>Clearyon</h1>
        <p className="scoreline">
          <span>{formatDate(puzzle.date)}</span>
          <span>
            {totalPoints(results)} pts · {answered}/{puzzle.questions.length}
          </span>
        </p>
      </header>
      <Pitch
        metres={totalPoints(results)}
        event={feedback && feedbackFor !== null ? { id: feedbackFor, band: feedback.band.key } : null}
      />
      {screen}
    </main>
  )
}
