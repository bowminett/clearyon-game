"""Rearranging upcoming puzzles by hand (the week board on the #admin page).

Only days nobody can be playing can change: after today, and with no guesses yet. Moving a
question out of a set someone has loaded would send their answers to the wrong day.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.generator import clubs_in, generate_puzzle
from clearyon.game.templates import TEMPLATES
from clearyon.models import Club, DailyPuzzle, Guess, PuzzleQuestion, TierOverride


class LockedDayError(ValueError):
    pass


@dataclass(frozen=True)
class Day:
    puzzle: DailyPuzzle
    locked: str | None  # why it can't change, or None if it can
    warnings: list[str]  # repeats the generator would have avoided


def lock_reason(session: Session, puzzle: DailyPuzzle, today: date) -> str | None:
    if puzzle.puzzle_date <= today:
        return "already live"
    ids = [q.id for q in puzzle.questions]
    if session.scalar(select(Guess.id).where(Guess.question_id.in_(ids)).limit(1)) is not None:
        return "already played"
    return None


def warnings(session: Session, puzzle: DailyPuzzle) -> list[str]:
    """Two questions from one family, or about one club, on the same day."""
    families = Counter(TEMPLATES[q.template_key].family for q in puzzle.questions)
    clubs = Counter(c for q in puzzle.questions for c in clubs_in(q.params))
    out = [f"{n} {family} questions" for family, n in families.items() if n > 1]
    out += [
        f"{n} questions about the {session.get_one(Club, club).name}"
        for club, n in clubs.items()
        if n > 1
    ]
    return out


def days(session: Session, start: date, count: int, today: date) -> list[Day]:
    puzzles = session.scalars(
        select(DailyPuzzle)
        .where(DailyPuzzle.puzzle_date.between(start, start + timedelta(days=count - 1)))
        .order_by(DailyPuzzle.puzzle_date)
    )
    return [Day(p, lock_reason(session, p, today), warnings(session, p)) for p in puzzles]


def swap_questions(session: Session, a: PuzzleQuestion, b: PuzzleQuestion, today: date) -> None:
    """Swap two questions' places: between days, or within one day to reorder it."""
    for q in (a, b):
        reason = lock_reason(session, q.puzzle, today)
        if reason:
            raise LockedDayError(f"{q.puzzle.puzzle_date} is {reason}: it can't change")
    if a.id == b.id:
        return
    spot_a, spot_b = (a.puzzle_id, a.position), (b.puzzle_id, b.position)
    # One question to a spare position first: a day can't hold two questions in one spot.
    a.position = 0
    session.flush()
    b.puzzle_id, b.position = spot_a
    session.flush()
    a.puzzle_id, a.position = spot_b
    session.commit()
    session.expire_all()  # reload each day's question list on next use


def keep_reason(session: Session, puzzle: DailyPuzzle, today: date) -> str | None:
    """Why a day shouldn't be remade: it's locked, or has choices made by hand."""
    if reason := lock_reason(session, puzzle, today):
        return reason
    ids = [q.id for q in puzzle.questions]
    override = select(TierOverride.id).where(TierOverride.question_id.in_(ids)).limit(1)
    if session.scalar(override) is not None or any(
        q.match_winner_player_id is not None for q in puzzle.questions
    ):
        return "has answers set by hand"
    return None


def remake(
    session: Session, puzzle: DailyPuzzle, today: date, *, n_questions: int, min_answers: int
) -> DailyPuzzle:
    """Replace a day's questions with new ones. If that fails, the old ones stay."""
    if reason := keep_reason(session, puzzle, today):
        raise LockedDayError(f"{puzzle.puzzle_date} {reason}: it can't be remade")
    day = puzzle.puzzle_date
    try:
        session.delete(puzzle)
        session.flush()
        return generate_puzzle(session, day, n_questions=n_questions, min_answers=min_answers)
    except Exception:
        session.rollback()
        raise
