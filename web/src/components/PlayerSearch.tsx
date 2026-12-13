import { useEffect, useState } from 'react'
import { api, type Player } from '../api'

type Props = { disabled: boolean; onPick: (player: Player) => void }

export function PlayerSearch({ disabled, onPick }: Props) {
  const [query, setQuery] = useState('')
  const [matches, setMatches] = useState<Player[]>([])

  const searchable = query.trim().length >= 2
  // Derived during render: short queries simply show nothing, no extra state update needed.
  const visible = searchable ? matches : []

  useEffect(() => {
    if (!searchable) return
    // Wait until typing pauses, and cancel stale requests so results never arrive out of order.
    const controller = new AbortController()
    const timer = setTimeout(() => {
      api
        .searchPlayers(query, controller.signal)
        .then(setMatches)
        .catch((err: unknown) => {
          if (!(err instanceof DOMException && err.name === 'AbortError')) setMatches([])
        })
    }, 200)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [query, searchable])

  return (
    <div className="search">
      <input
        type="search"
        placeholder="Type a player's name…"
        value={query}
        disabled={disabled}
        onChange={(e) => setQuery(e.target.value)}
        aria-label="Search players"
      />
      {visible.length > 0 && (
        <ul className="matches" role="listbox">
          {visible.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                onClick={() => {
                  setQuery('')
                  setMatches([])
                  onPick(p)
                }}
              >
                <strong>{p.name}</strong>
                <span>
                  {p.position ?? '—'} · {p.years}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
