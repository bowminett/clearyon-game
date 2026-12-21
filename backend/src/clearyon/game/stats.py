"""Head counts from the game's own tables: no tracking scripts, no cookies.

A "player" is one browser session (the random id the web game keeps in localStorage),
so someone who plays on their phone and laptop counts twice. Good enough to see growth.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clearyon.models import DailyPuzzle, Guess, PuzzleQuestion


def daily_players(session: Session, first: date, last: date) -> dict[date, int]:
    """People who answered at least one question, per puzzle date (days with none left out)."""
    rows = session.execute(
        select(DailyPuzzle.puzzle_date, func.count(func.distinct(Guess.session_id)))
        .join(PuzzleQuestion, PuzzleQuestion.puzzle_id == DailyPuzzle.id)
        .join(Guess, Guess.question_id == PuzzleQuestion.id)
        .where(DailyPuzzle.puzzle_date.between(first, last))
        .group_by(DailyPuzzle.puzzle_date)
    )
    return {d: n for d, n in rows}


def last_puzzle_date(session: Session) -> date | None:
    """The furthest-ahead day that already has a puzzle."""
    return session.scalar(select(func.max(DailyPuzzle.puzzle_date)))
