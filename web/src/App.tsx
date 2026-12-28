import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type GuessResult, type Puzzle } from './api'
import { AnswerFeedback } from './components/AnswerFeedback'
import { Pitch } from './components/Pitch'
import { QuestionScreen } from './components/QuestionScreen'
import { ReviewScreen } from './components/ReviewScreen'
import { formatDate } from './dates'
import { skippedStart } from './pitch/reveal'
import { totalPoints } from './share'
import { isMuted, setMuted, sfx } from './sound'
import { getSessionId, loadResults, saveResults, type Results } from './storage'
import { questionSeconds } from './timer'

export default function App() {
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [results, setResults] = useState<Results>({})
  const [error, setError] = useState<string | null>(null)
  const [started, setStarted] = useState(false)
  // The question just answered, whose result is on screen until "Next" is pressed.
  const [feedbackFor, setFeedbackFor] = useState<number | null>(null)
  const [sessionId] = useState(getSessionId)
  // When the latest answer's reveal started (performance.now()), and whether it's finished.
  const [revealStart, setRevealStart] = useState(0)
  const [revealed, setRevealed] = useState(true)
  const [muted, setMutedState] = useState(isMuted)
  const onRevealed = useCallback(() => setRevealed(true), [])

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
      setRevealStart(performance.now())
      setRevealed(false)
    },
    [puzzle],
  )

  if (error) return <main className="status">{error}</main>
  if (!puzzle) return <main className="status">Loading…</main>

  const answered = puzzle.questions.filter((q) => results[q.id]).length
  const current = puzzle.questions.find((q) => !results[q.id])
  const feedback = feedbackFor !== null ? results[feedbackFor] : undefined

  const onIntro = !feedback && current && !started && answered === 0
  let screen
  if (feedback) {
    screen = (
      <AnswerFeedback
        key={feedbackFor}
        result={feedback}
        isLast={!current}
        start={revealStart}
        onSkip={() => setRevealStart(skippedStart(feedback.band.points, performance.now()))}
        onRevealed={onRevealed}
        onNext={() => setFeedbackFor(null)}
      />
    )
  } else if (!current) {
    screen = <ReviewScreen puzzle={puzzle} results={results} sessionId={sessionId} />
  } else if (onIntro) {
    screen = (
      <section className="screen intro">
        <h2>Today's set</h2>
        <p>
          {puzzle.questions.length} questions, {questionSeconds(puzzle.date)} seconds each. Name a
          player who fits. The rarer your answer, the further you run:
        </p>
        <ul className="bands">
          <li>🟧 Hit-up · 10m</li>
          <li>🟨 Tackle break · 30m</li>
          <li>🟩 Line break · 60m</li>
          <li>🏉 Try time · 85m</li>
          <li>🏆 Match winner · 100m (the single rarest answer)</li>
        </ul>
        <button
          type="button"
          className="primary"
          onClick={() => {
            sfx.next()
            setStarted(true)
          }}
          autoFocus
        >
          Kick off
        </button>
        <p className="data-note muted">Built on NRL.com match stats, 2010 onwards.</p>
      </section>
    )
  } else {
    screen = (
      <QuestionScreen
        key={current.id}
        question={current}
        total={puzzle.questions.length}
        seconds={questionSeconds(puzzle.date)}
        sessionId={sessionId}
        onAnswered={(r) => record(current.id, r)}
      />
    )
  }

  // Hold back the newest answer's metres until its reveal finishes: no spoilers.
  const shownMetres = totalPoints(results) - (feedback && !revealed ? feedback.band.points : 0)

  return (
    <main>
      <header>
        <div className="title-row">
          <h1>Clearyon</h1>
          <button
            type="button"
            className="mute"
            aria-label={muted ? 'Sound off' : 'Sound on'}
            onClick={() => {
              setMuted(!muted)
              setMutedState(!muted)
            }}
          >
            {muted ? '🔇' : '🔊'}
          </button>
        </div>
        <p className="scoreline">
          <span>{formatDate(puzzle.date)}</span>
          <span>
            {shownMetres}m · {answered}/{puzzle.questions.length}
          </span>
        </p>
      </header>
      {/* During the game the pitch stays in one place, under the question and under the
          result, so it doesn't jump around and stays in view when the phone keyboard opens.
          Before kick-off and at full time it's on top. CSS `order` moves it without
          remounting, so the run carries on smoothly. */}
      <div className={`stage ${onIntro || (!feedback && !current) ? 'pitch-first' : ''}`}>
        {screen}
        <Pitch
          metres={totalPoints(results)}
          event={
            feedback && feedbackFor !== null
              ? {
                  id: feedbackFor,
                  band: feedback.band.key,
                  points: feedback.band.points,
                  start: revealStart,
                }
              : null
          }
        />
      </div>
    </main>
  )
}
