// Typed client for the FastAPI backend. Keep these types in sync with
// backend/src/clearyon/api/schemas.py (later: generate them from /openapi.json).

export type Question = { id: number; position: number; prompt: string }
export type Puzzle = { date: string; questions: Question[] }
export type Player = { id: number; name: string; position: string | null; years: string }
export type GuessResult = {
  correct: boolean
  score: number
  player: Player
  valid_answer_count: number
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(res.status, body.detail ?? res.statusText)
  }
  return res.json() as Promise<T>
}

export const api = {
  todaysPuzzle: () => request<Puzzle>('/puzzles/today'),
  searchPlayers: (q: string, signal?: AbortSignal) =>
    request<Player[]>(`/players/search?q=${encodeURIComponent(q)}`, { signal }),
  submitGuess: (questionId: number, playerId: number, sessionId: string) =>
    request<GuessResult>(`/questions/${questionId}/guesses`, {
      method: 'POST',
      body: JSON.stringify({ player_id: playerId, session_id: sessionId }),
    }),
}
