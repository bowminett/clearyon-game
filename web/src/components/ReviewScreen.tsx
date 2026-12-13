import { useEffect, useState } from 'react'
import { api, type Puzzle, type Review } from '../api'
import { bandEmoji, buildShareText } from '../share'
import type { Results } from '../storage'

type Props = { puzzle: Puzzle; results: Results; sessionId: string }

export function ReviewScreen({ puzzle, results, sessionId }: Props) {
  const [review, setReview] = useState<Review | null>(null)
  const [error, setError] = useState(false)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    api.review(puzzle.date, sessionId).then(setReview, () => setError(true))
  }, [puzzle.date, sessionId])

  if (error) return <p className="status">Could not load the results.</p>
  if (!review) return <p className="status">Loading results…</p>

  async function share() {
    await navigator.clipboard.writeText(buildShareText(puzzle.date, puzzle.questions, results))
    setCopied(true)
  }

  return (
    <section className="screen review">
      <h2>Full time</h2>
      <p className="total">
        <strong>{review.total_points}</strong> / {review.max_points}
      </p>
      <button type="button" className="primary" onClick={share}>
        {copied ? 'Copied!' : 'Share result'}
      </button>

      {review.questions.map((q) => (
        <article key={q.id} className="review-question">
          <h3>
            {q.position}. {q.prompt}
          </h3>
          <p className="yours">
            {bandEmoji(q.band.key)} {q.your_answer?.name ?? 'No answer'}: {q.band.label} (+
            {q.band.points})
          </p>
          <div className="columns">
            <div>
              <h4>Rarest answers</h4>
              <ol>
                {q.rarest.map((a) => (
                  <li key={a.player.id}>
                    {a.player.name} <span className="muted">{a.band.label}</span>
                  </li>
                ))}
              </ol>
            </div>
            <div>
              <h4>Most picked today</h4>
              {q.most_picked.length === 0 && <p className="muted">No correct answers yet</p>}
              <ol>
                {q.most_picked.map((p) => (
                  <li key={p.player.id}>
                    {p.player.name} <span className="muted">{p.percent}%</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
          <p className="muted">{q.valid_answer_count} valid answers</p>
        </article>
      ))}
    </section>
  )
}
