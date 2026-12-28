// Admin (open http://localhost:5173/#admin), three tabs. Daily view: one day in full, where
// the algorithm sorts every valid answer into a band and you can drag players between
// bands. Questions: a week of upcoming days, where you drag questions between days.
// Stats: who's playing (StatsPanel.tsx).
// Band moves only affect guesses made after them.
import { useCallback, useEffect, useState } from 'react'
import {
  adminApi,
  ApiError,
  type AdminAnswer,
  type AdminPuzzle,
  type AdminQuestion,
  type BandKey,
  type BoardDay,
  type TierMove,
} from '../api'
import { formatDate } from '../dates'
import { dropMoves, resetMoves, stepMoves } from '../tiers'
import StatsPanel from './StatsPanel'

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
const BOARD_DAYS = 7

function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function shiftDay(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return isoDay(new Date(y, m - 1, d + days))
}

/** Shows the login form until the server accepts a password, and only then the admin page. */
export default function AdminPage() {
  const [token, setToken] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  const logOut = useCallback((why: string) => {
    sessionStorage.removeItem(TOKEN_KEY)
    setMessage(why)
    setToken(null)
  }, [])

  if (token === null) return <Login message={message} onLogin={setToken} />
  return <AdminTabs token={token} onRejected={logOut} />
}

function Login({
  message,
  onLogin,
}: {
  message: string | null
  onLogin: (token: string) => void
}) {
  // A password that worked earlier in this browser tab is checked again on a refresh.
  const [saved] = useState(() => sessionStorage.getItem(TOKEN_KEY))
  const [typed, setTyped] = useState('')
  const [checking, setChecking] = useState(saved !== null)
  const [error, setError] = useState(message)

  const check = useCallback(
    (password: string) =>
      adminApi.check(password).then(
        () => {
          sessionStorage.setItem(TOKEN_KEY, password)
          onLogin(password)
        },
        (err: unknown) => {
          if (err instanceof ApiError && err.status === 401) sessionStorage.removeItem(TOKEN_KEY)
          setError(err instanceof ApiError ? err.message : "Couldn't reach the server, try again")
          setChecking(false)
        },
      ),
    [onLogin],
  )

  useEffect(() => {
    if (saved !== null) void check(saved)
  }, [saved, check])

  return (
    <main className="admin">
      <h1>Admin</h1>
      <form
        className="screen"
        onSubmit={(e) => {
          e.preventDefault()
          if (checking) return
          setChecking(true)
          setError(null)
          void check(typed)
        }}
      >
        <label htmlFor="admin-token">Admin password (CLEARYON_ADMIN_TOKEN)</label>
        <input
          id="admin-token"
          type="password"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          autoFocus
        />
        <button className="primary" type="submit" disabled={!typed || checking}>
          {checking ? 'Checking...' : 'Open'}
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </main>
  )
}

function AdminTabs({
  token,
  onRejected,
}: {
  token: string
  onRejected: (why: string) => void
}) {
  const [date, setDate] = useState(() => isoDay(new Date()))
  const [puzzle, setPuzzle] = useState<AdminPuzzle | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [find, setFind] = useState('')
  // Bumped after a swap that touches the day shown below, to load it again.
  const [reload, setReload] = useState(0)
  const [tab, setTab] = useState<'day' | 'questions' | 'stats'>('day')

  useEffect(() => {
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
        if (err instanceof ApiError && err.status === 401) onRejected(err.message)
        else setError(err instanceof Error ? err.message : 'Something went wrong')
      })
    return () => {
      cancelled = true
    }
  }, [date, token, onRejected, reload])

  const replaceQuestion = useCallback((q: AdminQuestion) => {
    setPuzzle((p) => p && { ...p, questions: p.questions.map((x) => (x.id === q.id ? q : x)) })
  }, [])

  return (
    <main className="admin">
      <header className="admin-bar">
        <h1>Admin</h1>
        <div className="admin-tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'day'} onClick={() => setTab('day')}>
            Daily view
          </button>
          <button
            role="tab"
            aria-selected={tab === 'questions'}
            onClick={() => setTab('questions')}
          >
            Questions
          </button>
          <button role="tab" aria-selected={tab === 'stats'} onClick={() => setTab('stats')}>
            Stats
          </button>
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      {tab === 'stats' ? (
        <StatsPanel token={token} onError={setError} />
      ) : tab === 'questions' ? (
        <WeekBoard
          token={token}
          selected={date}
          onSelect={(d) => {
            setDate(d)
            setTab('day')
          }}
          onSwapped={(dates) => dates.includes(date) && setReload((n) => n + 1)}
          onError={setError}
        />
      ) : (
        <>
          <div className="admin-bar">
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
          </div>
          <p className="muted">
            Click players to select them, then ▲ ▼ (or drag) moves them all together. ↺ hands
            them back to the algorithm. Dashed = set by you. Moves only affect guesses made
            after them.
          </p>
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
        </>
      )}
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
  // Players picked to move together. They stay picked after a move, so you can move again.
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set())
  // The players being dragged, and the band they're over (highlighted as the drop target).
  const [dragging, setDragging] = useState<AdminAnswer[]>([])
  const [over, setOver] = useState<BandKey | null>(null)
  const handSet = question.answers.filter((a) => a.set_by_hand).length

  const picked = question.answers.filter((a) => selected.has(a.player.id))
  /** Acting on a selected player acts on the whole selection; on any other, just them. */
  const groupOf = (a: AdminAnswer) => (selected.has(a.player.id) ? picked : [a])

  function toggle(id: number) {
    setSelected((s) => {
      const next = new Set(s)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }

  async function move(moves: TierMove[]) {
    if (busy || moves.length === 0) return
    setBusy(true)
    try {
      onChange(await adminApi.setTiers(question.id, moves, token))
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
      {TIERS.map((tier) => {
        const answers = question.answers.filter((a) => a.band.key === tier.key)
        const folded = answers.length > COLLAPSE_OVER && !open[tier.key]
        const shown = folded ? answers.slice(0, COLLAPSE_OVER) : answers
        return (
          <div
            key={tier.key}
            className={`admin-tier t-${tier.key} ${over === tier.key ? 'drop-here' : ''}`}
            onDragOver={(e) => {
              if (dropMoves(dragging, tier.key).length === 0) return
              e.preventDefault() // allow the drop
              setOver(tier.key)
            }}
            onDragLeave={() => setOver((o) => (o === tier.key ? null : o))}
            onDrop={(e) => {
              e.preventDefault()
              setOver(null)
              void move(dropMoves(dragging, tier.key))
            }}
          >
            <div className="admin-tier-label">
              {tier.label} <span className="muted">({answers.length})</span>
            </div>
            <ul className="chips">
              {shown.map((a) => {
                const isPicked = selected.has(a.player.id)
                const group = groupOf(a)
                const who = group.length > 1 ? `${group.length} selected players` : a.player.name
                const up = stepMoves(group, -1)
                const down = stepMoves(group, 1)
                return (
                  <li
                    key={a.player.id}
                    draggable={!busy}
                    onClick={() => toggle(a.player.id)}
                    onDragStart={(e) => {
                      e.dataTransfer.effectAllowed = 'move'
                      e.dataTransfer.setData('text/plain', who)
                      setDragging(group)
                    }}
                    onDragEnd={() => {
                      setDragging([])
                      setOver(null)
                    }}
                    className={[
                      'chip',
                      dragging.includes(a) ? 'dragging' : '',
                      isPicked ? 'picked' : '',
                      a.set_by_hand ? 'by-hand' : '',
                      find && a.player.name.toLowerCase().includes(find) ? 'found' : '',
                    ].join(' ')}
                    title={
                      a.set_by_hand ? `Algorithm says: ${a.auto_band.label}` : `Obscurity ${a.score}/100`
                    }
                  >
                    <span
                      className="chip-name"
                      role="button"
                      tabIndex={0}
                      aria-pressed={isPicked}
                      onKeyDown={(e) => {
                        if (e.key !== 'Enter' && e.key !== ' ') return
                        e.preventDefault()
                        toggle(a.player.id)
                      }}
                    >
                      {a.player.name}
                    </span>
                    <span className="chip-stats">
                      {a.context_games !== null && `${a.context_games} ${question.context_unit} here · `}
                      {a.career_games}
                      {a.prior_games_estimate > 0 && ` (+~${a.prior_games_estimate} earlier)`} career ·
                      fame {a.fame} · {a.score}
                    </span>
                    <span className="chip-buttons" onClick={(e) => e.stopPropagation()}>
                      <button
                        disabled={busy || up.length === 0}
                        onClick={() => move(up)}
                        aria-label={`Move ${who} up`}
                      >
                        ▲
                      </button>
                      <button
                        disabled={busy || down.length === 0}
                        onClick={() => move(down)}
                        aria-label={`Move ${who} down`}
                      >
                        ▼
                      </button>
                      {a.set_by_hand && (
                        <button
                          disabled={busy}
                          onClick={() => move(resetMoves(group))}
                          aria-label={`Reset ${who}`}
                        >
                          ↺
                        </button>
                      )}
                    </span>
                  </li>
                )
              })}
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
      {picked.length > 0 && (
        <div className="pick-bar" role="toolbar" aria-label="Selected players">
          <span aria-live="polite">{picked.length} selected</span>
          <button
            className="secondary"
            disabled={busy || stepMoves(picked, -1).length === 0}
            onClick={() => move(stepMoves(picked, -1))}
          >
            ▲ Up
          </button>
          <button
            className="secondary"
            disabled={busy || stepMoves(picked, 1).length === 0}
            onClick={() => move(stepMoves(picked, 1))}
          >
            ▼ Down
          </button>
          <button
            className="secondary"
            disabled={busy || resetMoves(picked).length === 0}
            onClick={() => move(resetMoves(picked))}
          >
            ↺ Reset
          </button>
          <button className="secondary" onClick={() => setSelected(new Set())}>
            Clear
          </button>
        </div>
      )}
    </section>
  )
}

/**
 * A week of upcoming days side by side. Drag a question onto another question to swap
 * them, between days or within one. Days that are live or already played are locked.
 */
function WeekBoard({
  token,
  selected,
  onSelect,
  onSwapped,
  onError,
}: {
  token: string
  selected: string
  onSelect: (date: string) => void
  onSwapped: (dates: string[]) => void
  onError: (msg: string) => void
}) {
  const [start, setStart] = useState(() => shiftDay(isoDay(new Date()), 1))
  const [days, setDays] = useState<BoardDay[] | null>(null)
  const [dragId, setDragId] = useState<number | null>(null)
  const [overId, setOverId] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    adminApi.board(start, BOARD_DAYS, token).then(
      (d) => !cancelled && setDays(d),
      (err: unknown) => !cancelled && onError(err instanceof Error ? err.message : 'Board failed'),
    )
    return () => {
      cancelled = true
    }
  }, [start, token, onError])

  async function swap(a: number, b: number) {
    if (a === b) return
    setBusy(true)
    try {
      const changed = await adminApi.swap(a, b, token)
      setDays((ds) => ds && ds.map((d) => changed.find((c) => c.date === d.date) ?? d))
      onSwapped(changed.map((c) => c.date))
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Swap failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="board">
      <div className="board-bar">
        <h2>Upcoming days</h2>
        <button className="secondary" onClick={() => setStart((d) => shiftDay(d, -BOARD_DAYS))}>
          ◀ week
        </button>
        <button className="secondary" onClick={() => setStart((d) => shiftDay(d, BOARD_DAYS))}>
          week ▶
        </button>
        <span className="muted">
          Drag a question onto another to swap them. Click a date to see its answers.
        </span>
      </div>
      {days?.length === 0 && <p className="muted">No puzzles generated for these days.</p>}
      <div className={`board-days ${busy ? 'busy' : ''}`}>
        {days?.map((day) => (
          <div
            key={day.date}
            className={[
              'board-day',
              day.locked ? 'locked' : '',
              day.date === selected ? 'selected' : '',
            ].join(' ')}
          >
            <button className="board-date" onClick={() => onSelect(day.date)}>
              {formatDate(day.date)}
            </button>
            {day.locked && <p className="board-lock">🔒 {day.locked}</p>}
            {day.warnings.map((w) => (
              <p key={w} className="board-warning">
                ⚠ {w}
              </p>
            ))}
            <ol>
              {day.questions.map((q) => (
                <li
                  key={q.id}
                  className={[
                    'board-q',
                    dragId === q.id ? 'dragging' : '',
                    overId === q.id ? 'drop-here' : '',
                  ].join(' ')}
                  draggable={!day.locked && !busy}
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = 'move'
                    e.dataTransfer.setData('text/plain', q.prompt)
                    setDragId(q.id)
                  }}
                  onDragEnd={() => {
                    setDragId(null)
                    setOverId(null)
                  }}
                  onDragOver={(e) => {
                    if (day.locked || dragId === null || dragId === q.id) return
                    e.preventDefault()
                    setOverId(q.id)
                  }}
                  onDragLeave={() => setOverId((o) => (o === q.id ? null : o))}
                  onDrop={(e) => {
                    e.preventDefault()
                    setOverId(null)
                    if (dragId !== null) void swap(dragId, q.id)
                  }}
                >
                  <span className="board-family">{q.family}</span>
                  {q.prompt}
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </section>
  )
}
