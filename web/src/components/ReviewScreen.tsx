import { useEffect, useState } from 'react'
import type { BandKey } from '../api'
import { api, type Puzzle, type Review } from '../api'
import { formatCountdown, useCountdown } from '../countdown'
import { climbAt, climbDuration, MAX_METRES, RANKS, rankFor } from '../ranks'
import { bandEmoji, buildShareText } from '../share'
import { sfx } from '../sound'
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
      <ScoreClimb metres={review.total_points} beatPercent={review.beat_percent} />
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

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
/** The fanfare at the end of the climb, borrowed from the answer reveals. */
const RANK_SOUND: BandKey[] = ['tackle_break', 'line_break', 'try_time', 'match_winner']

/**
 * The total and the rank line, climbing from 0 up to the day's metres: the marker
 * runs up the line, the rank name changes as it passes each one, and the standing
 * appears when it stops.
 */
function ScoreClimb({ metres, beatPercent }: { metres: number; beatPercent: number | null }) {
  const [shown, setShown] = useState(() => (prefersReducedMotion() ? metres : 0))
  const done = shown >= metres

  useEffect(() => {
    if (prefersReducedMotion()) return
    const startedAt = performance.now()
    const duration = climbDuration(metres)
    let raf = 0
    let lastTick = 0
    let lastRank = 0
    const loop = (now: number) => {
      const m = climbAt(now - startedAt, metres)
      setShown(m)
      if (Math.floor(m / 10) > lastTick) {
        lastTick = Math.floor(m / 10)
        sfx.tick(m / 6)
      }
      const rank = RANKS.indexOf(rankFor(m))
      if (rank > lastRank) {
        lastRank = rank
        sfx.tier(rank)
      }
      if (now - startedAt >= duration) {
        sfx.reveal(RANK_SOUND[RANKS.indexOf(rankFor(metres))])
        return
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [metres])

  return (
    <div className={done ? 'climb done' : 'climb'}>
      <p className="total">
        <strong>{Math.floor(shown)}m</strong>
      </p>
      {beatPercent !== null && (
        <p className="standing">Better than {beatPercent}% of players today</p>
      )}
      <RankLine metres={shown} done={done} />
    </div>
  )
}

function RankLine({ metres, done }: { metres: number; done: boolean }) {
  const rank = rankFor(metres)
  const at = (m: number) => `${(100 * Math.min(m, MAX_METRES)) / MAX_METRES}%`
  return (
    <div className="rank" aria-label={done ? `Rank: ${rank.name}` : undefined}>
      <p className="rank-name" key={rank.name}>
        {rank.name}
      </p>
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
