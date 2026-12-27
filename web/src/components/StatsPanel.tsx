// The admin page's Stats tab: who's playing, whether they come back, and how each day's
// questions went. A "player" is one browser, so a phone and a laptop count as two.
import { useEffect, useState } from 'react'
import { adminApi, type DayStats, type PlayerStats, type QuestionStats } from '../api'
import { formatDate, formatShortDate } from '../dates'
import { axisTicks, percent } from '../stats'

const RANGES = [7, 30, 90]

export default function StatsPanel({
  token,
  onError,
}: {
  token: string
  onError: (msg: string | null) => void
}) {
  const [range, setRange] = useState(30)
  const [stats, setStats] = useState<PlayerStats | null>(null)
  const [loading, setLoading] = useState(true)
  // The day whose questions are listed; null = today.
  const [picked, setPicked] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    adminApi
      .stats(range, token)
      .then(
        (s) => {
          if (cancelled) return
          setStats(s)
          onError(null)
        },
        (err: unknown) =>
          !cancelled && onError(err instanceof Error ? err.message : 'Stats failed'),
      )
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [range, token, onError])

  if (!stats) return loading ? <p className="muted">Loading…</p> : null
  const { days } = stats
  if (days.length === 0) return <p className="muted">Nobody has played yet.</p>

  const today = days[days.length - 1]
  const day = days.some((d) => d.date === picked) ? picked! : today.date
  const games = days.reduce((n, d) => n + d.players, 0)
  const finished = days.reduce((n, d) => n + d.finished, 0)
  const points = days.reduce((n, d) => n + d.finished * (d.avg_points ?? 0), 0)

  return (
    <div className={`stats ${loading ? 'busy' : ''}`}>
      <div className="admin-tabs" role="group" aria-label="Date range">
        {RANGES.map((n) => (
          <button
            key={n}
            aria-pressed={range === n}
            onClick={() => {
              if (n === range) return
              setLoading(true)
              setRange(n)
            }}
          >
            {n} days
          </button>
        ))}
      </div>

      <dl className="stat-tiles">
        <Tile label="Players" value={String(stats.players)} note={`${today.players} today`} />
        <Tile
          label="Came back"
          value={percent(stats.came_back, stats.could_return)}
          note={`${stats.came_back} of ${stats.could_return} who first played before today`}
        />
        <Tile
          label="Finished the set"
          value={percent(finished, games)}
          note={`${finished} of ${games} games`}
        />
        <Tile
          label="Average score"
          value={finished ? `${Math.round(points / finished)}m` : '–'}
          note="finished games only"
        />
      </dl>

      <PlayersChart days={days} />

      <section className="screen">
        <h2>By day</h2>
        <p className="muted">Click a date to see how its questions went.</p>
        <div className="stats-scroll capped" tabIndex={0}>
          <table className="stats-table">
            <thead>
              <tr>
                <th scope="col">Day</th>
                <th scope="col">Players</th>
                <th scope="col">New</th>
                <th scope="col">Returning</th>
                <th scope="col">Finished</th>
                <th scope="col">Avg score</th>
              </tr>
            </thead>
            <tbody>
              {days.toReversed().map((d) => (
                <tr key={d.date} className={d.date === day ? 'selected' : ''}>
                  <th scope="row">
                    <button
                      className="link"
                      aria-pressed={d.date === day}
                      onClick={() => setPicked(d.date)}
                    >
                      {formatDate(d.date)}
                    </button>
                    {d === today && ' (so far)'}
                  </th>
                  <td>{d.players}</td>
                  <td>{d.new}</td>
                  <td>{d.players - d.new}</td>
                  <td>{d.finished}</td>
                  <td>{d.avg_points === null ? '–' : `${d.avg_points}m`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <DayQuestions key={day} date={day} token={token} onError={onError} />
    </div>
  )
}

function Tile({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="stat-tile">
      <dt>{label}</dt>
      <dd className="stat-value">{value}</dd>
      <dd className="muted">{note}</dd>
    </div>
  )
}

/** One column a day: returning players at the bottom, new ones on top. */
function PlayersChart({ days }: { days: DayStats[] }) {
  const [shown, setShown] = useState<number | null>(null)
  const ticks = axisTicks(Math.max(...days.map((d) => d.players)))
  const top = ticks[ticks.length - 1]
  const labelEvery = Math.ceil(days.length / 8)
  const tip = shown === null ? undefined : days[shown]

  return (
    <section className="screen">
      <h2>Players per day</h2>
      <p className="chart-legend">
        <span className="key new" /> New <span className="key returning" /> Returning
      </p>
      <div className="chart">
        {ticks.map((t) => (
          <div key={t} className="chart-tick" style={{ bottom: `${(100 * t) / top}%` }}>
            <span>{t}</span>
          </div>
        ))}
        <div className="chart-days" onPointerLeave={() => setShown(null)}>
          {days.map((d, i) => {
            const returning = d.players - d.new
            return (
              <div
                key={d.date}
                className="chart-day"
                role="img"
                tabIndex={0}
                aria-label={`${formatDate(d.date)}: ${d.new} new, ${returning} returning`}
                onPointerEnter={() => setShown(i)}
                onFocus={() => setShown(i)}
                onBlur={() => setShown(null)}
              >
                {d.new > 0 && (
                  <div className="bar new" style={{ height: `${(100 * d.new) / top}%` }} />
                )}
                {returning > 0 && (
                  <div className="bar returning" style={{ height: `${(100 * returning) / top}%` }} />
                )}
                {(days.length - 1 - i) % labelEvery === 0 && (
                  <span className="chart-date">{formatShortDate(d.date)}</span>
                )}
              </div>
            )
          })}
        </div>
        {tip && shown !== null && (
          <div
            className={`chart-tip ${shown >= days.length / 2 ? 'left' : ''}`}
            style={{ left: `${(100 * (shown + 0.5)) / days.length}%` }}
          >
            <div className="muted">{formatDate(tip.date)}</div>
            <div>
              <span className="key new" /> <strong>{tip.new}</strong> new
            </div>
            <div>
              <span className="key returning" /> <strong>{tip.players - tip.new}</strong> returning
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

/** Where people dropped off, ran out of time, or all gave the same answer. */
function DayQuestions({
  date,
  token,
  onError,
}: {
  date: string
  token: string
  onError: (msg: string | null) => void
}) {
  const [questions, setQuestions] = useState<QuestionStats[] | null>(null)

  useEffect(() => {
    let cancelled = false
    adminApi.questionStats(date, token).then(
      (q) => !cancelled && setQuestions(q),
      (err: unknown) => !cancelled && onError(err instanceof Error ? err.message : 'Stats failed'),
    )
    return () => {
      cancelled = true
    }
  }, [date, token, onError])

  return (
    <section className="screen">
      <h2>Questions on {formatDate(date)}</h2>
      <p className="muted">
        A drop in Answered means people quit there. Wrong names aren&apos;t recorded: players
        just try again until time runs out.
      </p>
      <div className="stats-scroll" tabIndex={0}>
        <table className="stats-table">
          <thead>
            <tr>
              <th scope="col">Question</th>
              <th scope="col">Answered</th>
              <th scope="col">Ran out of time</th>
              <th scope="col">Avg score</th>
              <th scope="col">Most picked</th>
            </tr>
          </thead>
          <tbody>
            {questions?.map((q) => (
              <tr key={q.id}>
                <th scope="row">
                  {q.position}. {q.prompt}
                </th>
                <td>{q.answered}</td>
                <td>{q.answered ? `${q.timed_out} (${percent(q.timed_out, q.answered)})` : '–'}</td>
                <td>{q.avg_points === null ? '–' : `${q.avg_points}m`}</td>
                <td className="picks">
                  {q.most_picked.map((p) => `${p.player.name} ${p.percent}%`).join(', ') || '–'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
