import { useEffect, useState } from 'react'
import { api, type Puzzle, type Review } from '../api'
import { formatCountdown, useCountdown } from '../countdown'
import { MAX_METRES, RANKS, rankFor } from '../ranks'
import { bandEmoji, buildShareText } from '../share'
import { playedDates, type Results } from '../storage'
import { computeStreak } from '../streak'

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
        <strong>{review.total_points}m</strong>
      </p>
      {review.beat_percent !== null && (
        <p className="standing">Better than {review.beat_percent}% of players today</p>
      )}
      <RankLine metres={review.total_points} />
      <StreakLine date={puzzle.date} />
      <NextSet at={review.next_puzzle_at} />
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
            {q.band.points}m)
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
      <p className="credit muted">game by bowbuilds</p>
    </section>
  )
}

function RankLine({ metres }: { metres: number }) {
  const rank = rankFor(metres)
  const at = (m: number) => `${(100 * Math.min(m, MAX_METRES)) / MAX_METRES}%`
  return (
    <div className="rank" aria-label={`Rank: ${rank.name}`}>
      <p className="rank-name">{rank.name}</p>
      <div className="rank-line">
        {RANKS.map((r, i) => (
          <span
            key={r.name}
            className={r === rank ? 'rank-segment current' : 'rank-segment'}
            style={{ left: at(r.from), width: at((RANKS[i + 1]?.from ?? MAX_METRES) - r.from) }}
          />
        ))}
        <span className="rank-marker" style={{ left: at(metres) }} />
      </div>
      <div className="rank-labels">
        {RANKS.map((r, i) => (
          <span
            key={r.name}
            className={r === rank ? 'current' : undefined}
            style={{ left: at(r.from), width: at((RANKS[i + 1]?.from ?? MAX_METRES) - r.from) }}
          >
            {r.name}
          </span>
        ))}
      </div>
    </div>
  )
}

function StreakLine({ date }: { date: string }) {
  const { current, best } = computeStreak(playedDates(), date)
  return (
    <p className="streak">
      🔥 {current}-day streak <span className="muted">· best {best}</span>
    </p>
  )
}

function NextSet({ at }: { at: string }) {
  const left = useCountdown(at)
  return (
    <p className="next-set muted">
      {left > 0 ? `Next set in ${formatCountdown(left)}` : 'A new set is ready: refresh to play'}
    </p>
  )
}
