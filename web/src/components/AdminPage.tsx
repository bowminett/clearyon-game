// Tier review (open http://localhost:5173/#admin). The algorithm sorts every valid
// answer into a band; this page shows them so you can check each question and move
// players up or down by hand. Moves only affect guesses made after them.
import { useCallback, useEffect, useState } from 'react'
import {
  adminApi,
  ApiError,
  type AdminAnswer,
  type AdminPuzzle,
  type AdminQuestion,
  type BandKey,
} from '../api'
import { formatDate } from '../dates'

// Rarest first, the same order the game ranks them.
const TIERS: { key: BandKey; label: string }[] = [
  { key: 'match_winner', label: '🏆 Match winner' },
  { key: 'try_time', label: '🏉 Try time' },
  { key: 'line_break', label: '🟩 Line break' },
  { key: 'tackle_break', label: '🟨 Tackle break' },
  { key: 'hit_up', label: '🟧 Hit-up' },
]
const TOKEN_KEY = 'clearyon:admin-token'
const COLLAPSE_OVER = 24 // long tiers (usually hit-ups) start folded

function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function shiftDay(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return isoDay(new Date(y, m - 1, d + days))
}

export default function AdminPage() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? '')
  const [date, setDate] = useState(() => isoDay(new Date()))
  const [puzzle, setPuzzle] = useState<AdminPuzzle | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [needsLogin, setNeedsLogin] = useState(!token)
  const [find, setFind] = useState('')

  useEffect(() => {
    if (needsLogin) return
    let cancelled = false
    adminApi
      .puzzle(date, token)
      .then((p) => {
        if (cancelled) return
        setPuzzle(p)
        setError(null)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setPuzzle(null)
        if (err instanceof ApiError && err.status === 401) setNeedsLogin(true)
        setError(err instanceof Error ? err.message : 'Something went wrong')
      })
    return () => {
      cancelled = true
    }
  }, [date, token, needsLogin])

  const replaceQuestion = useCallback((q: AdminQuestion) => {
    setPuzzle((p) => p && { ...p, questions: p.questions.map((x) => (x.id === q.id ? q : x)) })
  }, [])

  if (needsLogin) {
    return (
      <main className="admin">
        <h1>Tier review</h1>
        <form
          className="screen"
          onSubmit={(e) => {
            e.preventDefault()
            sessionStorage.setItem(TOKEN_KEY, token)
            setError(null)
            setNeedsLogin(false)
          }}
        >
          <label htmlFor="admin-token">Admin password (CLEARYON_ADMIN_TOKEN)</label>
          <input
            id="admin-token"
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            autoFocus
          />
          <button className="primary" type="submit" disabled={!token}>
            Open
          </button>
          {error && <p className="error">{error}</p>}
        </form>
      </main>
    )
  }

  return (
    <main className="admin">
      <header className="admin-bar">
        <h1>Tier review</h1>
        <div className="admin-date">
          <button className="secondary" onClick={() => setDate((d) => shiftDay(d, -1))}>
            ◀
          </button>
          <input
            type="date"
            value={date}
            onChange={(e) => e.target.value && setDate(e.target.value)}
            aria-label="Puzzle date"
          />
          <button className="secondary" onClick={() => setDate((d) => shiftDay(d, 1))}>
            ▶
          </button>
        </div>
        <input
          className="admin-find"
          placeholder="Find a player…"
          value={find}
          onChange={(e) => setFind(e.target.value)}
        />
      </header>
      <p className="muted">
        ▲ ▼ move a player one tier; ↺ hands them back to the algorithm. Dashed = set by you.
        Moves only affect guesses made after them.
      </p>
      {error && <p className="error">{error}</p>}
      {puzzle && <h2 className="admin-day">{formatDate(puzzle.date)}</h2>}
      {puzzle?.questions.map((q) => (
        <QuestionTiers
          key={q.id}
          question={q}
          token={token}
          find={find.trim().toLowerCase()}
          onChange={replaceQuestion}
          onError={setError}
        />
      ))}
    </main>
  )
}

function QuestionTiers({
  question,
  token,
  find,
  onChange,
  onError,
}: {
  question: AdminQuestion
  token: string
  find: string
  onChange: (q: AdminQuestion) => void
  onError: (msg: string) => void
}) {
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const handSet = question.answers.filter((a) => a.set_by_hand).length

  async function move(answer: AdminAnswer, band: BandKey | null) {
    setBusy(true)
    try {
      onChange(await adminApi.setTier(question.id, answer.player.id, band, token))
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Move failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="screen admin-question">
      <h3>
        Tackle {question.position}: {question.prompt}
      </h3>
      <p className="muted">
        {question.answers.length} valid answers
        {handSet > 0 && ` · ${handSet} set by you`}
      </p>
      {TIERS.map((tier, i) => {
        const answers = question.answers.filter((a) => a.band.key === tier.key)
        const folded = answers.length > COLLAPSE_OVER && !open[tier.key]
        const shown = folded ? answers.slice(0, COLLAPSE_OVER) : answers
        return (
          <div key={tier.key} className={`admin-tier t-${tier.key}`}>
            <div className="admin-tier-label">
              {tier.label} <span className="muted">({answers.length})</span>
            </div>
            <ul className="chips">
              {shown.map((a) => (
                <li
                  key={a.player.id}
                  className={[
                    'chip',
                    a.set_by_hand ? 'by-hand' : '',
                    find && a.player.name.toLowerCase().includes(find) ? 'found' : '',
                  ].join(' ')}
                  title={
                    a.set_by_hand ? `Algorithm says: ${a.auto_band.label}` : `Obscurity ${a.score}/100`
                  }
                >
                  <span className="chip-name">{a.player.name}</span>
                  <span className="chip-stats">
                    {a.context_games !== null && `${a.context_games} ${question.context_unit} here · `}
                    {a.career_games}
                    {a.prior_games_estimate > 0 && ` (+~${a.prior_games_estimate} earlier)`} career ·
                    fame {a.fame} · {a.score}
                  </span>
                  <span className="chip-buttons">
                    <button
                      disabled={busy || i === 0}
                      onClick={() => move(a, TIERS[i - 1].key)}
                      aria-label={`Move ${a.player.name} up`}
                    >
                      ▲
                    </button>
                    <button
                      disabled={busy || i === TIERS.length - 1}
                      onClick={() => move(a, TIERS[i + 1].key)}
                      aria-label={`Move ${a.player.name} down`}
                    >
                      ▼
                    </button>
                    {a.set_by_hand && (
                      <button
                        disabled={busy}
                        onClick={() => move(a, null)}
                        aria-label={`Reset ${a.player.name} to ${a.auto_band.label}`}
                      >
                        ↺
                      </button>
                    )}
                  </span>
                </li>
              ))}
              {answers.length === 0 && <li className="muted">nobody</li>}
            </ul>
            {answers.length > COLLAPSE_OVER && (
              <button
                className="link"
                onClick={() => setOpen((o) => ({ ...o, [tier.key]: !o[tier.key] }))}
              >
                {folded ? `Show all ${answers.length}` : 'Show fewer'}
              </button>
            )}
          </div>
        )
      })}
    </section>
  )
}
