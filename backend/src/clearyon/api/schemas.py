"""Request/response shapes. These are the API's contract with the frontend.

Note what is NOT here: the list of valid answers. The client only ever learns whether
its own guess was right, so nobody can read the answers from the network tab.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class QuestionOut(BaseModel):
    id: int
    position: int
    prompt: str


class PuzzleOut(BaseModel):
    date: date
    questions: list[QuestionOut]


class PlayerOut(BaseModel):
    # Name only, on purpose: position/years would give away hints about who fits a question.
    id: int
    name: str


class GuessIn(BaseModel):
    # What the player typed. None = the 25-second timer ran out (still recorded, so it
    # can't be retried).
    name: str | None = Field(max_length=100)
    # Random id the browser keeps in localStorage until accounts exist.
    session_id: str = Field(min_length=8, max_length=64)


class BandOut(BaseModel):
    key: str  # e.g. "line_break": the frontend picks colours/animation from this
    label: str  # e.g. "Line break"
    points: int


class GuessOut(BaseModel):
    correct: bool
    timed_out: bool
    rarity: int  # 0-100, where in the answer set this player sits
    band: BandOut
    player: PlayerOut | None
    valid_answer_count: int


class GuessResponse(BaseModel):
    """scored: the answer counted (see `result`). Anything else records nothing and the
    player can try again while their clock keeps running:
    suggestion (a likely typo, or a last name only one player can mean), several (a last name
    alone, too many players share it), not_found (no such player), invalid (real player,
    wrong answer).
    """

    status: Literal["scored", "suggestion", "several", "not_found", "invalid"]
    result: GuessOut | None = None
    suggestion: str | None = None  # "Did you mean ...?"
    invalid_name: str | None = None  # the player who doesn't fit


class AnswerOut(BaseModel):
    player: PlayerOut
    band: BandOut


class PickOut(BaseModel):
    player: PlayerOut
    percent: int  # share of correct guesses that picked this player


class ReviewQuestionOut(BaseModel):
    id: int
    position: int
    prompt: str
    your_answer: PlayerOut | None
    band: BandOut
    valid_answer_count: int
    rarest: list[AnswerOut]
    most_picked: list[PickOut]


class ReviewOut(BaseModel):
    date: date
    total_points: int
    max_points: int
    players: int  # finished this set, you included
    rank: int | None  # your place today: 1 = top score, equal totals share a rank
    next_puzzle_at: datetime  # when the next set goes live (midnight, Sydney time)
    questions: list[ReviewQuestionOut]


# --- Admin (tier review). Unlike the game API, these DO reveal answers: token only. ---


class AdminAnswerOut(BaseModel):
    player: PlayerOut
    career_games: int  # in the data
    prior_games_estimate: int  # guessed games before the data starts (veterans only)
    context_games: int | None  # count in the question's context; None = fame decides
    fame: int  # how well known (Player.fame, rounded)
    score: int  # obscurity 0-100
    band: BandOut  # what a guess scores now
    auto_band: BandOut  # what the algorithm alone would give
    set_by_hand: bool


class AdminQuestionOut(BaseModel):
    id: int
    position: int
    prompt: str
    context_unit: str  # what context_games counts: "games", "tries" or "field goals"
    answers: list[AdminAnswerOut]  # rarest first


class AdminPuzzleOut(BaseModel):
    date: date
    questions: list[AdminQuestionOut]


class BoardQuestionOut(BaseModel):
    id: int
    position: int
    prompt: str
    family: str  # question family (Scoring, Finals...): a day should have one of each


class BoardDayOut(BaseModel):
    date: date
    locked: str | None  # why the day can't change ("already live"...), None = it can
    warnings: list[str]  # e.g. two questions about one club
    questions: list[BoardQuestionOut]


class DayStatsOut(BaseModel):
    date: date
    players: int  # answered at least one question
    new: int  # of those, playing their first ever set
    finished: int
    avg_points: int | None  # finishers only


class StatsOut(BaseModel):
    days: list[DayStatsOut]  # oldest first; the last one is today, still being played
    players: int  # different browsers over the whole range
    could_return: int  # first played in the range, before today
    came_back: int  # of those, played another day since


class QuestionStatsOut(BaseModel):
    id: int
    position: int
    prompt: str
    answered: int
    timed_out: int
    avg_points: int | None
    most_picked: list[PickOut]


class SwapIn(BaseModel):
    question_a: int
    question_b: int


class TierMoveIn(BaseModel):
    player_id: int
    band: str | None  # None = back to the algorithm's call


class TiersIn(BaseModel):
    moves: list[TierMoveIn]  # saved together
