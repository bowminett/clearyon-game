"""Request/response shapes. These are the API's contract with the frontend.

Note what is NOT here: the list of valid answers. The client only ever learns whether
its own guess was right, so nobody can read the answers from the network tab.
"""

from datetime import date

from pydantic import BaseModel, Field


class QuestionOut(BaseModel):
    id: int
    position: int
    prompt: str


class PuzzleOut(BaseModel):
    date: date
    questions: list[QuestionOut]


class PlayerOut(BaseModel):
    id: int
    name: str
    position: str | None
    years: str  # e.g. "2025–2026", to tell apart players with similar names


class GuessIn(BaseModel):
    player_id: int
    # Random id the browser keeps in localStorage until accounts exist.
    session_id: str = Field(min_length=8, max_length=64)


class GuessOut(BaseModel):
    correct: bool
    score: int
    player: PlayerOut
    valid_answer_count: int
