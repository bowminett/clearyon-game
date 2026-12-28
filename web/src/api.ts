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
  | { status: 'several' }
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
  /** Everyone who finished this set, you included. */
  players: number
  /** Your place today: 1 = top score, equal totals share a rank. */
  rank: number | null
  /** ISO time the next set goes live (midnight, Sydney time). */
  next_puzzle_at: string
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
  /** Open the connection to the server early, or stop it going idle. Setting up a new one
   * takes several trips to Singapore, which players would otherwise wait for on Enter. */
  keepWarm: () => void fetch('/api/health', { cache: 'no-store' }).catch(() => {}),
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

// --- Admin: tier review (#admin). These responses DO include the answers. -----------

export type AdminAnswer = {
  player: Player
  career_games: number
  /** Guessed games before the data starts (players already active in its first season). */
  prior_games_estimate: number
  /** Count in the question's context (games for that club, tries...); null = fame decides. */
  context_games: number | null
  /** How well known: recent games and tries count most, plus position. */
  fame: number
  score: number
  band: Band
  auto_band: Band
  set_by_hand: boolean
}
export type AdminQuestion = {
  id: number
  position: number
  prompt: string
  /** What context_games counts: "games", "tries" or "field goals". */
  context_unit: string
  answers: AdminAnswer[]
}
export type AdminPuzzle = { date: string; questions: AdminQuestion[] }

/** One upcoming day on the admin week board. */
export type BoardDay = {
  date: string
  /** Why it can't change ("already live", "already played"); null = it can. */
  locked: string | null
  /** Repeats the generator avoids, e.g. two questions about one club. */
  warnings: string[]
  questions: { id: number; position: number; prompt: string; family: string }[]
}

/** One day on the Stats tab. avg_points counts finishers only. */
export type DayStats = {
  date: string
  players: number
  /** Playing their first ever set; the rest are returning. */
  new: number
  finished: number
  avg_points: number | null
}
export type PlayerStats = {
  /** Oldest first; the last one is today, still being played. */
  days: DayStats[]
  players: number
  /** First played in the range, before today... */
  could_return: number
  /** ...and played another day since. */
  came_back: number
}
export type QuestionStats = {
  id: number
  position: number
  prompt: string
  answered: number
  timed_out: number
  avg_points: number | null
  most_picked: { player: Player; percent: number }[]
}

const adminHeaders = (token: string) => ({ 'X-Admin-Token': token })

export interface TierMove {
  player_id: number
  band: BandKey | null
}

export const adminApi = {
  /** Succeeds only if the password is right. */
  check: async (token: string) => {
    // Browsers refuse to send characters like • or curly quotes in a header.
    if (/[^\x20-\xff]/.test(token)) throw new ApiError(401, 'Wrong admin password')
    await request<{ status: string }>('/admin/check', { headers: adminHeaders(token) })
  },
  puzzle: (date: string, token: string) =>
    request<AdminPuzzle>(`/admin/puzzles/${date}`, { headers: adminHeaders(token) }),
  board: (start: string, days: number, token: string) =>
    request<BoardDay[]>(`/admin/board?start=${start}&days=${days}`, {
      headers: adminHeaders(token),
    }),
  stats: (days: number, token: string) =>
    request<PlayerStats>(`/admin/stats?days=${days}`, { headers: adminHeaders(token) }),
  questionStats: (date: string, token: string) =>
    request<QuestionStats[]>(`/admin/stats/${date}`, { headers: adminHeaders(token) }),
  /** Swap two questions' places (between days, or within one). Returns both days. */
  swap: (questionA: number, questionB: number, token: string) =>
    request<BoardDay[]>('/admin/questions/swap', {
      method: 'POST',
      headers: adminHeaders(token),
      body: JSON.stringify({ question_a: questionA, question_b: questionB }),
    }),
  /** Moves are saved together. band null = back to the algorithm's call. */
  setTiers: (questionId: number, moves: TierMove[], token: string) =>
    request<AdminQuestion>(`/admin/questions/${questionId}/tiers`, {
      method: 'POST',
      headers: adminHeaders(token),
      body: JSON.stringify({ moves }),
    }),
}
