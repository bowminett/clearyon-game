// Typed client for the FastAPI backend. Keep these types in sync with
// backend/src/clearyon/api/schemas.py (later: generate them from /openapi.json).

export type Question = { id: number; position: number; prompt: string }
export type Puzzle = { date: string; questions: Question[] }
export type Player = { id: number; name: string }

export type BandKey =
  | 'match_winner'
  | 'try_time'
  | 'line_break'
  | 'tackle_break'
  | 'hit_up'
  | 'time_up'
export type Band = { key: BandKey; label: string; points: number }

export type GuessResult = {
  correct: boolean
  timed_out: boolean
  rarity: number
  band: Band
  player: Player | null
  valid_answer_count: number
}

/** scored: counted (see result). Anything else: nothing recorded, try again. */
export type GuessResponse =
  | { status: 'scored'; result: GuessResult }
  | { status: 'suggestion'; suggestion: string }
  | { status: 'not_found' }
  | { status: 'invalid'; invalid_name: string }

export type ReviewQuestion = {
  id: number
  position: number
  prompt: string
  your_answer: Player | null
  band: Band
  valid_answer_count: number
  rarest: { player: Player; band: Band }[]
  most_picked: { player: Player; percent: number }[]
}
export type Review = {
  date: string
  total_points: number
  max_points: number
  questions: ReviewQuestion[]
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
  /** name null = the timer ran out. */
  submitGuess: (questionId: number, name: string | null, sessionId: string) =>
    request<GuessResponse>(`/questions/${questionId}/guesses`, {
      method: 'POST',
      body: JSON.stringify({ name, session_id: sessionId }),
    }),
  review: (date: string, sessionId: string) =>
    request<Review>(`/puzzles/${date}/review?session_id=${encodeURIComponent(sessionId)}`),
}
