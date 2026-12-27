"""Head counts from the game's own tables: no tracking scripts, no cookies.

A "player" is one browser session (the random id the web game keeps in localStorage),
so someone who plays on their phone and laptop counts twice. Good enough to see growth.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import case, func, select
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


@dataclass(frozen=True)
class DayStats:
    day: date
    players: int = 0  # answered at least one question
    new: int = 0  # of those, playing their first ever set
    finished: int = 0  # answered every question
    avg_points: float | None = None  # finishers only; None = nobody finished


@dataclass(frozen=True)
class Overview:
    days: list[DayStats]  # oldest first, quiet days included, nothing before the first game
    players: int  # different people over the whole range
    could_return: int  # people whose first ever set was in the range, before its last day
    came_back: int  # of those, played another day since


def overview(session: Session, first: date, last: date) -> Overview:
    """How each day's set went, and whether people come back."""
    # One row per person per day...
    plays = (
        select(
            DailyPuzzle.puzzle_date.label("day"),
            DailyPuzzle.id.label("puzzle_id"),
            Guess.session_id,
            func.count().label("answered"),
            func.sum(Guess.points).label("points"),
        )
        .join(PuzzleQuestion, PuzzleQuestion.puzzle_id == DailyPuzzle.id)
        .join(Guess, Guess.question_id == PuzzleQuestion.id)
        .where(DailyPuzzle.puzzle_date <= last)
        .group_by(DailyPuzzle.puzzle_date, DailyPuzzle.id, Guess.session_id)
        .cte("plays")
    )
    # ...and one per person.
    people = (
        select(
            plays.c.session_id,
            func.min(plays.c.day).label("first_day"),
            func.max(plays.c.day).label("last_day"),
        )
        .group_by(plays.c.session_id)
        .cte("people")
    )
    set_size = (
        select(PuzzleQuestion.puzzle_id, func.count().label("questions"))
        .group_by(PuzzleQuestion.puzzle_id)
        .subquery()
    )

    finished = plays.c.answered == set_size.c.questions
    rows = session.execute(
        select(
            plays.c.day,
            func.count(),
            func.sum(case((people.c.first_day == plays.c.day, 1), else_=0)),
            func.sum(case((finished, 1), else_=0)),
            func.avg(case((finished, plays.c.points))),
        )
        .join(people, people.c.session_id == plays.c.session_id)
        .join(set_size, set_size.c.puzzle_id == plays.c.puzzle_id)
        .where(plays.c.day >= first)
        .group_by(plays.c.day)
    )
    by_day = {
        day: DayStats(day, players, new, done, None if avg is None else float(avg))
        for day, players, new, done, avg in rows
    }

    players = session.scalar(
        select(func.count()).select_from(people).where(people.c.last_day >= first)
    )
    could_return, came_back = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((people.c.last_day > people.c.first_day, 1), else_=0)), 0),
        ).where(people.c.first_day >= first, people.c.first_day < last)
    ).one()

    first_ever = session.scalar(select(func.min(people.c.first_day)))
    start = last + timedelta(days=1) if first_ever is None else max(first, first_ever)
    dates = [start + timedelta(days=n) for n in range((last - start).days + 1)]
    return Overview(
        days=[by_day.get(d) or DayStats(d) for d in dates],
        players=players or 0,
        could_return=could_return,
        came_back=came_back,
    )


@dataclass(frozen=True)
class QuestionStats:
    answered: int  # everyone who got this far, time-ups included
    timed_out: int
    avg_points: float | None


def question_stats(session: Session, puzzle: DailyPuzzle) -> dict[int, QuestionStats]:
    """Per question id. Wrong answers aren't stored: players just try again until time's up."""
    rows = session.execute(
        select(
            Guess.question_id,
            func.count(),
            func.sum(case((Guess.player_id.is_(None), 1), else_=0)),
            func.avg(Guess.points),
        )
        .where(Guess.question_id.in_([q.id for q in puzzle.questions]))
        .group_by(Guess.question_id)
    )
    found = {qid: QuestionStats(n, late, float(avg)) for qid, n, late, avg in rows}
    return {q.id: found.get(q.id, QuestionStats(0, 0, None)) for q in puzzle.questions}
