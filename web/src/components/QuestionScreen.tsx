import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type GuessResult, type Question } from '../api'
import { sfx } from '../sound'
import { questionStartedAt } from '../storage'
import { useCountdown } from '../timer'

const KEEP_WARM_MS = 8000

type Props = {
  question: Question
  total: number
  /** How long they get to answer. */
  seconds: number
  sessionId: string
  onAnswered: (result: GuessResult) => void
}

type Notice =
  | { kind: 'suggestion'; name: string }
  | { kind: 'several' }
  | { kind: 'not_found' }
  | { kind: 'invalid'; name: string }
  | { kind: 'error'; message: string }
  | null

export function QuestionScreen({ question, total, seconds, sessionId, onAnswered }: Props) {
  const [startedAt] = useState(() => questionStartedAt(question.id))
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [notice, setNotice] = useState<Notice>(null)
  // Refs, not state: they must block a double submit before React re-renders.
  const inFlight = useRef(false)
  const answered = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const left = useCountdown(startedAt, !done, seconds)

  const submit = useCallback(
    async (name: string | null) => {
      if (answered.current || (inFlight.current && name !== null)) return
      inFlight.current = true
      setBusy(true)
      try {
        const res = await api.submitGuess(question.id, name, sessionId)
        if (res.status === 'scored') {
          answered.current = true
          setDone(true)
          onAnswered(res.result)
          return
        }
        if (res.status === 'suggestion') setNotice({ kind: 'suggestion', name: res.suggestion })
        else if (res.status === 'invalid') {
          // Wrong player: say so, clear the box for another go. The clock keeps running.
          setNotice({ kind: 'invalid', name: res.invalid_name })
          sfx.invalid()
          setTyped('')
          input.current?.focus()
        } else setNotice({ kind: res.status })
      } catch (err) {
        setNotice({
          kind: 'error',
          message: err instanceof ApiError ? err.message : 'Something went wrong, try again',
        })
      } finally {
        inFlight.current = false
        setBusy(false)
      }
    },
    [question.id, sessionId, onAnswered],
  )

  // When time runs out, submit "no answer". Aimed at the absolute deadline, so re-renders
  // and page refreshes don't extend the clock.
  useEffect(() => {
    const msLeft = startedAt + seconds * 1000 - Date.now()
    const id = setTimeout(() => void submit(null), Math.max(0, msLeft))
    return () => clearTimeout(id)
  }, [startedAt, seconds, submit])

  // Keep the connection open while they think, so the answer goes straight through.
  useEffect(() => {
    if (done) return
    api.keepWarm()
    const id = setInterval(api.keepWarm, KEEP_WARM_MS)
    return () => clearInterval(id)
  }, [done])

  function rejectSuggestion() {
    setNotice(null)
    input.current?.focus()
    input.current?.select()
  }

  return (
    <section className="screen question">
      <div className="question-meta">
        <span>
          Tackle {question.position} of {total}
        </span>
        <span className={`clock ${left <= 5 ? 'urgent' : ''}`} aria-live="polite">
          {left}s
        </span>
      </div>
      <div className="timer-bar" aria-hidden>
        <div style={{ width: `${(left / seconds) * 100}%` }} />
      </div>
      <h2>{question.prompt}</h2>

      {notice?.kind === 'suggestion' ? (
        <div className="suggestion" role="alert">
          <p>
            Did you mean <strong>{notice.name}</strong>?
          </p>
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => void submit(notice.name)}
              autoFocus
            >
              {busy ? '...' : 'Yes'}
            </button>
            <button type="button" className="secondary" onClick={rejectSuggestion}>
              No
            </button>
          </div>
        </div>
      ) : (
        <form
          className="answer"
          onSubmit={(e) => {
            e.preventDefault()
            if (typed.trim()) void submit(typed)
          }}
        >
          <input
            ref={input}
            type="text"
            value={typed}
            onChange={(e) => {
              setTyped(e.target.value)
              setNotice(null)
            }}
            placeholder="Player's name"
            aria-label="Player's name"
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            disabled={done}
            autoFocus
          />
          <button type="submit" className="primary" disabled={busy || !typed.trim()}>
            {busy ? '...' : 'Go'}
          </button>
        </form>
      )}

      {notice?.kind === 'invalid' && (
        <p className="invalid-popup" role="alert" key={notice.name}>
          ✗ INVALID: {notice.name} doesn't fit. Keep going!
        </p>
      )}
      {notice?.kind === 'several' && (
        <p className="hint" role="alert">
          More than one player has that last name. Type their full name.
        </p>
      )}
      {notice?.kind === 'not_found' && (
        <p className="hint" role="alert">
          No player by that name. Try their full name.
        </p>
      )}
      {notice?.kind === 'error' && <p className="error">{notice.message}</p>}
    </section>
  )
}
